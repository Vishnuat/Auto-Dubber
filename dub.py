import argparse
import shutil
import sys
import threading
import time
from pathlib import Path
import psutil

from audio_probe import probe_audio
from config import (
    AUDIO_QUALITY_MODES,
    DEFAULT_LANG_CHOICE,
    DEFAULT_QUALITY_MODE,
    DEFAULT_VOICE_MODE,
    LANGUAGES,
    REF_CLIPS_DIR,
    TTS_CLIPS_DIR,
    VOICE_MODES,
    WORK_DIR,
)
from mixer import mix_dubbed_audio
from separator import separate_vocals
from speakers import assign_speakers_and_refs
from tg_client import TelegramBotClient
from transcriber import transcribe_audio
from translator import translate_segments
from tts_engine import VoiceClonerEngine


def _fmt_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.2f}s"
    mins = int(seconds // 60)
    rem = seconds % 60
    return f"{mins}m {rem:.1f}s"


def _fmt_mb(bytes_val: float) -> str:
    mb = bytes_val / (1024 * 1024)
    if mb >= 1024:
        return f"{mb / 1024:.2f} GB ({mb:.0f} MB)"
    return f"{mb:.1f} MB"


class StageProfiler:
    """Tracks per-stage execution duration, peak RSS RAM (including child processes), and free RAM."""

    def __init__(self) -> None:
        self.process = psutil.Process()
        self.stages: list[dict] = []
        self.global_peak_bytes: int = 0
        self.total_start = time.perf_counter()

    def _current_tree_rss(self) -> int:
        total = 0
        try:
            total += self.process.memory_info().rss
            for child in self.process.children(recursive=True):
                try:
                    total += child.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        return total

    def run_stage(self, name: str, fn, *args, **kwargs):
        stop_event = threading.Event()
        stage_peak = self._current_tree_rss()

        def _monitor():
            nonlocal stage_peak
            while not stop_event.is_set():
                rss = self._current_tree_rss()
                if rss > stage_peak:
                    stage_peak = rss
                time.sleep(0.15)

        monitor_thread = threading.Thread(target=_monitor, daemon=True)
        t0 = time.perf_counter()
        monitor_thread.start()
        try:
            result = fn(*args, **kwargs)
        finally:
            stop_event.set()
            monitor_thread.join(timeout=1.0)
            elapsed = time.perf_counter() - t0
            final_rss = self._current_tree_rss()
            if final_rss > stage_peak:
                stage_peak = final_rss
            if stage_peak > self.global_peak_bytes:
                self.global_peak_bytes = stage_peak

            vm = psutil.virtual_memory()
            self.stages.append(
                {
                    "name": name,
                    "elapsed": elapsed,
                    "peak_bytes": stage_peak,
                    "free_bytes": vm.available,
                }
            )
            print(
                f"  -> [{name}] Time: {_fmt_duration(elapsed)} | "
                f"Peak RAM: {_fmt_mb(stage_peak)} | Free RAM: {_fmt_mb(vm.available)}"
            )
        return result

    def build_report(self) -> str:
        total_elapsed = time.perf_counter() - self.total_start
        vm = psutil.virtual_memory()
        slowest = max(self.stages, key=lambda s: s["elapsed"]) if self.stages else None
        heaviest = max(self.stages, key=lambda s: s["peak_bytes"]) if self.stages else None

        lines = [
            "📊 Dubbing Performance & RAM Report",
            "----------------------------------------",
        ]
        for st in self.stages:
            lines.append(
                f"• {st['name']}: {_fmt_duration(st['elapsed'])} | "
                f"Peak RAM: {_fmt_mb(st['peak_bytes'])} | Free: {_fmt_mb(st['free_bytes'])}"
            )

        lines.append("----------------------------------------")
        lines.append(f"⏱ Total Time: {_fmt_duration(total_elapsed)}")
        lines.append(f"🧠 Overall Peak RAM Used: {_fmt_mb(self.global_peak_bytes)}")
        lines.append(
            f"💾 System RAM Status: {_fmt_mb(vm.available)} Free / {_fmt_mb(vm.total)} Total "
            f"({100.0 - vm.percent:.1f}% available)"
        )
        if slowest:
            lines.append(f"🐢 Slowest Stage: {slowest['name']} ({_fmt_duration(slowest['elapsed'])})")
        if heaviest:
            lines.append(f"📈 Highest RAM Stage: {heaviest['name']} ({_fmt_mb(heaviest['peak_bytes'])})")

        if self.global_peak_bytes > 0:
            est_parallel = max(1, int((vm.available + self.global_peak_bytes) // self.global_peak_bytes))
            lines.append(f"⚡ Estimated Safe Parallel Jobs on this Machine: ~{est_parallel}")

        return "\n".join(lines)


def _prompt_language(cli_lang_id: str | None, silent: bool) -> dict:
    if cli_lang_id and cli_lang_id in LANGUAGES:
        return LANGUAGES[cli_lang_id]

    if silent:
        return LANGUAGES[DEFAULT_LANG_CHOICE]

    print("\nSelect target language:")
    for key, info in LANGUAGES.items():
        print(f"  {key}. {info['name']}")

    choice = input(f"Enter choice [{DEFAULT_LANG_CHOICE}]: ").strip() or DEFAULT_LANG_CHOICE
    return LANGUAGES.get(choice, LANGUAGES[DEFAULT_LANG_CHOICE])


def _prompt_voice_mode(silent: bool) -> dict:
    if silent:
        return VOICE_MODES[DEFAULT_VOICE_MODE]

    print("\nSelect voice mode:")
    for key, info in VOICE_MODES.items():
        print(f"  {key}. {info['title']}")
        print(f"     {info['desc']}")

    choice = input(f"Enter choice [{DEFAULT_VOICE_MODE}]: ").strip() or DEFAULT_VOICE_MODE
    return VOICE_MODES.get(choice, VOICE_MODES[DEFAULT_VOICE_MODE])


def _prompt_quality_mode(silent: bool) -> dict:
    if silent:
        return AUDIO_QUALITY_MODES[DEFAULT_QUALITY_MODE]

    print("\nSelect output audio quality:")
    for key, info in AUDIO_QUALITY_MODES.items():
        print(f"  {key}. {info['title']}")
        print(f"     {info['desc']}")

    choice = input(f"Enter choice [{DEFAULT_QUALITY_MODE}]: ").strip() or DEFAULT_QUALITY_MODE
    return AUDIO_QUALITY_MODES.get(choice, AUDIO_QUALITY_MODES[DEFAULT_QUALITY_MODE])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Dynamic voice-cloning dubbing CLI with background ambience preservation."
    )
    parser.add_argument("bot_token", help="Telegram Bot API token")
    parser.add_argument("user_id", help="Authorized Telegram user ID")
    parser.add_argument("lang_id", nargs="?", default=None, help="Language option number from config")
    parser.add_argument(
        "-s",
        "--silent",
        action="store_true",
        help="Run with default best settings without interactive prompts",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    silent = bool(args.silent)

    lang_cfg = _prompt_language(args.lang_id, silent)
    voice_cfg = _prompt_voice_mode(silent)
    quality_cfg = _prompt_quality_mode(silent)

    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    REF_CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    TTS_CLIPS_DIR.mkdir(parents=True, exist_ok=True)

    tg = TelegramBotClient(bot_token=args.bot_token, user_id=args.user_id)
    print(f"\nWaiting for input audio/video on Telegram for user {args.user_id}...")
    tg.send_status(f"Ready for dubbing -> {lang_cfg['name']}. Send an audio or video file.")

    input_file = tg.wait_for_user_media(WORK_DIR / "input")
    print(f"Received file: {input_file.name}")
    tg.send_status(f"Received '{input_file.name}'. Starting dubbing pipeline...")

    profiler = StageProfiler()

    probe_info = profiler.run_stage("1. Audio Probe", probe_audio, input_file)
    stems = profiler.run_stage("2. Vocal Separation (Demucs)", separate_vocals, input_file, WORK_DIR / "stems")

    segments = profiler.run_stage("3. Speech Transcription", transcribe_audio, stems["vocals"])
    if not segments:
        raise RuntimeError("No speech segments detected in the audio.")

    segments, ref_map = profiler.run_stage(
        "4. Speaker Detection & Ref Clips",
        assign_speakers_and_refs,
        vocals_path=stems["vocals"],
        segments=segments,
        ref_clips_dir=REF_CLIPS_DIR,
    )

    segments = profiler.run_stage(
        "5. Dialogue Translation",
        translate_segments,
        segments=segments,
        target_lang_code=lang_cfg["code"],
    )

    strict_clone = voice_cfg["key"] == "clone_only"
    cloner = VoiceClonerEngine()
    segments = profiler.run_stage(
        "6. Voice Cloning (XTTS-v2)",
        cloner.synthesize_segments,
        segments=segments,
        ref_map=ref_map,
        lang_code=lang_cfg["code"],
        output_dir=TTS_CLIPS_DIR,
        strict_clone=strict_clone,
    )

    out_ext = probe_info.get("ext") or "m4a"
    final_output = WORK_DIR / f"{input_file.stem}_dubbed_{lang_cfg['code']}.{out_ext}"

    profiler.run_stage(
        "7. Ambience & Dialogue Mixing",
        mix_dubbed_audio,
        bgm_no_vocals_path=stems["no_vocals"],
        segments=segments,
        probe_info=probe_info,
        output_path=final_output,
        quality_key=quality_cfg["key"],
    )

    caption = (
        f"Dubbed: {lang_cfg['name']}\n"
        f"Speakers: {', '.join(sorted(ref_map.keys()))}\n"
        f"Quality: {quality_cfg['title']}"
    )
    profiler.run_stage("8. Telegram Document Upload", tg.send_document_file, final_output, caption=caption)

    report_text = profiler.build_report()
    print(f"\n{report_text}\n")
    tg.send_status(report_text)
    print(f"Done! Sent '{final_output.name}' as a document and posted performance report.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        sys.exit(1)
