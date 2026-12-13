from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass
class CollectorState:
    last_success: datetime | None = None
    last_error: str | None = None

    def succeeded(self) -> None:
        self.last_success = datetime.now(UTC)
        self.last_error = None

    def failed(self, error: Exception) -> None:
        self.last_error = type(error).__name__

    def health(self, poll_interval_seconds: float) -> tuple[str, str]:
        if self.last_error and self.last_success is None:
            return "unavailable", f"Latest market-data poll failed ({self.last_error})."
        if self.last_success is None:
            return "unavailable", "Market-data collector is waiting for its first successful poll."
        if datetime.now(UTC) - self.last_success > timedelta(
            seconds=poll_interval_seconds * 3
        ):
            return "unavailable", "Market-data poll is stale; collector will retry."
        return "available", "Latest market-data poll succeeded."


collector_state = CollectorState()
