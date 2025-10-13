"""fx loader: builds an FxConverter from the fx_rates table + config."""

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import Connection, text

from app.ingestion.money import FxConverter


def load_fx_converter(conn: Connection, cfg: dict) -> FxConverter:
    rows = conn.execute(text("SELECT rate_date, currency, usd_per_unit FROM fx_rates")).fetchall()
    rates: dict[str, list] = defaultdict(list)
    for rate_date, currency, usd_per_unit in rows:
        rates[currency.upper()].append((rate_date, Decimal(usd_per_unit)))

    fx_cfg = cfg.get("fx", {})
    return FxConverter(
        rates=dict(rates),
        static=fx_cfg.get("static_rates", {}),
        allow_static=fx_cfg.get("allow_static_fallback", True),
    )


def upsert_rate(conn: Connection, rate_date, currency: str, usd_per_unit, source: str = "manual") -> None:
    conn.execute(
        text(
            """
            INSERT INTO fx_rates (rate_date, currency, usd_per_unit, source)
            VALUES (:d, :c, :r, :s)
            ON CONFLICT (rate_date, currency) DO UPDATE SET usd_per_unit = EXCLUDED.usd_per_unit, source = EXCLUDED.source
            """
        ),
        {"d": rate_date, "c": currency.upper(), "r": usd_per_unit, "s": source},
    )
