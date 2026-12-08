from pathlib import Path
import requests


class TelegramBotClient:
    """Lightweight Telegram Bot API helper to fetch user media and send dubbed audio."""

    def __init__(self, bot_token: str, user_id: int | str):
        self.bot_token = bot_token.strip()
        self.user_id = int(user_id)
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}"
        self.file_url = f"https://api.telegram.org/file/bot{self.bot_token}"

    def _api_call(self, method: str, params: dict | None = None, files: dict | None = None) -> dict:
        url = f"{self.base_url}/{method}"
        resp = requests.post(url, data=params or {}, files=files, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram API error on {method}: {data}")
        return data["result"]

    def wait_for_user_media(self, download_dir: str | Path, poll_interval: int = 3) -> Path:
        """Poll updates until the target user sends an audio, voice, document, or video file."""
        out_dir = Path(download_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        # Drain existing updates first so old messages do not trigger immediately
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
                    if not Path(filename).suffix and Path(remote_path).suffix:
                        filename = f"{filename}{Path(remote_path).suffix}"

                    local_path = out_dir / filename
                    with requests.get(f"{self.file_url}/{remote_path}", stream=True, timeout=300) as r:
                        r.raise_for_status()
                        with open(local_path, "wb") as f:
                            for chunk in r.iter_content(chunk_size=65536):
                                if chunk:
                                    f.write(chunk)
                    return local_path

            import time
            time.sleep(poll_interval)

    def send_status(self, text: str) -> None:
        try:
            self._api_call("sendMessage", {"chat_id": self.user_id, "text": text})
        except Exception:
            pass

    def send_dubbed_audio(self, file_path: str | Path, caption: str = "") -> None:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Output file not found: {path}")

        with open(path, "rb") as f:
            self._api_call(
                "sendAudio",
                params={"chat_id": self.user_id, "caption": caption[:1024]},
                files={"audio": (path.name, f)},
            )
