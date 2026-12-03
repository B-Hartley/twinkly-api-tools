"""Mix a timed conductor recording into the original Symphony soundtrack.

This is an offline production tool. It never calls Home Assistant or operates
speakers/lights. MIDI and score timing remain unchanged. Keep the generated
voice/music stems for editing; play the single mixed file during the show.

Requires NumPy, SciPy and ffmpeg. Narration clips are named <cue-id>.wav, .mp3,
.flac or .m4a. WAV takes precedence if several encodings exist. The manifest
contains duration_ms, blackouts and cues with id/start_ms/end_ms/text/kind.
Clips that cannot fit at a maximum 1.15x tempo raise an error; words are never
cut to make a window fit. Tempo adjustment uses ffmpeg's pitch-preserving
atempo filter: https://ffmpeg.org/ffmpeg-filters.html#atempo .
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import wave


RATE = 48_000
MAX_SPEED = 1.15
DUCK_DB = 9.0


class ClipFitError(ValueError):
    """The recording needs to be shortened or recorded again, not truncated."""


def _frames(milliseconds, rate=RATE):
    return round(milliseconds * rate / 1000)


def _db(value):
    return 20 * math.log10(value) if value > 0 else None


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_manifest(manifest):
    duration = manifest.get("duration_ms")
    if type(duration) is not int or not 1 <= duration <= 3_600_000:
        raise ValueError("Manifest duration_ms must be an integer from 1 to 3600000")
    blackouts = tuple(tuple(interval) for interval in manifest.get("blackouts", ()))
    previous = 0
    for start, end in blackouts:
        if (type(start) is not int or type(end) is not int
                or not previous <= start < end <= duration):
            raise ValueError("Blackouts must be ordered, disjoint integer ranges")
        previous = end
    cues = manifest.get("cues")
    if not isinstance(cues, list) or not cues:
        raise ValueError("Manifest requires narration cues")
    seen, previous = set(), 0
    for cue in cues:
        identity, start, end = cue.get("id"), cue.get("start_ms"), cue.get("end_ms")
        if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", identity):
            raise ValueError("Cue IDs must be simple file names")
        if identity in seen:
            raise ValueError("Duplicate cue ID: " + identity)
        seen.add(identity)
        if (type(start) is not int or type(end) is not int
                or not previous <= start < end <= duration):
            raise ValueError("Cue windows must be ordered and non-overlapping: " + identity)
        if not isinstance(cue.get("text"), str) or not cue["text"].strip():
            raise ValueError("Missing spoken text: " + identity)
        if any(start < b and end > a for a, b in blackouts):
            raise ValueError("Narration enters a blackout: " + identity)
        previous = end
    return duration, blackouts, cues


def read_audio(path, rate=RATE):
    """Read/resample to stereo float PCM without an audio device."""
    import numpy as np

    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    if not shutil.which("ffmpeg"):
        raise RuntimeError("Install ffmpeg to read narration clips")
    process = subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-i", str(path),
        "-map", "0:a:0", "-ar", str(rate), "-ac", "2", "-f", "f32le", "-",
    ], capture_output=True, check=True)
    audio = np.frombuffer(process.stdout, dtype="<f4").reshape(-1, 2).copy()
    if not len(audio) or not np.isfinite(audio).all():
        raise ValueError("Empty or non-finite audio: " + str(path))
    return audio


def activity(audio):
    """Conservative threshold bounds, not word recognition or forced alignment."""
    import numpy as np

    peaks = np.max(np.abs(audio), axis=1)
    peak = float(np.max(peaks))
    if peak < 1e-5:
        raise ValueError("Narration clip is silent")
    threshold = max(1e-5, peak * 0.002)  # -54 dB relative, retains quiet consonants.
    indices = np.flatnonzero(peaks >= threshold)
    return int(indices[0]), int(indices[-1]) + 1


def trim_surrounding_silence(audio, rate=RATE):
    first, last = activity(audio)
    left, right = max(0, first - _frames(50, rate)), min(len(audio), last + _frames(90, rate))
    return audio[left:right].copy(), {
        "removed_leading_ms": left * 1000 / rate,
        "removed_trailing_ms": (len(audio) - right) * 1000 / rate,
    }


def _atempo(audio, speed, rate=RATE):
    import numpy as np

    process = subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-f", "f32le", "-ar", str(rate),
        "-ac", "2", "-i", "pipe:0", "-af", f"atempo={speed:.9f}",
        "-f", "f32le", "pipe:1",
    ], input=audio.astype("<f4").tobytes(), capture_output=True, check=True)
    return np.frombuffer(process.stdout, dtype="<f4").reshape(-1, 2).copy()


def fit_clip(audio, cue, rate=RATE):
    """Return complete clip, speed and offset of detected sound within the clip."""
    available = _frames(cue["end_ms"] - cue["start_ms"], rate)
    original = audio
    speed = 1.0
    for attempt in range(4):
        first, _ = activity(audio)
        lead = first if cue.get("kind") == "countdown" else 0
        needed = len(audio) - lead
        if needed <= available:
            return audio, speed, first
        required_speed = speed * needed / available
        # Small allowance for atempo's output block rounding, never over 1.15x.
        if speed >= MAX_SPEED:
            raise ClipFitError(
                f"{cue['id']}: {needed * 1000 / rate:.0f} ms does not fit "
                f"{available * 1000 / rate:.0f} ms at up to {MAX_SPEED:.2f}x; "
                "shorten or re-record the line")
        # Near 1.0, short clips can stay the same length across several tiny
        # tempo changes. A bounded 1% step on retries escapes that quantization.
        speed = min(MAX_SPEED, max(required_speed * 1.002,
                                   speed + (0.01 if attempt else 0)))
        audio, _ = trim_surrounding_silence(_atempo(original, speed, rate), rate)
    raise ClipFitError(cue["id"] + ": tempo processing could not fit the full recording")


def level_voice(audio, rate=RATE, target_dbfs=-19.0, peak_dbfs=-4.5):
    """Normalize active speech without raising pauses into the level estimate."""
    import numpy as np

    block = max(1, _frames(20, rate))
    squared = np.mean(audio.astype(np.float64) ** 2, axis=1)
    energies = np.array([np.mean(squared[i:i+block]) for i in range(0, len(audio), block)])
    active = energies[energies > max(float(np.max(energies)) * 0.01, 1e-10)]
    rms = math.sqrt(float(np.mean(active)))
    peak = float(np.max(np.abs(audio)))
    gain = min(10 ** (target_dbfs / 20) / rms, 10 ** (peak_dbfs / 20) / peak)
    audio = audio * gain
    # Only a 2 ms edge fade; surrounding breath/consonant padding stays intact.
    edge = min(_frames(2, rate), len(audio) // 2)
    if edge:
        audio[:edge] *= np.linspace(0, 1, edge)[:, None]
        audio[-edge:] *= np.linspace(1, 0, edge)[:, None]
    return audio, {"clip_gain_db": _db(gain), "active_speech_rms_dbfs": _db(rms * gain),
                   "clip_peak_dbfs": _db(float(np.max(np.abs(audio))))}


def prepare_cues(manifest, clips_directory, rate=RATE):
    duration, blackouts, cues = validate_manifest(manifest)
    clips_directory = Path(clips_directory)
    prepared = []
    previous_sound_end = 0
    for cue in cues:
        path = next((clips_directory / (cue["id"] + extension)
                     for extension in (".wav", ".mp3", ".flac", ".m4a")
                     if (clips_directory / (cue["id"] + extension)).is_file()), None)
        if path is None:
            raise FileNotFoundError("Missing narration recording: " + cue["id"])
        source = read_audio(path, rate)
        clip, trim_report = trim_surrounding_silence(source, rate)
        clip, speed, onset = fit_clip(clip, cue, rate)
        clip, level_report = level_voice(clip, rate)
        first, last = activity(clip)
        # Countdown numbers begin at the cue's detected speech onset. Padding
        # before that onset is retained rather than chopping the consonant.
        start = _frames(cue["start_ms"], rate) - (first if cue.get("kind") == "countdown" else 0)
        end = start + len(clip)
        if start < 0 or end > _frames(cue["end_ms"], rate) or end > _frames(duration, rate):
            raise ClipFitError(cue["id"] + ": complete recording falls outside the allowed window")
        if start + first < previous_sound_end:
            raise ClipFitError(cue["id"] + ": spoken recordings overlap")
        if any(start < _frames(b, rate) and end > _frames(a, rate) for a, b in blackouts):
            raise ClipFitError(cue["id"] + ": retained padding enters a blackout")
        previous_sound_end = start + last
        report = {
            "id": cue["id"], "kind": cue.get("kind", "narration"), "text": cue["text"],
            "file": path.name, "source_sha256": _sha(path),
            "window_start_ms": cue["start_ms"], "window_end_ms": cue["end_ms"],
            "source_duration_ms": len(source) * 1000 / rate,
            "playback_speed": speed,
            "placed_start_ms": start * 1000 / rate, "placed_end_ms": end * 1000 / rate,
            "detected_onset_ms": (start + first) * 1000 / rate,
            "detected_end_ms": (start + last) * 1000 / rate,
            "fit_margin_ms": cue["end_ms"] - end * 1000 / rate,
            **trim_report, **level_report,
        }
        prepared.append((start, clip, report))
    return prepared


def duck_envelope(frames, speech_ranges, *, rate=RATE, duck_db=DUCK_DB):
    """A smooth fixed attenuation; nearby cues combine by minimum, not product."""
    import numpy as np

    if not 0 <= duck_db <= 18:
        raise ValueError("Music duck must be from 0 to 18 dB")
    gain = np.ones(frames, dtype=np.float32)
    level = 10 ** (-duck_db / 20)
    for start, end in speech_ranges:
        start, end = max(0, start), min(frames, end + _frames(80, rate))
        attack = max(0, start - _frames(180, rate))
        release = min(frames, end + _frames(450, rate))
        if start > attack:
            u = np.linspace(0, 1, start - attack)
            shape = 1 - (1 - level) * (0.5 - 0.5 * np.cos(np.pi * u))
            gain[attack:start] = np.minimum(gain[attack:start], shape)
        gain[start:end] = np.minimum(gain[start:end], level)
        if release > end:
            u = np.linspace(0, 1, release - end)
            shape = level + (1 - level) * (0.5 - 0.5 * np.cos(np.pi * u))
            gain[end:release] = np.minimum(gain[end:release], shape)
    return gain


def true_peak(audio, rate=RATE):
    """Four-times oversampled peak estimate, using overlapped small buffers."""
    import numpy as np
    from scipy.signal import resample_poly

    peak = 0.0
    halo = 64
    for start in range(0, len(audio), rate):
        stop = min(len(audio), start + rate)
        lo, hi = max(0, start - halo), min(len(audio), stop + halo)
        block = resample_poly(audio[lo:hi], 4, 1, axis=0)
        block = block[(start-lo)*4:(stop-lo)*4]
        peak = max(peak, float(np.max(np.abs(block))))
    return peak


def _write_pcm(path, pcm, rate=RATE):
    with wave.open(str(path), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(pcm.astype("<i2").tobytes())


def write_stems(output, music, voice, gain, rate=RATE):
    """Integer PCM stems sum exactly to the final PCM mix, without clipping."""
    import numpy as np

    music_pcm = np.rint(music * gain * 32767).astype(np.int32)
    voice_pcm = np.rint(voice * gain * 32767).astype(np.int32)
    mixed_pcm = music_pcm + voice_pcm
    if any(int(np.max(np.abs(pcm))) > 32767 for pcm in (music_pcm, voice_pcm, mixed_pcm)):
        raise RuntimeError("Mix or stem would clip; reduce the master gain")
    for name, pcm in (("christmas_symphony_music.wav", music_pcm),
                      ("christmas_symphony_voice.wav", voice_pcm),
                      ("christmas_symphony.wav", mixed_pcm)):
        _write_pcm(output / name, pcm, rate)


def encode_mp3(wav_path, mp3_path):
    subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(wav_path),
        "-map_metadata", "-1", "-codec:a", "libmp3lame", "-b:a", "192k",
        "-metadata", "title=The Great Christmas Symphony",
        "-metadata", "comment=Original orchestra and synthesized conductor narration",
        str(mp3_path),
    ], check=True)


def measure_loudness(path):
    process = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", str(path),
        "-af", "ebur128=peak=true", "-f", "null", "-",
    ], capture_output=True, check=True, text=True)
    summary = process.stderr.rsplit("Summary:", 1)[-1]
    result = {}
    for key, pattern in (
            ("integrated_lufs", r"I:\s+(-?[\d.]+|-inf) LUFS"),
            ("loudness_range_lu", r"LRA:\s+([\d.]+) LU"),
            ("true_peak_dbfs", r"Peak:\s+(-?[\d.]+|-inf) dBFS")):
        match = re.search(pattern, summary)
        if not match:
            raise RuntimeError("Could not read ffmpeg loudness report")
        value = float(match.group(1))
        result[key] = value if math.isfinite(value) else None
    return result


def _srt_time(milliseconds):
    milliseconds = round(milliseconds)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, remainder = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{remainder:03d}"


def mix_show(music_path, manifest_path, clips_directory, output, *,
             rate=RATE, duck_db=DUCK_DB, ceiling_dbfs=-1.5, make_mp3=True):
    import numpy as np

    if rate != RATE:
        raise ValueError("The show master is fixed at 48000 Hz")
    if not -12 <= ceiling_dbfs <= -1:
        raise ValueError("Master ceiling must be between -12 and -1 dBFS")
    manifest_path, music_path, output = map(Path, (manifest_path, music_path, output))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    duration, blackouts, _ = validate_manifest(manifest)
    if music_path.resolve() in {(output / name).resolve() for name in (
            "christmas_symphony.wav", "christmas_symphony_music.wav", "christmas_symphony_voice.wav")}:
        raise ValueError("Output must not replace the original instrumental recording")
    prepared = prepare_cues(manifest, clips_directory, rate)
    music = read_audio(music_path, rate)
    frames = _frames(duration, rate)
    if len(music) != frames:
        raise ValueError(f"Instrumental is {len(music)} frames; expected exactly {frames}")
    voice = np.zeros_like(music)
    speech_ranges = []
    for start, clip, report in prepared:
        voice[start:start+len(clip)] += clip
        speech_ranges.append((_frames(report["detected_onset_ms"], rate),
                              _frames(report["detected_end_ms"], rate)))
    music *= duck_envelope(frames, speech_ranges, rate=rate, duck_db=duck_db)[:, None]
    for start, end in blackouts:
        music[_frames(start, rate):_frames(end, rate)] = 0
        voice[_frames(start, rate):_frames(end, rate)] = 0
    # The instrumental has its own cadence fade. Apply a short final common
    # fade as protection against any final stem boundary; no timeline shift.
    fade = min(_frames(200, rate), frames)
    envelope = np.linspace(1, 0, fade)[:, None]
    music[-fade:] *= envelope
    voice[-fade:] *= envelope
    estimated_peak = true_peak(music + voice, rate)
    gain = min(1.0, 10 ** (ceiling_dbfs / 20) / max(estimated_peak, 1e-12))
    output.mkdir(parents=True, exist_ok=True)
    write_stems(output, music, voice, gain, rate)
    wav_path, mp3_path = output / "christmas_symphony.wav", output / "christmas_symphony.mp3"
    wav_loudness = measure_loudness(wav_path)
    mp3_loudness = None
    if make_mp3:
        encode_mp3(wav_path, mp3_path)
        mp3_loudness = measure_loudness(mp3_path)
    measured_peak = max(value["true_peak_dbfs"] for value in
                        (wav_loudness, mp3_loudness) if value and value["true_peak_dbfs"] is not None)
    # Codec intersample overshoot can exceed the PCM estimate. Re-export all
    # stems at a common gain if necessary, retaining exact additive alignment.
    if measured_peak > -1.0:
        gain *= 10 ** ((ceiling_dbfs - measured_peak - 0.1) / 20)
        write_stems(output, music, voice, gain, rate)
        wav_loudness = measure_loudness(wav_path)
        if make_mp3:
            encode_mp3(wav_path, mp3_path)
            mp3_loudness = measure_loudness(mp3_path)
        if any(value and value["true_peak_dbfs"] is not None
               and value["true_peak_dbfs"] > -1.0 for value in (wav_loudness, mp3_loudness)):
            raise RuntimeError("Final true peak still exceeds -1 dBFS")
    cue_reports = [report for _, _, report in prepared]
    subtitles = []
    for index, report in enumerate(cue_reports, 1):
        subtitles.append(f"{index}\n{_srt_time(report['detected_onset_ms'])} --> "
                         f"{_srt_time(report['detected_end_ms'])}\n{report['text']}\n")
    (output / "christmas_symphony.srt").write_text("\n".join(subtitles), encoding="utf-8")
    names = ["christmas_symphony.wav", "christmas_symphony_music.wav", "christmas_symphony_voice.wav"]
    if make_mp3:
        names.append("christmas_symphony.mp3")
    report = {
        "schema_version": 1, "duration_ms": duration, "sample_rate": rate,
        "channels": 2, "sample_width_bits": 16, "frames": frames,
        "instrumental_sha256": _sha(music_path), "manifest_sha256": _sha(manifest_path),
        "cue_count": len(prepared), "music_duck_db": duck_db,
        "duck_attack_ms": 180, "duck_release_ms": 450,
        "master_gain_db": _db(gain), "estimated_true_peak_before_master_dbfs": _db(estimated_peak),
        "wav_loudness": wav_loudness, "mp3_loudness": mp3_loudness,
        "blackouts_ms": blackouts, "stems_sum_exactly_to_pcm_mix": True,
        "alignment_note": "Detected speech thresholds approximate onset; countdown thresholds align to their cue times.",
        "usage": "Play the single mixed audio file; MIDI remains an editable production score. No deployment performed.",
        "cues": cue_reports,
        "files": {name: {"sha256": _sha(output / name), "bytes": (output / name).stat().st_size}
                  for name in names},
    }
    (output / "christmas_symphony_mix_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--music", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--clips", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--duck-db", type=float, default=DUCK_DB)
    parser.add_argument("--ceiling-dbfs", type=float, default=-1.5)
    parser.add_argument("--no-mp3", action="store_true")
    args = parser.parse_args()
    report = mix_show(args.music, args.manifest, args.clips, args.output,
                      duck_db=args.duck_db, ceiling_dbfs=args.ceiling_dbfs,
                      make_mp3=not args.no_mp3)
    print(json.dumps({key: report[key] for key in (
        "duration_ms", "cue_count", "master_gain_db", "wav_loudness", "mp3_loudness")}, indent=2))


if __name__ == "__main__":
    main()
