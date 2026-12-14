from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.app.risk_calculator import calculate_paper_risk
from backend.app.schemas import PaperRiskRequest


def test_paper_risk_scenario_uses_user_inputs_without_recommending_leverage():
    request = PaperRiskRequest(
        account_equity=Decimal("10000"),
        risk_percent=Decimal("1"),
        direction="LONG",
        entry_price=Decimal("100"),
        stop_loss=Decimal("95"),
        leverage=Decimal("10"),
    )

    result = calculate_paper_risk(request)

    assert result.risk_budget == Decimal("100")
    assert result.quantity == Decimal("20")
    assert result.notional == Decimal("2000")
    assert result.initial_margin == Decimal("200")
    assert result.estimated_loss_at_stop == Decimal("100")
    assert result.theoretical_margin_exhaustion_price == Decimal("90")
    assert result.stop_loss_beyond_theoretical_margin_exhaustion is False
    assert result.initial_margin_exceeds_equity is False
    assert "No leverage is recommended" in result.disclaimer


def test_paper_risk_scenario_flags_a_stop_beyond_theoretical_margin_exhaustion():
    request = PaperRiskRequest(
        account_equity=Decimal("10000"),
        risk_percent=Decimal("1"),
        direction="LONG",
        entry_price=Decimal("100"),
        stop_loss=Decimal("95"),
        leverage=Decimal("20"),
    )

    result = calculate_paper_risk(request)

    assert result.theoretical_margin_exhaustion_price == Decimal("95")
    assert result.stop_loss_beyond_theoretical_margin_exhaustion is True


def test_paper_risk_scenario_flags_margin_above_available_equity():
    request = PaperRiskRequest(
        account_equity=Decimal("1000"),
        risk_percent=Decimal("10"),
        direction="LONG",
        entry_price=Decimal("100"),
        stop_loss=Decimal("99"),
        leverage=Decimal("5"),
    )

    result = calculate_paper_risk(request)

    assert result.initial_margin_exceeds_equity is True


def test_paper_risk_request_rejects_stop_on_wrong_side():
    with pytest.raises(ValidationError, match="stop below its entry"):
        PaperRiskRequest(
            account_equity=Decimal("10000"),
            risk_percent=Decimal("1"),
            direction="LONG",
            entry_price=Decimal("100"),
            stop_loss=Decimal("101"),
            leverage=Decimal("10"),
        )
