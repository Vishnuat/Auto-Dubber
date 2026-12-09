import math
import subprocess
import sys
import types
from pathlib import Path
import numpy as np
import soundfile as sf
import torch
import torchaudio

try:
    from TTS.api import TTS as CoquiTTS
except Exception:
    CoquiTTS = None


def _install_soundfile_torchaudio_fallback() -> None:
    """Load audio via soundfile so torchaudio.load avoids broken torchcodec libraries."""
    if getattr(torchaudio.load, "_soundfile_fallback_installed", False):
        return

    # Prevent optional torchcodec import errors if touched during backend lookup
    if "torchcodec" not in sys.modules:
        dummy_codec = types.ModuleType("torchcodec")
        dummy_decoders = types.ModuleType("torchcodec.decoders")
        dummy_decoders.AudioDecoder = None
        dummy_codec.decoders = dummy_decoders
        sys.modules["torchcodec"] = dummy_codec
        sys.modules["torchcodec.decoders"] = dummy_decoders

    orig_load = torchaudio.load

    def _soundfile_load(uri, *args, **kwargs):
        if isinstance(uri, (str, Path)):
            path_obj = Path(uri)
            if path_obj.exists():
                data, sample_rate = sf.read(str(path_obj), dtype="float32", always_2d=True)
                # soundfile returns (frames, channels); torchaudio expects (channels, frames)
                tensor = torch.from_numpy(np.ascontiguousarray(data.T))
                frame_offset = int(kwargs.get("frame_offset", args[0] if len(args) > 0 else 0) or 0)
                num_frames = int(kwargs.get("num_frames", args[1] if len(args) > 1 else -1) or -1)
                if frame_offset > 0:
                    tensor = tensor[:, frame_offset:]
                if num_frames >= 0:
                    tensor = tensor[:, :num_frames]
                return tensor, int(sample_rate)
        return orig_load(uri, *args, **kwargs)

    _soundfile_load._soundfile_fallback_installed = True
    torchaudio.load = _soundfile_load


_install_soundfile_torchaudio_fallback()


class VoiceClonerEngine:
    """Character voice cloning engine with dynamic pace and pitch variation."""

    def __init__(self, model_name: str = "tts_models/multilingual/multi-dataset/xtts_v2"):
        self.model_name = model_name
        self._tts = None

    def _get_model(self):
        if CoquiTTS is None:
            raise RuntimeError("Coqui TTS is not installed. Ensure 'six' and 'coqui-tts[codec]' are installed.")
        if self._tts is None:
            _install_soundfile_torchaudio_fallback()
            self._tts = CoquiTTS(model_name=self.model_name, progress_bar=False).to("cpu")
        return self._tts

    def _compute_dynamic_rate(self, seg: dict, text: str) -> float:
        """Compute tempo multiplier (e.g., 0.90 to 1.18) from slot duration and text length."""
        duration = max(0.5, float(seg["end"]) - float(seg["start"]))
        # Approximate spoken syllables/characters pace
        char_count = max(1, len(text.strip()))
        target_cps = 14.0
        desired_dur = char_count / target_cps
        raw_ratio = desired_dur / duration
        return max(0.88, min(1.20, raw_ratio))

    def _compute_pitch_semitones(self, idx: int) -> float:
        """Subtle per-line pitch variation so consecutive lines do not sound flat."""
        offsets = [-0.6, 0.4, -0.3, 0.7, 0.0, -0.5]
        return offsets[idx % len(offsets)]

    def _apply_ffmpeg_polish(
        self,
        raw_wav: Path,
        out_wav: Path,
        tempo: float,
        semitones: float,
    ) -> None:
        """Apply tempo, gentle pitch shift, and smooth fade-in/out."""
        pitch_factor = math.pow(2.0, semitones / 12.0)
        # Keep overall duration aligned while applying subtle pitch & clean edges
        filters = []
        if abs(tempo - 1.0) > 0.03:
            filters.append(f"atempo={tempo:.3f}")
        if abs(pitch_factor - 1.0) > 0.01:
            filters.append(f"asetrate=22050*{pitch_factor:.4f},aresample=22050")
        filters.append("afade=t=in:d=0.025,afade=t=out:d=0.035")

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_wav),
            "-af",
            ",".join(filters),
            "-ar",
            "22050",
            "-ac",
            "1",
            str(out_wav),
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True)

    def synthesize_segments(
        self,
        segments: list[dict],
        ref_map: dict[str, str],
        lang_code: str,
        output_dir: str | Path,
        strict_clone: bool = False,
    ) -> list[dict]:
        """Generate cloned speech for every dialogue segment."""
        _install_soundfile_torchaudio_fallback()
        out_root = Path(output_dir)
        out_root.mkdir(parents=True, exist_ok=True)
        temp_dir = out_root / "_raw_clone"
        temp_dir.mkdir(parents=True, exist_ok=True)

        tts_model = self._get_model()
        supported_langs = set(getattr(tts_model, "languages", None) or [])
        clone_lang = lang_code if lang_code in supported_langs else "en"

        default_ref = next(iter(ref_map.values()))

        for idx, seg in enumerate(segments):
            text = (seg.get("translated_text") or seg.get("text") or "").strip()
            if not text:
                continue

            speaker = seg.get("speaker", "M_0")
            speaker_wav = ref_map.get(speaker, default_ref)
            raw_path = temp_dir / f"seg_{idx:04d}_raw.wav"
            final_path = out_root / f"seg_{idx:04d}_{speaker}.wav"

            try:
                tts_model.tts_to_file(
                    text=text,
                    speaker_wav=speaker_wav,
                    language=clone_lang,
                    file_path=str(raw_path),
                )
                tempo = self._compute_dynamic_rate(seg, text)
                semitones = self._compute_pitch_semitones(idx)
                self._apply_ffmpeg_polish(raw_path, final_path, tempo=tempo, semitones=semitones)
                seg["tts_path"] = str(final_path)
            except Exception as exc:
                if strict_clone:
                    raise RuntimeError(f"Voice cloning failed for segment {idx} ({speaker}): {exc}") from exc
                # Retry once with primary reference clip if a secondary speaker clip failed
                if speaker_wav != default_ref:
                    tts_model.tts_to_file(
                        text=text,
                        speaker_wav=default_ref,
                        language=clone_lang,
                        file_path=str(raw_path),
                    )
                    tempo = self._compute_dynamic_rate(seg, text)
                    semitones = self._compute_pitch_semitones(idx)
                    self._apply_ffmpeg_polish(raw_path, final_path, tempo=tempo, semitones=semitones)
                    seg["tts_path"] = str(final_path)
                else:
                    # Generate silent placeholder matching slot so timeline stays synced
                    dur = max(0.3, float(seg["end"]) - float(seg["start"]))
                    sf.write(str(final_path), np.zeros(int(dur * 22050), dtype=np.float32), 22050)
                    seg["tts_path"] = str(final_path)

        return segments
