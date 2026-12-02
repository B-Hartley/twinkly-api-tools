"""Render the shared light engine's instrument auditions as a labelled MP4.

The synthetic fixture shapes are illustrative, never household maps. Audio is
an existing, exactly aligned WAV made from Instrument_Auditions.mid. The
renderer does not control Home Assistant, lights, speakers or other devices.

Usage:
  python tools/render_symphony_instruments.py output/Instrument_Auditions.wav \
      output/Instrument_Auditions.mp4 --still output/Instrument_Preview.png

Requires Pillow and ffmpeg. Uses the pure Python score and light renderer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import wave

from PIL import Image, ImageDraw, ImageFont

from build_symphony import modules, audition_score

WIDTH, HEIGHT, FPS = 1440, 900, 15
BACKGROUND = (9, 14, 25)
SURFACE = (16, 24, 39)
GOLD = (238, 199, 122)
TEXT = (239, 242, 247)
MUTED = (157, 171, 194)

CAPTIONS = {
    "kick": "Amber impact / expanding ring",
    "snare": "Ivory strikes / alternating sides",
    "tom_high": "Blue rings / high, tight response",
    "tom_low": "Violet rings / low, broad response",
    "cymbal": "Golden crash / fading glitter",
    "sleigh": "Ice-blue sparks / bell rhythm",
    "strings": "Silver-blue ribbons / long bows",
    "pluck": "Narrow strings / quick plucks",
    "brass": "Amber fan / broad musical swells",
    "piano": "Warm keys / low left, high right",
    "chime": "Warm-white strike / soft halo",
    "baton": "Golden beat gesture / visual only",
}


def font(size, bold=False):
    face = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for root in (Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu")):
        candidate = root / face
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.truetype(face, size)


def fixture_points(instrument):
    if instrument.family == "percussion":
        return tuple((x / 10, y / 10) for y in range(-10, 11)
                     for x in range(-10, 11) if x*x+y*y <= 100)
    return tuple((x / 10, y / 10) for y in range(-5, 6)
                 for x in range(-12, 13))


def screen_points(points, box):
    x0, y0, x1, y1 = box
    xs, ys = zip(*points)
    cx, cy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
    scale = min((x1-x0)/(max(xs)-min(xs)), (y1-y0)/(max(ys)-min(ys)))
    return tuple(((x0+x1)/2+(x-cx)*scale, (y0+y1)/2-(y-cy)*scale)
                 for x, y in points)


def time_label(ms):
    return f"{ms // 60000:02d}:{ms // 1000 % 60:02d}"


def validate_audio(path, expected_ms):
    with wave.open(str(path), "rb") as handle:
        seconds = handle.getnframes()/handle.getframerate()
        if abs(seconds-expected_ms/1000) > 1/handle.getframerate():
            raise ValueError("The audition WAV must match the score duration exactly")
        return {"sample_rate": handle.getframerate(), "channels": handle.getnchannels(),
                "sample_frames": handle.getnframes(), "duration_seconds": seconds}


class Renderer:
    def __init__(self):
        loaded = modules()
        self.engine = loaded["orchestra"]
        self.catalog = loaded["orchestra_instruments"].INSTRUMENTS
        self.score, self.acts = audition_score(loaded)
        self.title_font = font(42, True)
        self.name_font = font(20, True)
        self.body_font = font(17)
        self.small_font = font(14)
        self.base = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
        draw = ImageDraw.Draw(self.base)
        draw.text((32, 24), "THE GREAT CHRISTMAS SYMPHONY", font=font(15, True), fill=GOLD)
        draw.text((29, 48), "Meet the orchestra", font=self.title_font, fill=TEXT)
        draw.text((32, 105), "Illustrative fixtures • shared light renderer", font=self.body_font, fill=MUTED)
        draw.text((1008, 30), "12 performers  ·  120 BPM", font=font(19, True), fill=TEXT)
        draw.text((1008, 61), "Music and light use the same notes", font=self.body_font, fill=MUTED)
        self.tiles = []
        for index, (key, instrument) in enumerate(self.catalog.items()):
            column, row = index % 4, index // 4
            left, top = 32+column*348, 154+row*234
            right, bottom = left+332, top+218
            box = (left, top, right, bottom)
            draw.rounded_rectangle(box, radius=14, fill=SURFACE, outline=(33, 45, 65), width=1)
            draw.text((left+16, top+14), instrument.name, font=self.name_font, fill=TEXT)
            draw.text((right-35, top+17), f"{index+1:02}", font=self.small_font, fill=MUTED)
            points = fixture_points(instrument)
            screen = screen_points(points, (left+32, top+55, right-32, top+153))
            for x, y in screen:
                draw.ellipse((x-1.55, y-1.55, x+1.55, y+1.55), fill=(42, 53, 72))
            caption = CAPTIONS[key].split(" / ")
            draw.text((left+16, top+170), caption[0], font=self.body_font, fill=MUTED)
            draw.text((left+16, top+192), caption[1], font=self.small_font, fill=MUTED)
            self.tiles.append((box, points, screen, self.score.tracks[index]))

    def frame(self, index):
        time_ms = self.engine.frame_time(index, FPS)
        if not 0 <= time_ms < self.score.duration_ms:
            raise ValueError("Frame outside audition score")
        active = min(len(self.tiles)-1, time_ms//6000)
        image = self.base.copy()
        draw = ImageDraw.Draw(image)
        box, points, screen, track = self.tiles[active]
        instrument = self.catalog[track.role]
        rgb = self.engine.render(points, track.preset, track.notes, time_ms,
                                 brightness=1, seed=self.score.seed)
        draw.rounded_rectangle(box, radius=14, outline=GOLD, width=3)
        for i, (x, y) in enumerate(screen):
            color = tuple(rgb[3*i:3*i+3])
            if max(color):
                halo = tuple(max(SURFACE[j], round(c*.2)) for j, c in enumerate(color))
                draw.ellipse((x-4.3, y-4.3, x+4.3, y+4.3), fill=halo)
                draw.ellipse((x-2.0, y-2.0, x+2.0, y+2.0), fill=color)
        label = instrument.name + (" · visual cues only" if track.role == "baton" else " · now playing")
        if track.role == "sleigh":
            label += " · GM tambourine sound"
        draw.text((32, 854), label, font=self.body_font, fill=GOLD)
        clock = f"{time_label(time_ms)} / {time_label(self.score.duration_ms)}"
        draw.text((1276, 854), clock, font=self.body_font, fill=TEXT)
        draw.rounded_rectangle((32, 883, WIDTH-32, 888), radius=2, fill=(42, 53, 72))
        progress = (index+1)/(self.score.duration_ms*FPS/1000)
        draw.rounded_rectangle((32, 883, 32+(WIDTH-64)*progress, 888), radius=2, fill=GOLD)
        return image


def render_video(audio, output, *, still=None, still_at_ms=54150, still_only=False):
    renderer = Renderer()
    audio = Path(audio)
    output = Path(output)
    audio_info = validate_audio(audio, renderer.score.duration_ms)
    frame_count = renderer.score.duration_ms*FPS//1000
    if still is not None:
        still = Path(still)
        still.parent.mkdir(parents=True, exist_ok=True)
        frame = renderer.engine.frame_index(still_at_ms, FPS)
        renderer.frame(frame).save(still)
    if still_only:
        return {"still": str(still), "audio": audio_info}
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for video export")
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}",
               "-r", str(FPS), "-i", "pipe:0", "-i", str(audio),
               "-map", "0:v:0", "-map", "1:a:0", "-frames:v", str(frame_count),
               "-t", str(renderer.score.duration_ms/1000),
               "-c:v", "libx264", "-preset", "fast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
               "-metadata", "title=Christmas Orchestra - Instrument Auditions",
               "-movflags", "+faststart", str(output)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for index in range(frame_count):
            process.stdin.write(renderer.frame(index).tobytes())
        process.stdin.close()
        errors = process.stderr.read().decode("utf-8", errors="replace")
        status = process.wait()
        if status:
            raise RuntimeError("ffmpeg failed: " + errors)
    except BaseException:
        process.kill()
        process.wait()
        raise
    result = {
        "video": str(output.resolve()), "width": WIDTH, "height": HEIGHT,
        "fps": FPS, "frames": frame_count, "duration_ms": renderer.score.duration_ms,
        "audio": audio_info, "audio_sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
        "renderer": "custom_components/twinkly_area_state/orchestra.py",
        "geometry": "illustrative synthetic bushes and panes",
        "still": str(still.resolve()) if still else None,
    }
    output.with_suffix(".json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--still", type=Path)
    parser.add_argument("--still-at-ms", type=int, default=54150)
    parser.add_argument("--still-only", action="store_true")
    args = parser.parse_args()
    if args.still_only and not args.still:
        parser.error("--still-only requires --still")
    result = render_video(args.audio, args.output, still=args.still,
                          still_at_ms=args.still_at_ms, still_only=args.still_only)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
