from pathlib import Path
import inspect
import av
from faster_whisper import WhisperModel


def _patch_av_open_metadata_errors() -> None:
    """Ignore metadata_errors if the installed PyAV av.open signature does not accept it."""
    if getattr(av.open, "_metadata_errors_guarded", False):
        return
    try:
        sig = inspect.signature(av.open)
        accepts_kwarg = "metadata_errors" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
    except (ValueError, TypeError):
        accepts_kwarg = False

    if accepts_kwarg:
        av.open._metadata_errors_guarded = True
        return

    _orig_open = av.open

    def _safe_open(*args, **kwargs):
        kwargs.pop("metadata_errors", None)
        return _orig_open(*args, **kwargs)

    _safe_open._metadata_errors_guarded = True
    av.open = _safe_open


_patch_av_open_metadata_errors()

_MODEL_CACHE: dict[tuple[str, str, str], WhisperModel] = {}


def _get_model(
    model_size: str = "base",
    device: str = "cpu",
    compute_type: str = "int8",
) -> WhisperModel:
    key = (model_size, device, compute_type)
    if key not in _MODEL_CACHE:
        _MODEL_CACHE[key] = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
        )
    return _MODEL_CACHE[key]


def transcribe_audio(
    audio_path: str | Path,
    model_size: str = "base",
    device: str = "cpu",
    compute_type: str = "int8",
    beam_size: int = 5,
    vad_filter: bool = True,
) -> list[dict]:
    path = Path(audio_path)
    model = _get_model(
        model_size=model_size,
        device=device,
        compute_type=compute_type,
    )
    segments_iter, info = model.transcribe(
        str(path),
        beam_size=beam_size,
        vad_filter=vad_filter,
    )

    segments: list[dict] = []
    for seg in segments_iter:
        text = (seg.text or "").strip()
        if text:
            segments.append(
                {
                    "start": float(seg.start),
                    "end": float(seg.end),
                    "text": text,
                    "language": getattr(info, "language", None),
                }
            )
    return segments
