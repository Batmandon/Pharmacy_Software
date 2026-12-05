from pathlib import Path
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

from config import (
    ENVIRONMENT,
    SUPABASE_PRESCRIPTION_BUCKET,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_URL,
)

LOCAL_UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads" / "prescriptions"
LOCAL_CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


class StorageError(Exception):
    """Raised when prescription file storage or retrieval fails."""


def is_supabase_storage_configured() -> bool:
    """Return True when Supabase Storage URL, service key, and bucket are all set."""
    return bool(
        SUPABASE_URL
        and SUPABASE_URL.strip()
        and SUPABASE_SERVICE_ROLE_KEY
        and SUPABASE_SERVICE_ROLE_KEY.strip()
        and SUPABASE_PRESCRIPTION_BUCKET
        and SUPABASE_PRESCRIPTION_BUCKET.strip()
    )


def _supabase_headers(content_type: str | None = None) -> dict[str, str]:
    service_key = (SUPABASE_SERVICE_ROLE_KEY or "").strip()
    headers = {
        "Authorization": f"Bearer {service_key}",
        "apikey": service_key,
    }
    if content_type is not None:
        headers["Content-Type"] = content_type
    return headers


def _parse_supabase_path(file_path: str) -> tuple[str, str]:
    remainder = file_path[len("supabase://") :]
    if "/" not in remainder:
        raise StorageError("Invalid Supabase storage path.")
    bucket, key = remainder.split("/", 1)
    if not bucket or not key:
        raise StorageError("Invalid Supabase storage path.")
    return bucket, key


def _resolve_local_path(file_path: str) -> Path:
    backend_dir = Path(__file__).resolve().parents[2]
    uploads_root = LOCAL_UPLOAD_DIR.resolve()
    target = (backend_dir / file_path).resolve()
    if not target.is_relative_to(uploads_root):
        raise StorageError("Invalid prescription file path.")
    return target


def upload_prescription_file(file_name: str, content: bytes, content_type: str) -> str:
    """Store a prescription image in private Supabase Storage (or local disk in dev)."""
    safe_name = Path(file_name).name
    if not safe_name or safe_name != file_name:
        raise StorageError("Invalid prescription file name.")

    if is_supabase_storage_configured():
        base_url = (SUPABASE_URL or "").strip().rstrip("/")
        bucket = urllib_parse.quote(SUPABASE_PRESCRIPTION_BUCKET.strip(), safe="")
        encoded_name = urllib_parse.quote(safe_name, safe="")
        url = f"{base_url}/storage/v1/object/{bucket}/{encoded_name}"
        req = urllib_request.Request(
            url,
            data=content,
            headers=_supabase_headers(content_type),
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=15):
                return f"supabase://{SUPABASE_PRESCRIPTION_BUCKET.strip()}/{safe_name}"
        except (urllib_error.HTTPError, urllib_error.URLError, OSError) as exc:
            raise StorageError("Failed to upload prescription to storage.") from exc

    if ENVIRONMENT.strip().lower() == "development":
        LOCAL_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        target = _resolve_local_path(f"uploads/prescriptions/{safe_name}")
        target.write_bytes(content)
        return f"uploads/prescriptions/{safe_name}"

    raise StorageError("Prescription storage is not configured.")


def fetch_prescription_file(file_path: str) -> tuple[bytes, str]:
    """Fetch prescription bytes and content type from Supabase Storage or local disk."""
    if file_path.startswith("supabase://"):
        if not is_supabase_storage_configured():
            raise StorageError("Prescription storage is not configured.")
        bucket, key = _parse_supabase_path(file_path)
        base_url = (SUPABASE_URL or "").strip().rstrip("/")
        encoded_bucket = urllib_parse.quote(bucket, safe="")
        encoded_key = urllib_parse.quote(key, safe="/")
        url = f"{base_url}/storage/v1/object/authenticated/{encoded_bucket}/{encoded_key}"
        req = urllib_request.Request(url, headers=_supabase_headers(), method="GET")
        try:
            with urllib_request.urlopen(req, timeout=15) as resp:
                data = resp.read()
                content_type = resp.headers.get_content_type() or "application/octet-stream"
                return data, content_type
        except urllib_error.HTTPError as exc:
            if exc.code == 404:
                raise StorageError("Prescription file not found.") from exc
            raise StorageError("Failed to retrieve prescription file.") from exc
        except (urllib_error.URLError, OSError) as exc:
            raise StorageError("Failed to retrieve prescription file.") from exc

    target = _resolve_local_path(file_path)
    if not target.is_file():
        raise StorageError("Prescription file not found.")
    content_type = LOCAL_CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
    return target.read_bytes(), content_type


def delete_prescription_file(file_path: str) -> None:
    """Best-effort cleanup of an uploaded prescription file if database persistence fails."""
    try:
        if file_path.startswith("supabase://"):
            if not is_supabase_storage_configured():
                return
            bucket, key = _parse_supabase_path(file_path)
            base_url = (SUPABASE_URL or "").strip().rstrip("/")
            encoded_bucket = urllib_parse.quote(bucket, safe="")
            encoded_key = urllib_parse.quote(key, safe="/")
            url = f"{base_url}/storage/v1/object/{encoded_bucket}/{encoded_key}"
            req = urllib_request.Request(url, headers=_supabase_headers(), method="DELETE")
            with urllib_request.urlopen(req, timeout=10):
                return
        target = _resolve_local_path(file_path)
        target.unlink(missing_ok=True)
    except Exception:
        return
