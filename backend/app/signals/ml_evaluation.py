from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite
from statistics import fmean, pstdev

from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from backend.app.models import Candle

FEATURE_LOOKBACK = 20
MINIMUM_CANDLES = 240
HOLDOUT_PERCENT = 20
MODEL_VERSION = "logistic-next-candle-direction-v1"


@dataclass(frozen=True)
class MLEvaluationResult:
    model_version: str
    candle_count: int
    feature_sample_count: int
    training_sample_count: int
    holdout_sample_count: int
    training_start_time: datetime
    training_end_time: datetime
    holdout_start_time: datetime
    holdout_end_time: datetime
    holdout_accuracy_pct: float
    majority_baseline_accuracy_pct: float
    balanced_accuracy_pct: float | None
    up_predictions: int
    down_predictions: int


def evaluate_next_candle_direction(candles: list[Candle]) -> MLEvaluationResult:
    ordered = sorted(
        (candle for candle in candles if candle.is_closed),
        key=lambda candle: candle.open_time,
    )
    if len(ordered) < MINIMUM_CANDLES:
        raise ValueError(
            f"ML evaluation needs at least {MINIMUM_CANDLES} contiguous closed candles."
        )
    if any(
        _as_utc(current.open_time) - _as_utc(previous.close_time) > timedelta(seconds=1)
        for previous, current in zip(ordered, ordered[1:], strict=False)
    ):
        raise ValueError("ML evaluation requires a contiguous candle history without gaps.")

    closes = [float(candle.close) for candle in ordered]
    opens = [float(candle.open) for candle in ordered]
    highs = [float(candle.high) for candle in ordered]
    lows = [float(candle.low) for candle in ordered]
    volumes = [float(candle.volume) for candle in ordered]
    if any(
        not isfinite(value)
        for values in (closes, opens, highs, lows, volumes)
        for value in values
    ) or any(value <= 0 for value in closes):
        raise ValueError("ML evaluation requires finite candles with positive closing prices.")

    features: list[list[float]] = []
    labels: list[int] = []
    sample_times: list[datetime] = []
    for index in range(FEATURE_LOOKBACK - 1, len(ordered) - 1):
        features.append(
            _features_for_index(
                index,
                closes=closes,
                opens=opens,
                highs=highs,
                lows=lows,
                volumes=volumes,
            )
        )
        labels.append(int(closes[index + 1] > closes[index]))
        sample_times.append(_as_utc(ordered[index].close_time))

    split_index = int(len(features) * (100 - HOLDOUT_PERCENT) / 100)
    if split_index < 100 or len(features) - split_index < 25:
        raise ValueError("ML evaluation needs at least 100 training and 25 holdout samples.")

    training_labels = labels[:split_index]
    if len(set(training_labels)) < 2:
        raise ValueError(
            "ML training needs both up and down examples in its chronological training window."
        )

    model = make_pipeline(
        StandardScaler(),
        LogisticRegression(max_iter=1000, random_state=0),
    )
    model.fit(features[:split_index], training_labels)
    predictions = [int(value) for value in model.predict(features[split_index:])]
    actual = labels[split_index:]
    holdout_accuracy = _accuracy(actual, predictions)

    majority_label = int(sum(training_labels) > len(training_labels) / 2)
    majority_predictions = [majority_label] * len(actual)
    baseline_accuracy = _accuracy(actual, majority_predictions)
    balanced_accuracy = _balanced_accuracy(actual, predictions)

    return MLEvaluationResult(
        model_version=MODEL_VERSION,
        candle_count=len(ordered),
        feature_sample_count=len(features),
        training_sample_count=split_index,
        holdout_sample_count=len(actual),
        training_start_time=_as_utc(ordered[FEATURE_LOOKBACK - 1].close_time),
        training_end_time=sample_times[split_index - 1],
        holdout_start_time=sample_times[split_index],
        holdout_end_time=sample_times[-1],
        holdout_accuracy_pct=holdout_accuracy * 100,
        majority_baseline_accuracy_pct=baseline_accuracy * 100,
        balanced_accuracy_pct=(
            balanced_accuracy * 100 if balanced_accuracy is not None else None
        ),
        up_predictions=sum(predictions),
        down_predictions=len(predictions) - sum(predictions),
    )


def _features_for_index(
    index: int,
    *,
    closes: list[float],
    opens: list[float],
    highs: list[float],
    lows: list[float],
    volumes: list[float],
) -> list[float]:
    close = closes[index]
    recent_closes = closes[index - FEATURE_LOOKBACK + 1 : index + 1]
    recent_returns = [
        recent_closes[offset] / recent_closes[offset - 1] - 1
        for offset in range(1, len(recent_closes))
    ]
    recent_ranges = [
        (highs[offset] - lows[offset]) / closes[offset]
        for offset in range(index - 4, index + 1)
    ]
    recent_volumes = volumes[index - FEATURE_LOOKBACK + 1 : index + 1]
    average_volume = fmean(recent_volumes)
    volume_ratio = (
        volumes[index] / average_volume - 1
        if average_volume > 0
        else 0.0
    )
    features = [
        close / closes[index - lag] - 1
        for lag in (1, 3, 5, 10)
    ]
    features.extend(
        [
            close / fmean(closes[index - 4 : index + 1]) - 1,
            close / fmean(recent_closes) - 1,
            pstdev(recent_returns),
            fmean(recent_ranges),
            (close - opens[index]) / close,
            volume_ratio,
        ]
    )
    if any(not isfinite(value) for value in features):
        raise ValueError("ML features contain an invalid numeric value.")
    return features


def _accuracy(actual: list[int], predicted: list[int]) -> float:
    return sum(left == right for left, right in zip(actual, predicted, strict=True)) / len(actual)


def _balanced_accuracy(actual: list[int], predicted: list[int]) -> float | None:
    recalls = []
    for label in (0, 1):
        class_indices = [index for index, value in enumerate(actual) if value == label]
        if class_indices:
            recalls.append(
                sum(predicted[index] == label for index in class_indices) / len(class_indices)
            )
    return fmean(recalls) if len(recalls) == 2 else None


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
