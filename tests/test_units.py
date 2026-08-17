"""pure unit tests: no database needed."""

from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from app.accounts.grouping import derive_grouping_key
from app.core.crypto import Crypto, mask_email
from app.ingestion.money import FxConverter, minor_to_major, monthly_factor
from app.ingestion.transforms import TransformContext, charge_row, customer_row, redact_for_raw, subscription_rows
from app.metrics.movements import mrr_movement, retention
from app.ml.backtest import evaluate_scores
from app.ml.survival import churn_probability, kaplan_meier
from app.reporting.forecast import forecast_mrr
from app.reporting.rules import RuleError, compile_expr, evaluate, render

MASTER = "0123456789abcdef0123456789abcdef0123"


def ctx():
    return TransformContext(tenant_id="00000000-0000-0000-0000-000000000001", crypto=Crypto(MASTER),
                            fx=FxConverter(static={"EUR": 1.1, "USD": 1.0}), metadata_keys=["org"])


def test_money_minor_units():
    assert minor_to_major(1999, "usd") == Decimal("19.99")
    assert minor_to_major(1999, "jpy") == Decimal(1999)
    assert minor_to_major(1999, "kwd") == Decimal("1.999")
    assert monthly_factor("year", 1) * 12 == 1


def test_fx_missing_is_none_not_a_guess():
    fx = FxConverter(static={}, allow_static=False)
    assert fx.to_usd(Decimal(10), "ZZZ", date(2026, 1, 1)) is None
    assert fx.to_usd(Decimal(10), "USD", date(2026, 1, 1)) == Decimal("10.0000")


def test_crypto_roundtrip_and_keyed_hash():
    c = Crypto(MASTER)
    assert c.decrypt(c.encrypt("jane@acme.com")) == "jane@acme.com"
    assert c.encrypt("x") != c.encrypt("x")                      # fernet is randomized
    assert c.hash_text("a@b.com", "email") == c.hash_text("a@b.com", "email")
    assert c.hash_text("a@b.com", "email") != Crypto("z" * 40).hash_text("a@b.com", "email")
    assert c.verify(b"data", c.sign(b"data")) and not c.verify(b"data2", c.sign(b"data"))
    assert mask_email("jane@acme.com") == "j***@acme.com"


def test_customer_row_encrypts_pii_and_keeps_stripe_id():
    row = customer_row({"id": "cus_1", "name": "Jane Doe", "email": " Jane@Acme.com ", "phone": "+1555", "created": 1700000000,
                        "metadata": {"org": "o1", "secret": "x"}}, ctx())
    assert row["stripe_id"] == "cus_1" and row["email_domain"] == "acme.com"
    assert "Jane" not in str(row.values()) and row["metadata"] == {"org": "o1"}


def test_charge_uses_settled_usd_and_survives_non_card():
    ch = {"id": "ch_1", "customer": "cus_1", "amount": 1000, "currency": "eur", "status": "succeeded", "paid": True,
          "created": 1700000000, "amount_refunded": 500, "payment_method_details": {"type": "sepa_debit"},
          "balance_transaction": {"currency": "usd", "amount": 1090, "fee": 60}}
    r = charge_row(ch, ctx())
    assert r["amount_usd"] == Decimal("10.90") and r["amount_refunded_usd"] == Decimal("5.45")
    assert r["card_last4"] is None and r["fee_usd"] == Decimal("0.60")


def test_subscription_items_mrr_and_usage_based():
    sub = {"id": "sub_1", "customer": "cus_1", "status": "active", "created": 1700000000, "currency": "usd",
           "items": {"data": [
               {"id": "si_1", "quantity": 2, "current_period_start": 1, "current_period_end": 2,
                "price": {"id": "p1", "unit_amount": 12000, "currency": "usd", "recurring": {"interval": "year", "interval_count": 1}}},
               {"id": "si_2", "price": {"id": "p2", "unit_amount": None, "currency": "usd", "recurring": {"usage_type": "metered", "interval": "month"}}}]}}
    s, items = subscription_rows(sub, ctx())
    assert items[0]["monthly_amount"] == Decimal("20.0000") and items[1]["usage_based"] and items[1]["monthly_amount"] == 0
    assert s["current_period_end"] is not None


