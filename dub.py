import argparse
import shutil
import sys
from pathlib import Path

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
    tg.send_status(f"Received '{input_file.name}'. Probing audio & separating vocals...")

    probe_info = probe_audio(input_file)
    stems = separate_vocals(input_file, WORK_DIR / "stems")

    print("Transcribing dialogue...")
    segments = transcribe_audio(stems["vocals"])
    if not segments:
        raise RuntimeError("No speech segments detected in the audio.")

    print("Detecting speakers & creating clean reference clips...")
    segments, ref_map = assign_speakers_and_refs(
        vocals_path=stems["vocals"],
        segments=segments,
        ref_clips_dir=REF_CLIPS_DIR,
    )

    print(f"Translating dialogue to {lang_cfg['name']}...")
    segments = translate_segments(segments, target_lang_code=lang_cfg["code"])

    print("Cloning character voices...")
    tg.send_status("Cloning character voices and mixing ambience...")
    strict_clone = voice_cfg["key"] == "clone_only"
    cloner = VoiceClonerEngine()
    segments = cloner.synthesize_segments(
        segments=segments,
        ref_map=ref_map,
        lang_code=lang_cfg["code"],
        output_dir=TTS_CLIPS_DIR,
        strict_clone=strict_clone,
    )

    out_ext = probe_info.get("ext") or "m4a"
    final_output = WORK_DIR / f"{input_file.stem}_dubbed_{lang_cfg['code']}.{out_ext}"

    print("Mixing dubbed dialogue with preserved background ambience...")
    mix_dubbed_audio(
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
    tg.send_dubbed_audio(final_output, caption=caption)
    print(f"Done! Sent '{final_output.name}' to user {args.user_id}.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        sys.exit(1)
