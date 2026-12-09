from pathlib import Path
import librosa
import numpy as np
import soundfile as sf


def _estimate_pitch_median(y: np.ndarray, sr: int) -> float:
    f0 = librosa.yin(y, fmin=65.0, fmax=400.0, sr=sr)
    voiced = f0[(f0 > 65.0) & (f0 < 400.0)]
    if voiced.size == 0:
        return 150.0
    return float(np.median(voiced))


def _extract_feature_vector(y: np.ndarray, sr: int) -> np.ndarray:
    mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)
    mfcc_mean = np.mean(mfcc, axis=1)
    pitch = _estimate_pitch_median(y, sr)
    return np.append(mfcc_mean, pitch / 100.0)


def assign_speakers_and_refs(
    vocals_path: str | Path,
    segments: list[dict],
    ref_clips_dir: str | Path,
    female_pitch_threshold: float = 165.0,
    similarity_threshold: float = 14.0,
) -> tuple[list[dict], dict[str, str]]:
    """Dynamically cluster speakers (M_n / F_n) and build clean reference clips."""
    ref_dir = Path(ref_clips_dir)
    ref_dir.mkdir(parents=True, exist_ok=True)

    y_full, sr = librosa.load(str(vocals_path), sr=22050, mono=True)
    if len(y_full) == 0:
        raise ValueError("Vocals audio is empty; cannot create speaker reference clips.")
    total_dur = len(y_full) / sr

    clusters: list[dict] = []
    male_count = 0
    female_count = 0
    ref_map: dict[str, str] = {}

    for seg in segments:
        start_s = max(0.0, float(seg["start"]))
        end_s = min(total_dur, float(seg["end"]))
        if end_s - start_s < 0.35:
            end_s = min(total_dur, start_s + 0.6)

        start_idx = int(start_s * sr)
        end_idx = int(end_s * sr)
        clip = y_full[start_idx:end_idx]

        if len(clip) < int(0.25 * sr):
            seg["speaker"] = "M_0"
            continue

        feat = _extract_feature_vector(clip, sr)
        pitch = _estimate_pitch_median(clip, sr)

        best_idx = None
        best_dist = float("inf")
        for idx, c in enumerate(clusters):
            dist = float(np.linalg.norm(feat - c["centroid"]))
            if dist < best_dist:
                best_dist = dist
                best_idx = idx

        if best_idx is not None and best_dist <= similarity_threshold:
            cluster = clusters[best_idx]
            n = cluster["count"]
            cluster["centroid"] = (cluster["centroid"] * n + feat) / (n + 1)
            cluster["count"] = n + 1
            speaker_id = cluster["label"]
        else:
            is_female = pitch >= female_pitch_threshold
            if is_female:
                speaker_id = f"F_{female_count}"
                female_count += 1
            else:
                speaker_id = f"M_{male_count}"
                male_count += 1

            clusters.append(
                {
                    "label": speaker_id,
                    "centroid": feat,
                    "count": 1,
                    "best_clip": clip,
                    "best_len": len(clip),
                }
            )

        seg["speaker"] = speaker_id

        # Keep a clean, longer sample per speaker for voice cloning
        target_cluster = next((c for c in clusters if c["label"] == speaker_id), None)
        if target_cluster and len(clip) > target_cluster["best_len"] and len(clip) <= int(12.0 * sr):
            target_cluster["best_clip"] = clip
            target_cluster["best_len"] = len(clip)

    if not clusters:
        fallback_path = ref_dir / "M_0.wav"
        sf.write(str(fallback_path), y_full[: min(len(y_full), int(6.0 * sr))], sr)
        for seg in segments:
            seg["speaker"] = "M_0"
        return segments, {"M_0": str(fallback_path)}

    for c in clusters:
        label = c["label"]
        out_path = ref_dir / f"{label}.wav"
        # Trim or pad gently to ~4-8s range if needed while keeping natural speech
        sample = c["best_clip"]
        max_samples = int(8.0 * sr)
        if len(sample) > max_samples:
            sample = sample[:max_samples]
        sf.write(str(out_path), sample, sr)
        ref_map[label] = str(out_path)

    fallback_speaker = clusters[0]["label"]
    for seg in segments:
        if seg.get("speaker") not in ref_map:
            seg["speaker"] = fallback_speaker

    return segments, ref_map
