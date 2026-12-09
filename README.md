AUTO-DUBBER (CLI)
=================

A modular, configuration-driven command-line tool for AI-powered dubbing
with character voice cloning, background ambience/foley preservation,
per-stage time and RAM profiling, delayed retries, and Telegram bot delivery.

KEY FEATURES
------------
- Background Ambience & Foley Preservation: Uses 2-stem Demucs
  (--two-stems=vocals) so vocals are isolated cleanly while natural ambient
  sounds (wind, forest, footsteps, BGM) remain intact with gentle sidechain
  ducking during dialogue.
- Character Voice Cloning: Automatically groups speakers (M_n / F_n) from
  clean isolated vocals, saves reference clips in a per-run work_dir folder,
  and uses configured Edge-TTS voices when XTTS is unavailable or unsupported.
- Dynamic Audio Spec Matching: Inspects input audio via ffprobe to match
  format, bitrate, sample rate, and channels (or export in Medium / High
  quality presets).
- Telegram Delivery as Document: Uploads the final dubbed file via
  sendDocument to preserve original file format and quality without re-encoding
  compression.
- Time, Peak RAM & Free RAM Report: Tracks elapsed time, peak RSS RAM
  (including child processes), and available system RAM for every pipeline
  stage, then sends a summary report after delivery.
- Translation Request Pacing: Sends each dialogue as its own Google Translate
  request, with a 1.2-second default gap (and a 0.25-second minimum) between
  request starts; retries are paced too, with backoff for transient errors.
- Delayed Retries: Automatically waits and retries transient network or API
  errors during Telegram transfers.
- Silent & Interactive Modes: Supports both guided interactive prompts and
  non-interactive silent execution (-s).

PROJECT STRUCTURE
-----------------
dub.py            Main CLI entry point, profiler, and pipeline runner
config.py         Languages (with native scripts), voice modes, quality modes
audio_probe.py    ffprobe audio/video stream and format inspector
separator.py      2-stem vocal and background/ambience separation
transcriber.py    Timestamped speech transcription (faster-whisper)
speakers.py       Dynamic speaker clustering and clean reference clip builder
translator.py     Translation with punctuation preservation and delayed retry
tts_engine.py     Character voice cloning and dynamic audio polishing
mixer.py          Ambience preservation, sidechain ducking, and output encoding
tg_client.py      Telegram Bot API client with delayed retries & sendDocument
file_safety.py    Input size, free-disk reserve, safe filenames, and atomic downloads
tests/            No-network unit tests for safety and pipeline logic
requirements.txt  Python dependencies
setup.sh          System package and virtual environment setup script
README.md         Project documentation

INSTALLATION
------------
1. Run the setup script (installs ffmpeg, libsndfile1, .venv, CPU-only PyTorch,
   CPU-only TorchCodec, and Python packages):
     chmod +x setup.sh
     ./setup.sh

2. Activate the virtual environment whenever running manually:
     source .venv/bin/activate

For a manual CPU-only Linux installation, use these commands instead of the
setup script:
     python3 -m venv .venv
     source .venv/bin/activate
     pip install --no-cache-dir --upgrade pip
     pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch torchaudio
     pip install --no-cache-dir -r requirements.txt
     pip uninstall -y torchcodec
     pip install --no-cache-dir --no-deps --index-url https://download.pytorch.org/whl/cpu torchcodec

Input downloads are limited to 512 MB by default, and the pipeline refuses to
start when less than 2 GB of free disk space is available. Set
AUTO_DUBBER_MAX_INPUT_MB or AUTO_DUBBER_MIN_FREE_MB to change these limits.

DETAILED USAGE GUIDE
--------------------
1. Command Syntax:
     python dub.py <BOT_TOKEN> <USER_ID> [LANG_ID] [-s]

   - <BOT_TOKEN> : Your Telegram Bot token from @BotFather.
   - <USER_ID>   : Your numeric Telegram user ID (only messages from this ID
                   are accepted for security).
   - [LANG_ID]   : Optional language number from config.py:
                     1  = Malayalam (മലയാളം) [Default]
                     2  = Tamil (தமிழ்)
                     3  = Telugu (తెలుగు)
                     4  = Kannada (ಕನ್ನಡ)
                     5  = Hindi (हिन्दी)
                     6  = Bengali (বাংলা)
                     7  = Marathi (मराठी)
                     8  = Punjabi (ਪੰਜਾਬੀ)
                     9  = Gujarati (ગુજરાતી)
                     10 = Odia (ଓଡ଼ିଆ)
                     11 = English
   - -s / --silent: Optional flag to skip interactive prompts and run with
                   default best settings (voice cloning + source audio spec
                   matching).

2. Step-by-Step Execution Examples:

   a) Interactive mode (asks for target language, voice mode, and output
      audio quality one by one; pressing Enter picks the default):
        python dub.py 123456:ABCdefGhIjKlMnOpQrStUvWxYz 987654321

   b) Pre-select language (e.g., 2 for Tamil), still choose voice & quality:
        python dub.py 123456:ABCdefGhIjKlMnOpQrStUvWxYz 987654321 2

   c) Silent / automated mode with Malayalam (1):
        python dub.py 123456:ABCdefGhIjKlMnOpQrStUvWxYz 987654321 1 -s

   d) Silent mode using default language (1) without typing LANG_ID:
        python dub.py 123456:ABCdefGhIjKlMnOpQrStUvWxYz 987654321 -s

3. Sending Media & Receiving Output on Telegram:
   - Start dub.py and wait until the terminal shows it is listening for your
     USER_ID and the bot sends a readiness message on Telegram.
   - Send an audio file, voice message, video file, or media document from
     your Telegram account to the bot.
   - The bot sends progress updates while running:
       Vocal separation -> Transcription -> Speaker clustering & reference
       clips -> Translation -> Voice cloning -> Mixing & ducking.
   - Once finished, the dubbed audio is uploaded back to you as a Telegram
     document (preserving original format/bitrate/channels when set to
     default), followed by a detailed Time, Peak RAM, and Free RAM report
     message.

4. Stopping & Cleanup:
   - Press Ctrl + C in the terminal anytime to stop the process cleanly.
   - Each run uses a new work_dir/run_* folder. Existing work_dir files are
     preserved and are not automatically deleted.

LICENSE
-------
MIT License. No credentials, tokens, or personal IDs are hardcoded in the
repository.
