import re
import time
from deep_translator import GoogleTranslator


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
    max_retries: int = 3,
    base_delay: float = 3.0,
) -> str:
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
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
    request_delay: float = 1.2,
) -> list[dict]:
    """Translate transcribed segments with per-request delay, retry backoff, and punctuation preservation."""
    if target_lang_code == "auto":
        for seg in segments:
            seg["translated_text"] = seg["text"]
        return segments

    translator = GoogleTranslator(source="auto", target=target_lang_code)
    has_translated_before = False

    for seg in segments:
        src_text = (seg.get("text") or "").strip()
        if not src_text:
            seg["translated_text"] = ""
            continue

        if request_delay > 0 and has_translated_before:
            time.sleep(request_delay)

        try:
            translated = _translate_with_retry(translator, src_text, max_retries=3, base_delay=3.0)
            seg["translated_text"] = _preserve_ending_punctuation(src_text, translated)
        except Exception as exc:
            print(f"  [Translator] Fallback to source text on segment {seg.get('id')}: {exc}")
            seg["translated_text"] = src_text
        finally:
            has_translated_before = True

    return segments
