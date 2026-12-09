import subprocess
from pathlib import Path


def _codec_args_for_output(probe_info: dict, quality_key: str) -> list[str]:
    """Build ffmpeg encoding flags dynamically from ffprobe metadata and quality selection."""
    ext = (probe_info.get("ext") or "m4a").lower()
    src_bitrate = probe_info.get("bitrate")
    channels = int(probe_info.get("channels") or 2)
    sample_rate = int(probe_info.get("sample_rate") or 44100)

    base_audio = ["-ac", str(channels), "-ar", str(sample_rate)]

    if quality_key == "copy_source":
        if src_bitrate:
            kbps = max(64, int(src_bitrate / 1000))
            bitrate_flags = ["-b:a", f"{kbps}k"]
        else:
            bitrate_flags = []
    elif quality_key == "medium":
        bitrate_flags = ["-b:a", "128k"]
    else:  # "high"
        bitrate_flags = ["-b:a", "192k"]

    if ext in {"mp3"}:
        codec = ["-c:a", "libmp3lame"]
    elif ext in {"ogg", "opus"}:
        codec = ["-c:a", "libopus"]
    elif ext in {"flac"}:
        codec = ["-c:a", "flac"]
        bitrate_flags = []
    elif ext in {"wav"}:
        codec = ["-c:a", "pcm_s16le"]
        bitrate_flags = []
    else:
        codec = ["-c:a", "aac"]

    return codec + bitrate_flags + base_audio


def mix_dubbed_audio(
    bgm_no_vocals_path: str | Path,
    segments: list[dict],
    probe_info: dict,
    output_path: str | Path,
    quality_key: str = "copy_source",
) -> str:
    """Mix cloned dialogue segments over 100% preserved BGM/ambience with gentle ducking."""
    bgm_path = Path(bgm_no_vocals_path)
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    active_segs = [s for s in segments if s.get("tts_path") and Path(s["tts_path"]).exists()]
    encoding_args = _codec_args_for_output(probe_info, quality_key)

    if not active_segs:
        cmd = ["ffmpeg", "-y", "-i", str(bgm_path)] + encoding_args + [str(out_file)]
        subprocess.run(cmd, capture_output=True, text=True, check=True)
        return str(out_file)

    cmd = ["ffmpeg", "-y", "-i", str(bgm_path)]
    for seg in active_segs:
        cmd.extend(["-i", str(seg["tts_path"])])

    filter_parts: list[str] = []
    # Keep natural background ambience/foley at full level (1.0)
    filter_parts.append("[0:a]aformat=sample_fmts=fltp:channel_layouts=stereo[bgm_raw]")

    voice_labels: list[str] = []
    for idx, seg in enumerate(active_segs, start=1):
        delay_ms = max(0, int(round(float(seg["start"]) * 1000.0)))
        label = f"v{idx}"
        filter_parts.append(
            f"[{idx}:a]aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"adelay={delay_ms}|{delay_ms}[{label}]"
        )
        voice_labels.append(f"[{label}]")

    if len(voice_labels) == 1:
        filter_parts.append(f"{voice_labels[0]}acopy[voices]")
    else:
        n_voices = len(voice_labels)
        filter_parts.append(
            f"{''.join(voice_labels)}amix=inputs={n_voices}:normalize=0:dropout_transition=0[voices]"
        )

    # Gentle sidechain ducking so background forest/ambience stays audible during pauses
    filter_parts.append(
        "[bgm_raw][voices]sidechaincompress=threshold=0.04:ratio=4:attack=20:release=250:level_sc=1[bgm_ducked]"
    )
    # Keep the output aligned to the original background track, even if a delayed voice is longer.
    filter_parts.append(
        "[bgm_ducked][voices]amix=inputs=2:duration=first:normalize=0:dropout_transition=0[final_mix]"
    )

    full_filter = ";".join(filter_parts)
    cmd.extend(
        [
            "-filter_complex",
            full_filter,
            "-map",
            "[final_mix]",
        ]
        + encoding_args
        + [str(out_file)]
    )

    subprocess.run(cmd, capture_output=True, text=True, check=True)
    return str(out_file)
