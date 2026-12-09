"""Small safety helpers for media downloads on storage-constrained servers."""

from __future__ import annotations

import os
import shutil
from pathlib import Path, PurePosixPath


MAX_INPUT_BYTES = int(os.environ.get("AUTO_DUBBER_MAX_INPUT_MB", "512")) * 1024 * 1024
MIN_FREE_BYTES = int(os.environ.get("AUTO_DUBBER_MIN_FREE_MB", "2048")) * 1024 * 1024


class MediaTooLargeError(ValueError):
    """Raised when a media file exceeds the configured input limit."""


class InsufficientDiskSpaceError(OSError):
    """Raised when a write would consume the configured free-space reserve."""


def safe_media_filename(raw_name: str | None, fallback: str = "input_media") -> str:
    """Return a filename without POSIX or Windows path components."""
    normalized = str(raw_name or "").replace("\\", "/").replace("\x00", "")
    name = PurePosixPath(normalized).name
    if name in {"", ".", ".."}:
        name = fallback
    return name[:180]


def ensure_disk_capacity(
    directory: str | Path,
    *,
    expected_bytes: int = 0,
    max_bytes: int = MAX_INPUT_BYTES,
    reserve_bytes: int = MIN_FREE_BYTES,
) -> None:
    """Ensure the media limit and free-space reserve permit writing the input."""
    if expected_bytes < 0:
        raise ValueError("Expected file size cannot be negative")
    if expected_bytes > max_bytes:
        raise MediaTooLargeError(
            f"Input is larger than the configured limit ({max_bytes // (1024 * 1024)} MB)."
        )
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    free_bytes = shutil.disk_usage(path).free
    if free_bytes < expected_bytes + reserve_bytes:
        free_mb = free_bytes // (1024 * 1024)
        reserve_mb = reserve_bytes // (1024 * 1024)
        raise InsufficientDiskSpaceError(
            f"Not enough free disk space: {free_mb} MB available; "
            f"need {reserve_mb} MB reserve plus {expected_bytes // (1024 * 1024)} MB for the input."
        )


def stream_response_to_file(
    response,
    destination: str | Path,
    *,
    max_bytes: int = MAX_INPUT_BYTES,
    reserve_bytes: int = MIN_FREE_BYTES,
    expected_bytes: int = 0,
    chunk_size: int = 65536,
) -> Path:
    """Stream an HTTP response to a temporary file, enforcing limits, then atomically rename."""
    response.raise_for_status()
    out_path = Path(destination)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    header_size = (getattr(response, "headers", {}) or {}).get("content-length")
    if header_size:
        try:
            header_size = int(header_size)
        except (TypeError, ValueError):
            header_size = 0
    else:
        header_size = 0
    size_hint = max(expected_bytes, header_size)
    ensure_disk_capacity(
        out_path.parent,
        expected_bytes=size_hint,
        max_bytes=max_bytes,
        reserve_bytes=reserve_bytes,
    )

    temp_path = out_path.with_name(out_path.name + ".part")
    bytes_written = 0
    try:
        with temp_path.open("wb") as stream:
            for chunk in response.iter_content(chunk_size=chunk_size):
                if not chunk:
                    continue
                next_total = bytes_written + len(chunk)
                if next_total > max_bytes:
                    raise MediaTooLargeError(
                        f"Input is larger than the configured limit ({max_bytes // (1024 * 1024)} MB)."
                    )
                if shutil.disk_usage(out_path.parent).free < len(chunk) + reserve_bytes:
                    raise InsufficientDiskSpaceError("Download stopped to preserve the configured free-disk-space reserve.")
                stream.write(chunk)
                bytes_written = next_total
        if bytes_written == 0:
            raise ValueError("Downloaded file is empty.")
        os.replace(temp_path, out_path)
        return out_path
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
