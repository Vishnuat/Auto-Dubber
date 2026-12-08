from pathlib import Path
from faster_whisper import WhisperModel


def transcribe_audio(audio_path: str | Path, model_size: str = "base") -> list[dict]:
    """Transcribe speech with start/end timestamps using faster-whisper."""
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found for transcription: {path}")

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments_iter, _ = model.transcribe(str(path), beam_size=5, vad_filter=True)

    segments: list[dict] = []
    for idx, seg in enumerate(segments_iter):
        text = (seg.text or "").strip()
        if not text:
            continue
        segments.append(
            {
                "id": idx,
                "start": float(seg.start),
                "end": float(seg.end),
                "text": text,
            }
        )

    return segments
