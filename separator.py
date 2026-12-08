import shutil
import subprocess
from pathlib import Path


def separate_vocals(input_audio: str | Path, output_dir: str | Path) -> dict:
    """Separate vocals and background/ambience using 2-stem Demucs."""
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    cmd = [
        "demucs",
        "--two-stems=vocals",
        "-o",
        str(out_root),
        str(input_audio),
    ]
    subprocess.run(cmd, check=True)

    track_name = Path(input_audio).stem
    model_dirs = [p for p in out_root.iterdir() if p.is_dir()]
    if not model_dirs:
        raise RuntimeError("Demucs output directory was not created.")

    # Pick the most recently modified model folder
    latest_model_dir = max(model_dirs, key=lambda p: p.stat().st_mtime)
    stem_dir = latest_model_dir / track_name

    vocals_path = stem_dir / "vocals.wav"
    no_vocals_path = stem_dir / "no_vocals.wav"

    if not vocals_path.exists() or not no_vocals_path.exists():
        raise FileNotFoundError(f"Expected separated stems in {stem_dir}")

    clean_vocals = out_root / "vocals.wav"
    clean_bgm = out_root / "no_vocals.wav"
    shutil.copy2(vocals_path, clean_vocals)
    shutil.copy2(no_vocals_path, clean_bgm)

    return {
        "vocals": str(clean_vocals),
        "no_vocals": str(clean_bgm),
    }
