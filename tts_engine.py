import asyncio
import math
import subprocess
from pathlib import Path

try:
    from TTS.api import TTS as CoquiTTS
except Exception:
    CoquiTTS = None

try:
    import edge_tts
except ImportError:
    edge_tts = None


class VoiceClonerEngine:
    """Clone voices with XTTS, using Edge-TTS instead of silent placeholders on fallback."""

    def __init__(self, model_name: str = "tts_models/multilingual/multi-dataset/xtts_v2"):
        self.model_name = model_name
        self._tts = None

    def _get_model(self):
        if CoquiTTS is None:
            raise RuntimeError("Coqui TTS is not installed. Ensure 'coqui-tts' is installed.")
        if self._tts is None:
            self._tts = CoquiTTS(model_name=self.model_name, progress_bar=False).to("cpu")
        return self._tts

    def _compute_dynamic_rate(self, seg: dict, text: str) -> float:
        """Compute tempo multiplier (e.g., 0.90 to 1.18) from slot duration and text length."""
        duration = max(0.5, float(seg["end"]) - float(seg["start"]))
        char_count = max(1, len(text.strip()))
        desired_dur = char_count / 14.0
        return max(0.88, min(1.20, desired_dur / duration))

    def _compute_pitch_semitones(self, idx: int) -> float:
        """Subtle per-line pitch variation so consecutive lines do not sound flat."""
        offsets = [-0.6, 0.4, -0.3, 0.7, 0.0, -0.5]
        return offsets[idx % len(offsets)]

    def _apply_ffmpeg_polish(
        self,
        raw_audio: Path,
        out_wav: Path,
        tempo: float,
        semitones: float,
    ) -> None:
        """Apply tempo, gentle pitch shift, and smooth fade-in/out."""
        pitch_factor = math.pow(2.0, semitones / 12.0)
        filters = []
        if abs(tempo - 1.0) > 0.03:
            filters.append(f"atempo={tempo:.3f}")
        if abs(pitch_factor - 1.0) > 0.01:
            filters.append(f"asetrate=22050*{pitch_factor:.4f},aresample=22050")
        # afade=t=out defaults to t=0 when no start time is given, muting almost the whole clip.
        # Reverse + fade-in + reverse applies the short fade safely at the clip's end.
        filters.append("afade=t=in:d=0.025,areverse,afade=t=in:d=0.035,areverse")

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_audio),
            "-af",
            ",".join(filters),
            "-ar",
            "22050",
            "-ac",
            "1",
            str(out_wav),
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True)

    @staticmethod
    def _edge_voice_for(speaker: str, edge_voice_map: dict[str, str]) -> str:
        gender_key = "female" if speaker.startswith("F_") else "male"
        voice = edge_voice_map.get(gender_key)
        if not voice:
            raise RuntimeError(f"No Edge-TTS {gender_key} voice is configured for fallback.")
        return voice

    @staticmethod
    def _write_edge_audio(text: str, voice: str, path: Path) -> None:
        if edge_tts is None:
            raise RuntimeError("Edge-TTS fallback is unavailable; install the 'edge-tts' package.")

        async def _save() -> None:
            communicate = edge_tts.Communicate(text=text, voice=voice)
            await communicate.save(str(path))

        asyncio.run(_save())

    def _synthesize_edge_segment(
        self,
        *,
        text: str,
        speaker: str,
        idx: int,
        seg: dict,
        temp_dir: Path,
        final_path: Path,
        edge_voice_map: dict[str, str],
    ) -> None:
        voice = self._edge_voice_for(speaker, edge_voice_map)
        edge_path = temp_dir / f"seg_{idx:04d}_edge.mp3"
        self._write_edge_audio(text, voice, edge_path)
        self._apply_ffmpeg_polish(
            edge_path,
            final_path,
            tempo=self._compute_dynamic_rate(seg, text),
            semitones=self._compute_pitch_semitones(idx),
        )
        seg["tts_path"] = str(final_path)

    def synthesize_segments(
        self,
        segments: list[dict],
        ref_map: dict[str, str],
        lang_code: str,
        output_dir: str | Path,
        strict_clone: bool = False,
        edge_voice_map: dict[str, str] | None = None,
        edge_only: bool = False,
    ) -> list[dict]:
        """Generate cloned dialogue, falling back to configured Edge-TTS voices when allowed."""
        out_root = Path(output_dir)
        out_root.mkdir(parents=True, exist_ok=True)
        temp_dir = out_root / "_raw_clone"
        temp_dir.mkdir(parents=True, exist_ok=True)
        edge_voice_map = edge_voice_map or {}

        tts_model = None
        supported_langs: set[str] = set()
        if not edge_only:
            try:
                tts_model = self._get_model()
                supported_langs = set(getattr(tts_model, "languages", None) or [])
            except Exception:
                if strict_clone or not edge_voice_map:
                    raise
                edge_only = True

        if not ref_map and not edge_only:
            if strict_clone or not edge_voice_map:
                raise ValueError("No speaker reference clips are available for XTTS voice cloning.")
            edge_only = True

        if supported_langs and lang_code not in supported_langs:
            if strict_clone:
                raise ValueError(f"XTTS does not support the requested language code: {lang_code}")
            edge_only = True

        clone_lang = lang_code if lang_code in supported_langs else "en"
        default_ref = next(iter(ref_map.values()), None)

        for idx, seg in enumerate(segments):
            text = (seg.get("translated_text") or seg.get("text") or "").strip()
            if not text:
                continue

            speaker = seg.get("speaker", "M_0")
            speaker_wav = ref_map.get(speaker, default_ref)
            final_path = out_root / f"seg_{idx:04d}_{speaker}.wav"

            if edge_only:
                self._synthesize_edge_segment(
                    text=text,
                    speaker=speaker,
                    idx=idx,
                    seg=seg,
                    temp_dir=temp_dir,
                    final_path=final_path,
                    edge_voice_map=edge_voice_map,
                )
                continue

            raw_path = temp_dir / f"seg_{idx:04d}_raw.wav"
            try:
                if speaker_wav is None:
                    raise ValueError("No speaker reference clip is available.")
                tts_model.tts_to_file(
                    text=text,
                    speaker_wav=speaker_wav,
                    language=clone_lang,
                    file_path=str(raw_path),
                )
                self._apply_ffmpeg_polish(
                    raw_path,
                    final_path,
                    tempo=self._compute_dynamic_rate(seg, text),
                    semitones=self._compute_pitch_semitones(idx),
                )
                seg["tts_path"] = str(final_path)
            except Exception as clone_error:
                if strict_clone:
                    raise RuntimeError(f"Voice cloning failed for segment {idx} ({speaker}): {clone_error}") from clone_error

                if speaker_wav and speaker_wav != default_ref:
                    try:
                        tts_model.tts_to_file(
                            text=text,
                            speaker_wav=default_ref,
                            language=clone_lang,
                            file_path=str(raw_path),
                        )
                        self._apply_ffmpeg_polish(
                            raw_path,
                            final_path,
                            tempo=self._compute_dynamic_rate(seg, text),
                            semitones=self._compute_pitch_semitones(idx),
                        )
                        seg["tts_path"] = str(final_path)
                        continue
                    except Exception:
                        pass

                try:
                    self._synthesize_edge_segment(
                        text=text,
                        speaker=speaker,
                        idx=idx,
                        seg=seg,
                        temp_dir=temp_dir,
                        final_path=final_path,
                        edge_voice_map=edge_voice_map,
                    )
                except Exception as fallback_error:
                    raise RuntimeError(
                        f"Voice cloning failed for segment {idx} ({speaker}), and Edge-TTS fallback failed: {fallback_error}"
                    ) from clone_error

        return segments
