import re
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


def translate_segments(segments: list[dict], target_lang_code: str) -> list[dict]:
    """Translate transcribed segments while preserving punctuation and natural flow."""
    if target_lang_code == "auto":
        for seg in segments:
            seg["translated_text"] = seg["text"]
        return segments

    translator = GoogleTranslator(source="auto", target=target_lang_code)

    for seg in segments:
        src_text = (seg.get("text") or "").strip()
        if not src_text:
            seg["translated_text"] = ""
            continue

        try:
            translated = translator.translate(src_text)
            seg["translated_text"] = _preserve_ending_punctuation(src_text, translated or src_text)
        except Exception:
            seg["translated_text"] = src_text

    return segments
