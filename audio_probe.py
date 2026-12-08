import json
import subprocess
from pathlib import Path


def probe_audio(file_path: str | Path) -> dict:
    """Inspect input audio/video file dynamically using ffprobe."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout)

    audio_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "audio"),
        None,
    )
    fmt = data.get("format", {})

    sample_rate = int(audio_stream["sample_rate"]) if audio_stream and audio_stream.get("sample_rate") else 44100
    channels = int(audio_stream["channels"]) if audio_stream and audio_stream.get("channels") else 2
    codec_name = audio_stream.get("codec_name", "aac") if audio_stream else "aac"

    bit_rate = None
    if audio_stream and audio_stream.get("bit_rate"):
        bit_rate = int(audio_stream["bit_rate"])
    elif fmt.get("bit_rate"):
        bit_rate = int(fmt["bit_rate"])

    duration = float(fmt["duration"]) if fmt.get("duration") else 0.0

    return {
        "path": str(path),
        "ext": path.suffix.lstrip(".").lower() or "m4a",
        "codec": codec_name,
        "bitrate": bit_rate,
        "sample_rate": sample_rate,
        "channels": channels,
        "duration": duration,
    }
