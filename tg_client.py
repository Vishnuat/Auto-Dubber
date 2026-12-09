from pathlib import Path
import time
import requests
from file_safety import (
    InsufficientDiskSpaceError,
    MediaTooLargeError,
    safe_media_filename,
    stream_response_to_file,
)


class TelegramBotClient:
    """Telegram Bot API helper with delayed retry and document-based file uploads."""

    def __init__(self, bot_token: str, user_id: int | str):
        self.bot_token = bot_token.strip()
        self.user_id = int(user_id)
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}"
        self.file_url = f"https://api.telegram.org/file/bot{self.bot_token}"

    def _safe_error(self, exc: Exception) -> str:
        message = str(exc)
        return message.replace(self.bot_token, "[REDACTED]") if self.bot_token else message

    def _api_call(
        self,
        method: str,
        params: dict | None = None,
        file_path: Path | None = None,
        file_field: str = "document",
        max_retries: int = 3,
        base_delay: float = 4.0,
    ) -> dict:
        url = f"{self.base_url}/{method}"
        last_err = None

        for attempt in range(1, max_retries + 1):
            try:
                if file_path is not None:
                    with open(file_path, "rb") as f:
                        files = {file_field: (file_path.name, f)}
                        resp = requests.post(url, data=params or {}, files=files, timeout=300)
                else:
                    resp = requests.post(url, data=params or {}, timeout=120)

                resp.raise_for_status()
                data = resp.json()
                if not data.get("ok"):
                    raise RuntimeError(f"Telegram API error on {method}: {data}")
                return data["result"]
            except Exception as exc:
                last_err = exc
                if attempt < max_retries:
                    wait_sec = base_delay * attempt
                    print(f"  [Telegram:{method}] Retry {attempt}/{max_retries - 1} in {wait_sec:.1f}s ({self._safe_error(exc)})")
                    time.sleep(wait_sec)

        raise RuntimeError(f"Telegram API '{method}' failed after {max_retries} attempts: {self._safe_error(last_err)}")

    def _download_file_with_retry(
        self,
        remote_path: str,
        local_path: Path,
        expected_bytes: int = 0,
        max_retries: int = 3,
        base_delay: float = 4.0,
    ) -> None:
        url = f"{self.file_url}/{remote_path}"
        last_err = None

        for attempt in range(1, max_retries + 1):
            try:
                with requests.get(url, stream=True, timeout=(10, 120)) as r:
                    stream_response_to_file(r, local_path, expected_bytes=expected_bytes)
                return
            except (MediaTooLargeError, InsufficientDiskSpaceError):
                raise
            except Exception as exc:
                last_err = exc
                if attempt < max_retries:
                    wait_sec = base_delay * attempt
                    print(f"  [Telegram:Download] Retry {attempt}/{max_retries - 1} in {wait_sec:.1f}s ({self._safe_error(exc)})")
                    time.sleep(wait_sec)

        raise RuntimeError(f"File download failed after {max_retries} attempts: {self._safe_error(last_err)}")

    def wait_for_user_media(self, download_dir: str | Path, poll_interval: int = 3) -> Path:
        """Poll updates until the authorized user sends an audio, voice, document, or video file."""
        out_dir = Path(download_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        offset = None
        initial = self._api_call("getUpdates", {"timeout": 1})
        if initial:
            offset = initial[-1]["update_id"] + 1
            self._api_call("getUpdates", {"offset": offset, "timeout": 1})

        while True:
            params = {"timeout": 20}
            if offset is not None:
                params["offset"] = offset

            updates = self._api_call("getUpdates", params)
            for upd in updates:
                offset = upd["update_id"] + 1
                msg = upd.get("message") or upd.get("edited_message") or {}
                sender = msg.get("from") or {}
                if sender.get("id") != self.user_id:
                    continue

                media_obj = None
                filename = None

                if msg.get("audio"):
                    media_obj = msg["audio"]
                    filename = media_obj.get("file_name") or f"input_audio_{media_obj['file_unique_id']}.mp3"
                elif msg.get("voice"):
                    media_obj = msg["voice"]
                    filename = f"voice_{media_obj['file_unique_id']}.ogg"
                elif msg.get("video"):
                    media_obj = msg["video"]
                    filename = media_obj.get("file_name") or f"input_video_{media_obj['file_unique_id']}.mp4"
                elif msg.get("document"):
                    doc = msg["document"]
                    mime = (doc.get("mime_type") or "").lower()
                    name = (doc.get("file_name") or "").lower()
                    if mime.startswith(("audio/", "video/")) or name.endswith(
                        (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".mp4", ".mkv", ".webm")
                    ):
                        media_obj = doc
                        filename = doc.get("file_name") or f"input_doc_{doc['file_unique_id']}"

                if media_obj and media_obj.get("file_id"):
                    file_info = self._api_call("getFile", {"file_id": media_obj["file_id"]})
                    remote_path = file_info["file_path"]
                    filename = safe_media_filename(filename, "input_media")
                    if not Path(filename).suffix and Path(remote_path).suffix:
                        filename = safe_media_filename(f"{filename}{Path(remote_path).suffix}", "input_media")

                    local_path = out_dir / filename
                    self._download_file_with_retry(
                        remote_path,
                        local_path,
                        expected_bytes=int(media_obj.get("file_size") or 0),
                    )
                    return local_path

            time.sleep(poll_interval)

    def send_status(self, text: str) -> None:
        try:
            self._api_call("sendMessage", {"chat_id": self.user_id, "text": text})
        except Exception:
            pass

    def send_document_file(self, file_path: str | Path, caption: str = "") -> None:
        """Send final output as a Telegram document so original file format & quality remain intact."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Output file not found: {path}")

        self._api_call(
            "sendDocument",
            params={"chat_id": self.user_id, "caption": caption[:1024]},
            file_path=path,
            file_field="document",
            max_retries=4,
            base_delay=5.0,
        )