def test_raw_payload_is_redacted():
    raw = redact_for_raw("customers", {"id": "cus_1", "email": "a@b.com", "name": "A", "address": {"country": "US", "line1": "x"}})
    assert "email" not in raw and "name" not in raw and raw["address"] == {"country": "US"}


def test_grouping_ignores_free_domains():
    free = {"gmail.com"}
    assert derive_grouping_key("acme.com", {}, "domain", "org", free) == ("domain:acme.com", "acme.com")
    assert derive_grouping_key("gmail.com", {}, "domain", "org", free) is None
    assert derive_grouping_key("gmail.com", {"org": "X1"}, "metadata", "org", free) == ("meta:x1", "X1")


def test_rule_engine_is_safe_and_null_tolerant():
    t = compile_expr("0 <= days <= 30 and not flag or mrr * 12 > 1000")
    assert evaluate(t, {"days": 10, "flag": False, "mrr": 1}) is True
    assert evaluate(compile_expr("days <= 30"), {"days": None}) is False
    assert evaluate(compile_expr("days <= 30"), {"days": float("nan")}) is False
    for bad in ["__import__('os')", "a.b", "x[0]", "(lambda: 1)()"]:
        with pytest.raises(RuleError):
            compile_expr(bad)
    assert render("{x:,.0f} / {missing} / {n:.1f}", {"x": 1234.5, "n": None}) == "1,234 / n/a / n/a"


def test_mrr_movements_classification():
    prev = pd.Series({"a": 100.0, "b": 100.0, "c": 100.0, "d": 0.0, "e": 0.0})
    cur = pd.Series({"a": 150.0, "b": 60.0, "c": 0.0, "d": 40.0, "e": 25.0})
    first = pd.Series(pd.to_datetime(["2025-01-01", "2025-01-01", "2025-01-01", "2026-03-05", "2025-06-01"], utc=True),
                      index=list("abcde"))
    m = mrr_movement(prev, cur, first, date(2026, 3, 1))
    assert (m["expansion_mrr_usd"], m["contraction_mrr_usd"], m["churned_mrr_usd"]) == (50.0, 40.0, 100.0)
    assert (m["new_mrr_usd"], m["reactivation_mrr_usd"]) == (40.0, 25.0)
    assert m["closing_mrr_usd"] - m["opening_mrr_usd"] == pytest.approx(
        m["new_mrr_usd"] + m["expansion_mrr_usd"] + m["reactivation_mrr_usd"] - m["contraction_mrr_usd"] - m["churned_mrr_usd"])
    r = retention(prev, cur)
    assert r["nrr"] == pytest.approx(210 / 300) and r["grr"] == pytest.approx((100 + 60 + 0) / 300) and r["logo_churn"] == pytest.approx(1 / 3)


def test_kaplan_meier_and_conditional_churn():
    t, s = kaplan_meier(np.array([5, 10, 10, 20, 30]), np.array([1, 1, 0, 1, 0]))
    assert s[0] == pytest.approx(0.8) and np.all(np.diff(s) <= 0)
    p = churn_probability(t, s, np.array([0, 12]), 10)
    assert 0 <= p[1] <= 1 and p[0] > 0


def test_backtest_metrics_perfect_and_random():
    y = pd.Series([1] * 10 + [0] * 90)
    perfect = evaluate_scores(y, pd.Series([1.0] * 10 + [0.0] * 90))
    assert perfect["roc_auc"] == 1.0 and perfect["top_decile_lift"] == pytest.approx(10.0)
    assert evaluate_scores(pd.Series([0, 0, 0]), pd.Series([1, 2, 3]))["roc_auc"] is None


def test_forecast_needs_history_and_follows_trend():
    short = pd.Series(range(5), index=pd.date_range("2026-01-01", periods=5))
    assert forecast_mrr(short)["status"] == "insufficient_history"
    s = pd.Series(1000 + 10 * np.arange(120), index=pd.date_range("2026-01-01", periods=120))
    out = forecast_mrr(s, 60)
    assert out["status"] == "ok" and out["points"][-1]["mrr_usd"] > out["last_observed_usd"]
