from dataclasses import dataclass
from decimal import Decimal

from backend.app.schemas import PaperRiskRequest


@dataclass(frozen=True)
class PaperRiskResult:
    risk_budget: Decimal
    unit_risk: Decimal
    quantity: Decimal
    notional: Decimal
    initial_margin: Decimal
    estimated_loss_at_stop: Decimal
    stop_loss_percent_of_initial_margin: Decimal
    theoretical_margin_exhaustion_price: Decimal
    stop_loss_beyond_theoretical_margin_exhaustion: bool
    initial_margin_exceeds_equity: bool
    disclaimer: str


def calculate_paper_risk(request: PaperRiskRequest) -> PaperRiskResult:
    risk_budget = request.account_equity * request.risk_percent / Decimal("100")
    unit_risk = abs(request.entry_price - request.stop_loss)
    if unit_risk <= 0:
        raise ValueError("Entry and stop prices must differ.")

    quantity = risk_budget / unit_risk
    notional = quantity * request.entry_price
    initial_margin = notional / request.leverage
    estimated_loss = quantity * unit_risk
    loss_as_margin_percent = estimated_loss / initial_margin * Decimal("100")
    margin_fraction = Decimal("1") / request.leverage
    exhaustion_price = (
        request.entry_price * (Decimal("1") - margin_fraction)
        if request.direction == "LONG"
        else request.entry_price * (Decimal("1") + margin_fraction)
    )
    stop_beyond_exhaustion = (
        request.stop_loss <= exhaustion_price
        if request.direction == "LONG"
        else request.stop_loss >= exhaustion_price
    )

    return PaperRiskResult(
        risk_budget=risk_budget,
        unit_risk=unit_risk,
        quantity=quantity,
        notional=notional,
        initial_margin=initial_margin,
        estimated_loss_at_stop=estimated_loss,
        stop_loss_percent_of_initial_margin=loss_as_margin_percent,
        theoretical_margin_exhaustion_price=exhaustion_price,
        stop_loss_beyond_theoretical_margin_exhaustion=stop_beyond_exhaustion,
        initial_margin_exceeds_equity=initial_margin > request.account_equity,
        disclaimer=(
            "User-entered scenario arithmetic only. Margin exhaustion is not a liquidation "
            "price; actual liquidation can occur earlier due to maintenance margin, fees, "
            "funding, slippage, exchange tiers, and account mode. No leverage is recommended."
        ),
    )
