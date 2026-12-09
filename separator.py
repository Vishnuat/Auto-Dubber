import shutil
import subprocess
import time
from pathlib import Path


def separate_vocals(input_audio: str | Path, output_dir: str | Path) -> dict:
    """Separate vocals and background/ambience using 2-stem Demucs."""
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    run_root = out_root / f".demucs_{time.time_ns()}"
    run_root.mkdir()

    cmd = [
        "demucs",
        "--two-stems=vocals",
        "-o",
        str(run_root),
        str(input_audio),
    ]
    try:
        subprocess.run(cmd, check=True)

        track_name = Path(input_audio).stem
        candidates = [
            model_dir / track_name
            for model_dir in run_root.iterdir()
            if model_dir.is_dir()
            and (model_dir / track_name / "vocals.wav").is_file()
            and (model_dir / track_name / "no_vocals.wav").is_file()
        ]
        if len(candidates) != 1:
            raise FileNotFoundError(
                f"Expected exactly one fresh Demucs output for '{track_name}', found {len(candidates)}."
            )

        stem_dir = candidates[0]
        clean_vocals = out_root / "vocals.wav"
        clean_bgm = out_root / "no_vocals.wav"
        shutil.move(str(stem_dir / "vocals.wav"), str(clean_vocals))
        shutil.move(str(stem_dir / "no_vocals.wav"), str(clean_bgm))
    finally:
        shutil.rmtree(run_root, ignore_errors=True)

    return {
        "vocals": str(clean_vocals),
        "no_vocals": str(clean_bgm),
    }
