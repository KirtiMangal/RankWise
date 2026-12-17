import hashlib
import json
from typing import Any
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.errors import ProblemException
from app.models.models import IdempotencyRecord


def compute_request_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def check_idempotency(
    *,
    db: Session,
    institution_id: str,
    user_id: str,
    endpoint: str,
    idempotency_key: str | None,
    payload: dict[str, Any],
) -> JSONResponse | None:
    if not idempotency_key:
        return None
    req_hash = compute_request_hash(payload)
    existing = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.institution_id == institution_id,
            IdempotencyRecord.user_id == user_id,
            IdempotencyRecord.endpoint == endpoint,
            IdempotencyRecord.idempotency_key == idempotency_key,
        )
    )
    if not existing:
        return None
    if existing.request_hash != req_hash:
        raise ProblemException(
            409,
            "Idempotency-Key was already used with a different request payload.",
            code="conflict",
        )
    return JSONResponse(status_code=existing.response_status, content=existing.response_body_json)


def save_idempotency(
    *,
    db: Session,
    institution_id: str,
    user_id: str,
    endpoint: str,
    idempotency_key: str | None,
    payload: dict[str, Any],
    response_status: int,
    response_body: dict[str, Any],
) -> None:
    if not idempotency_key:
        return
    record = IdempotencyRecord(
        institution_id=institution_id,
        user_id=user_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        request_hash=compute_request_hash(payload),
        response_status=response_status,
        response_body_json=response_body,
    )
    db.add(record)
