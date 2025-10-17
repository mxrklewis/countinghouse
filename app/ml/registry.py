"""
Model registry in postgres. artifacts are HMAC signed and verified before loading
(joblib = pickle, so we never load bytes we did not write).
"""

import io
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

import joblib
from sqlalchemy import Connection, text

from app.core.crypto import get_crypto
from app.db.bulk import _json_dumps
from app.db.session import fetch_all, fetch_one


class ModelIntegrityError(RuntimeError):
    pass


def save_model(
    conn: Connection, tenant_id: UUID, name: str, estimator: Any, *, estimator_name: str, feature_names: list[str],
    horizon_days: int, metrics: dict, n_train: int, n_valid: int, mode: str, make_current: bool = True,
) -> str:
    buf = io.BytesIO()
    joblib.dump(estimator, buf, compress=3)
    blob = buf.getvalue()
    version = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")[:-3]

    if make_current:
        conn.execute(text("UPDATE model_registry SET is_current = FALSE WHERE tenant_id = :t AND name = :n"),
                     {"t": tenant_id, "n": name})

    conn.execute(
        text(
            """
            INSERT INTO model_registry (tenant_id, name, version, estimator, horizon_days, mode, is_current,
                                        feature_names, metrics, n_train, n_valid, artifact, signature)
            VALUES (:t, :n, :v, :e, :h, :m, :cur, CAST(:f AS jsonb), CAST(:met AS jsonb), :nt, :nv, :a, :sig)
            """
        ),
        {"t": tenant_id, "n": name, "v": version, "e": estimator_name, "h": horizon_days, "m": mode, "cur": make_current,
         "f": _json_dumps(feature_names), "met": _json_dumps(metrics), "nt": n_train, "nv": n_valid,
         "a": blob, "sig": get_crypto().sign(blob)},
    )
    return version


def load_current(conn: Connection, tenant_id: UUID, name: str) -> Optional[tuple[dict, Any]]:
    row = fetch_one(
        conn, "SELECT * FROM model_registry WHERE tenant_id = :t AND name = :n AND is_current", {"t": tenant_id, "n": name}
    )
    if not row:
        return None

    blob = bytes(row["artifact"])
    if not get_crypto().verify(blob, row["signature"]):
        raise ModelIntegrityError(f"model {name}@{row['version']} failed signature verification")

    meta = {k: v for k, v in row.items() if k not in ("artifact", "signature")}
    return meta, joblib.load(io.BytesIO(blob))


def list_models(conn: Connection, tenant_id: UUID, name: Optional[str] = None) -> list[dict]:
    return fetch_all(
        conn,
        """SELECT id, name, version, estimator, horizon_days, mode, is_current, metrics, n_train, n_valid, trained_at
           FROM model_registry WHERE tenant_id = :t AND (CAST(:n AS text) IS NULL OR name = :n)
           ORDER BY trained_at DESC""",
        {"t": tenant_id, "n": name},
    )


def set_mode(conn: Connection, tenant_id: UUID, name: str, mode: str) -> bool:
    res = conn.execute(
        text("UPDATE model_registry SET mode = :m WHERE tenant_id = :t AND name = :n AND is_current"),
        {"m": mode, "t": tenant_id, "n": name},
    )
    return res.rowcount > 0
