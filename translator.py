import re
import time
from deep_translator import GoogleTranslator


# One request every 1.2 seconds is comfortably below Google's 5 requests/second limit.
DEFAULT_REQUEST_DELAY = 1.2
MIN_REQUEST_DELAY = 0.25


class _RequestPacer:
    """Space individual outbound translation requests, including retries."""

    def __init__(self, interval: float) -> None:
        self.interval = max(MIN_REQUEST_DELAY, float(interval))
        self.last_request_started: float | None = None

    def wait_for_slot(self) -> None:
        now = time.monotonic()
        if self.last_request_started is not None:
            remaining = self.interval - (now - self.last_request_started)
            if remaining > 0:
                time.sleep(remaining)
        # Pace request starts, regardless of how long the previous request took.
        self.last_request_started = time.monotonic()


def _preserve_ending_punctuation(source_text: str, translated_text: str) -> str:
    cleaned = translated_text.strip()
    if not cleaned:
        return cleaned

    src_stripped = source_text.strip()
    end_match = re.search(r"(\.\.\.|[!?।]+)$", src_stripped)
    if end_match:
        punct = end_match.group(1)
        cleaned = re.sub(r"[.!?।…]+$", "", cleaned).strip()
        return f"{cleaned}{punct}"
    return cleaned


def _translate_with_retry(
    translator: GoogleTranslator,
    text: str,
    request_pacer: _RequestPacer,
    max_retries: int = 3,
    base_delay: float = 3.0,
) -> str:
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            # One dialogue per API call; retry attempts are paced the same way.
            request_pacer.wait_for_slot()
            result = translator.translate(text)
            if result and result.strip():
                return result
            raise RuntimeError("Empty translation response")
        except Exception as exc:
            last_err = exc
            if attempt < max_retries:
                wait_sec = base_delay * attempt
                print(f"  [Translator] Retry {attempt}/{max_retries - 1} after {wait_sec:.1f}s due to: {exc}")
                time.sleep(wait_sec)
    raise RuntimeError(f"Translation failed after {max_retries} attempts: {last_err}")


def translate_segments(
    segments: list[dict],
    target_lang_code: str,
    request_delay: float = DEFAULT_REQUEST_DELAY,
) -> list[dict]:
    """Translate each dialogue separately with pacing, retry backoff, and punctuation preservation."""
    if target_lang_code == "auto":
        for seg in segments:
            seg["translated_text"] = seg.get("text", "")
        return segments

    translator = GoogleTranslator(source="auto", target=target_lang_code)
    request_pacer = _RequestPacer(request_delay)

    for seg in segments:
        src_text = (seg.get("text") or "").strip()
        if not src_text:
            seg["translated_text"] = ""
            continue

        try:
            translated = _translate_with_retry(
                translator,
                src_text,
                request_pacer=request_pacer,
                max_retries=3,
                base_delay=3.0,
            )
            seg["translated_text"] = _preserve_ending_punctuation(src_text, translated)
        except Exception as exc:
            print(f"  [Translator] Fallback to source text on segment {seg.get('id')}: {exc}")
            seg["translated_text"] = src_text

    return segments
