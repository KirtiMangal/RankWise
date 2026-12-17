import base64
import json
from app.core.errors import ProblemException


DEFAULT_LIMIT = 25
MAX_LIMIT = 100


def clamp_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LIMIT
    if limit < 1 or limit > MAX_LIMIT:
        raise ProblemException(
            400,
            f"limit must be between 1 and {MAX_LIMIT}.",
            code="invalid_request",
        )
    return limit


def encode_cursor(offset: int) -> str:
    raw = json.dumps({"o": offset}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        offset = int(data["o"])
        if offset < 0:
            raise ValueError("negative offset")
        return offset
    except Exception as exc:
        raise ProblemException(400, "Invalid pagination cursor.", code="invalid_request") from exc


def paginate_items(items: list, limit: int, offset: int) -> tuple[list, str | None]:
    sliced = items[offset : offset + limit + 1]
    has_more = len(sliced) > limit
    page = sliced[:limit]
    next_cursor = encode_cursor(offset + limit) if has_more else None
    return page, next_cursor
