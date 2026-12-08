from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WORK_DIR = BASE_DIR / "work_dir"
REF_CLIPS_DIR = WORK_DIR / "ref_clips"
TTS_CLIPS_DIR = WORK_DIR / "tts_clips"

# Indian languages + English (number -> display name with native script, edge-tts voices, language code)
LANGUAGES = {
    "1": {"name": "Malayalam (മലയാളം)", "code": "ml", "edge_male": "ml-IN-MidhunNeural", "edge_female": "ml-IN-SobhanaNeural"},
    "2": {"name": "Tamil (தமிழ்)", "code": "ta", "edge_male": "ta-IN-ValluvarNeural", "edge_female": "ta-IN-PallaviNeural"},
    "3": {"name": "Telugu (తెలుగు)", "code": "te", "edge_male": "te-IN-MohanNeural", "edge_female": "te-IN-ShrutiNeural"},
    "4": {"name": "Kannada (ಕನ್ನಡ)", "code": "kn", "edge_male": "kn-IN-GaganNeural", "edge_female": "kn-IN-SapnaNeural"},
    "5": {"name": "Hindi (हिन्दी)", "code": "hi", "edge_male": "hi-IN-MadhurNeural", "edge_female": "hi-IN-SwaraNeural"},
    "6": {"name": "Bengali (বাংলা)", "code": "bn", "edge_male": "bn-IN-BashkarNeural", "edge_female": "bn-IN-TanishaaNeural"},
    "7": {"name": "Marathi (मराठी)", "code": "mr", "edge_male": "mr-IN-ManoharNeural", "edge_female": "mr-IN-AarohiNeural"},
    "8": {"name": "Punjabi (ਪੰਜਾਬੀ)", "code": "pa", "edge_male": "pa-IN-GurpreetNeural", "edge_female": "pa-IN-HarpreetNeural"},
    "9": {"name": "Gujarati (ગુજરાતી)", "code": "gu", "edge_male": "gu-IN-NiranjanNeural", "edge_female": "gu-IN-DhwaniNeural"},
    "10": {"name": "Odia (ଓଡ଼ିଆ)", "code": "or", "edge_male": "or-IN-SubhasishNeural", "edge_female": "or-IN-SukanyaNeural"},
    "11": {"name": "English", "code": "en", "edge_male": "en-IN-PrabhatNeural", "edge_female": "en-IN-NeerjaNeural"},
}

DEFAULT_LANG_CHOICE = "1"

# Voice modes with clear descriptions for users
VOICE_MODES = {
    "1": {
        "key": "auto_clone",
        "title": "Best Voice Cloning + Auto Fallback (Default)",
        "desc": "Clones character voices using clean clips extracted from isolated vocals; automatically falls back to Edge-TTS if a segment fails.",
    },
    "2": {
        "key": "clone_only",
        "title": "Voice Cloning Only (XTTS-v2)",
        "desc": "Uses voice cloning for closer speaker similarity to the original dialogue.",
    },
    "3": {
        "key": "edge_fast",
        "title": "Fast Natural Speech (Edge-TTS)",
        "desc": "Generates speech faster with dynamic rate and pitch variation; ideal for quick runs.",
    },
}

DEFAULT_VOICE_MODE = "1"

# Audio quality modes
AUDIO_QUALITY_MODES = {
    "1": {
        "key": "copy_source",
        "title": "Match Source Audio Specs (Default)",
        "desc": "Preserves the input audio format, bitrate, sample rate, and channel layout without inflating file size.",
    },
    "2": {
        "key": "medium",
        "title": "Medium / Balanced Quality",
        "desc": "Balances file size and clarity for longer episodes or media files.",
    },
    "3": {
        "key": "high",
        "title": "High Quality",
        "desc": "Exports at a higher bitrate to prioritize vocal and ambience clarity.",
    },
}

DEFAULT_QUALITY_MODE = "1"
