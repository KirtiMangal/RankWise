from pathlib import Path
from app.core.config import get_settings
from app.core.errors import ProblemException

ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx", ".txt"}
ALLOWED_RESUME_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
}


class LocalPrivateStorage:
    """Private filesystem storage preventing path traversal and enforcing size limits."""

    def __init__(self, base_dir: Path | None = None) -> None:
        settings = get_settings()
        self.base_dir = (base_dir or settings.storage_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, storage_key: str) -> Path:
        candidate = (self.base_dir / storage_key).resolve()
        if not str(candidate).startswith(str(self.base_dir)):
            raise ProblemException(400, "Invalid storage key.", code="invalid_request")
        candidate.parent.mkdir(parents=True, exist_ok=True)
        return candidate

    def save_bytes(self, storage_key: str, data: bytes) -> int:
        target = self._resolve_safe_path(storage_key)
        target.write_bytes(data)
        return len(data)

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._resolve_safe_path(storage_key)
        if not target.exists():
            raise ProblemException(404, "Stored file not found.", code="not_found")
        return target.read_bytes()


def validate_resume_metadata(filename: str, mime_type: str, size_bytes: int) -> None:
    settings = get_settings()
    if size_bytes <= 0:
        raise ProblemException(422, "Resume file cannot be empty.", code="validation_failed")
    if size_bytes > settings.max_resume_bytes:
        raise ProblemException(
            413,
            f"Resume exceeds maximum allowed size of {settings.max_resume_bytes} bytes.",
            code="file_too_large",
        )
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_RESUME_EXTENSIONS or mime_type not in ALLOWED_RESUME_MIME_TYPES:
        raise ProblemException(
            422,
            "Unsupported resume format. Allowed formats: PDF, DOCX, TXT.",
            code="validation_failed",
        )
