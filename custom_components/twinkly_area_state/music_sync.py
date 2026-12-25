"""Receive Music Assistant WLED Audio Sync features. No audio or device commands."""
import asyncio
import colorsys
import math
import socket
import struct
import time

GROUP = "239.0.0.1"
PORT = 11988
PACKET = struct.Struct("<6s2xffBx16s2xff")
SPECTRUM = "Music spectrum"
PULSE = "Music gold pulse"
EFFECTS = (SPECTRUM, PULSE)
PALETTE = tuple(colorsys.hsv_to_rgb(i / 20, .88, 1) for i in range(16))


ICICLES = "conservatory icicles"
BASS_LIGHTS = {"conservatory tree", "presents"}


def positions(layout, count, name=""):
    """Map X to band and Y to height, with wire order for unmapped strips."""
    try:
        points = layout["coordinates"]
        if len(points) != count:
            raise ValueError
        xs, ys = ([float(p[k]) for p in points] for k in ("x", "y"))
        if not all(map(math.isfinite, xs + ys)):
            raise ValueError
        left, bottom = min(xs), min(ys)
        width, height = max(xs) - left, max(ys) - bottom
        if not math.isfinite(width + height) or not width:
            raise ValueError
        if name.strip().casefold() == ICICLES and height:
            # Give each column its own floor, including shorter drops.
            columns = [min(15, int(16 * (x-left)/width)) for x in xs]
            rows = [sorted(set(y for b, y in zip(columns, ys) if b == i))
                    for i in range(16)]
            return tuple((b, (rows[b].index(y) + .5) / len(rows[b]))
                         for b, y in zip(columns, ys))
        return tuple((min(15, int(16 * (x-left)/width)),
                      (y-bottom)/height if height else 0)
                     for x, y in zip(xs, ys))
    except (KeyError, ValueError, TypeError, OverflowError):
        return tuple((i * 16 // count, 0) for i in range(count))


class MusicSync:
    """One bounded snapshot shared by all lights. Socket exists only when enabled."""
    effects = EFFECTS
    positions = staticmethod(positions)

    def __init__(self):
        self.sock = None
        self.last = self.hit = -math.inf
        self.bands = bytes(16)
        self.volume = 0
        self.received = 0

    def start(self, interface="0.0.0.0"):
        if self.sock is not None:
            return
        loop = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setblocking(False)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((GROUP, PORT))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                            socket.inet_aton(GROUP) + socket.inet_aton(interface))
            loop.add_reader(sock.fileno(), self._read)
        except BaseException:
            sock.close()
            raise
        self.sock = sock

    def stop(self):
        if self.sock is not None:
            asyncio.get_running_loop().remove_reader(self.sock.fileno())
            self.sock.close()
            self.sock = None
        self.last = self.hit = -math.inf
        self.received = 0

    def _read(self):
        if self.sock is None:
            return
        try:
            data = self.sock.recv(PACKET.size + 1)
        except BlockingIOError:
            return
        self.accept(data, time.monotonic())

    def accept(self, data, now):
        if len(data) != PACKET.size:
            return
        header, raw, volume, peak, bands, magnitude, frequency = PACKET.unpack(data)
        if (header != b"00002\0" or peak > 1 or not 0 <= volume <= 255
                or not all(map(math.isfinite, (raw, magnitude, frequency)))):
            return
        self.received += 1
        dt = now - self.last
        if dt >= 1 or dt < 0:
            self.tree_level = 0.
            self.beat = -math.inf
            self.beat_count = 0
            self.previous_peak = False
            self.mean = [0.] * 16
            self.bands = bytes(16)
            self.levels = [0.] * 16
            self.peaks = [0.] * 16
            self.hold = [now] * 16
            dt = .05
        # Detect fresh bass attacks, not sustained loudness or a held peak bit.
        rise = sum(max(0, a-b) for a, b in zip(bands[:4], self.bands[:4]))
        onset = rise >= 48 or (peak and not self.previous_peak and max(bands) >= 24)
        if onset and now - self.beat >= .34:
            self.beat = now
            self.beat_count += 1
        self.previous_peak = bool(peak)
        for i, raw_level in enumerate(bands):
            # Compare each band with its own recent level to expose quieter hits.
            energy = max(0, raw_level - 5) / 250
            delta = energy - self.mean[i]
            target = min(1., max(0., .32 * energy + 1.5 * delta))
            self.mean[i] += delta * (1 - math.exp(-dt / .65))
            tau = .012 if target > self.levels[i] else .115
            self.levels[i] += (target - self.levels[i]) * (1 - math.exp(-dt / tau))
            if self.levels[i] >= self.peaks[i]:
                self.hold[i] = now + .22
            decay = max(0, now - max(self.last, self.hold[i])) * 2.3
            self.peaks[i] = max(self.levels[i], self.peaks[i] - decay)
        # One envelope for the whole tree. Rise on attacks and fall smoothly.
        target = min(1., .9 * max(self.levels[:6]) + .35 * max(self.levels[6:])
                     + .25 * min(volume, max(bands)) / 255)
        self.tree_level = max(target, self.tree_level - 2.6 * dt)
        self.last, self.volume, self.bands = now, volume / 255, bands
        if peak:
            self.hit = now

    def status(self):
        if self.sock is None:
            return "disabled"
        if not self.received:
            return "waiting"
        if time.monotonic() - self.last > 1:
            return "stale"
        return "receiving" if self.volume or any(self.bands) else "silent"

    def render(self, effect, points, width, now, brightness, name="", panes=None):
        """Return wire-order bytes, fading to a dim warm background on loss."""
        age = max(0, now - self.last)
        fade = max(0, min(1, (1 - age) / .7))
        accent = max(0, 1 - max(0, now - self.hit) / .38)
        bass = max(self.bands[:4]) / 255
        level = min(1, .45 * bass + .35 * self.volume + .20 * accent)
        brightness = max(0, min(brightness, 255))
        # Preserve the dim amber floor even at full output.
        background = min(brightness, 64)
        base = (round(.08 * background), round(.035 * background), round(.01 * background))
        if not fade or not brightness:
            return bytes(((0,) if width == 4 else ()) + base) * len(points)
        name = name.strip().casefold()
        bars = effect == SPECTRUM and name == ICICLES
        pulse = effect == SPECTRUM and name in BASS_LIGHTS
        gifts = pulse and name == "presents" and panes and len(panes) == 3
        if gifts:
            # Use the verified controller partitions, independent of group X order.
            roles = [None] * len(points)
            for role, indices in enumerate(panes):
                ys = [points[j][1] for j in indices]
                bottom, span = min(ys), max(ys) - min(ys)
                for k, j in enumerate(indices):
                    y = (ys[k] - bottom) / span if span else k / len(indices)
                    roles[j] = (role, y)
            low = min(1., 1.3 * max(self.levels[:4]))
            middle = min(1., 1.25 * max(self.levels[4:11]))
            high = min(1., 1.6 * max(self.levels[11:]))
        tree = pulse and name == "conservatory tree"
        if tree:
            fill = max(0., self.tree_level - 2.6 * max(0., age - .12))
        elif pulse and not gifts:
            bass_level = .35 * max(self.levels[:4])
            phase = max(0., now - self.beat) / .33
            tint = PALETTE[(self.beat_count * 5) % 16]
        if bars:
            # Select the closest actual LED even on sparse vertical drops.
            markers = [None] * 16
            for b, h in points:
                if markers[b] is None or abs(h-self.peaks[b]) < abs(markers[b]-self.peaks[b]):
                    markers[b] = h
        result = bytearray()
        for index, (band, height) in enumerate(points):
            if bars:
                strength = float(height <= self.levels[band] and self.levels[band] > 0)
                colour = ((1, .05, 0) if height >= .8 else
                          (1, .55, 0) if height >= .55 else (.02, 1, .12))
                if self.peaks[band] > .06 and height == markers[band]:
                    flash = max(0., 1 - max(0., now - self.beat) / .145)
                    strength, colour = .4 + .6 * flash, (1, 1, 1)
            elif tree:
                strength = float(fill > .02 and height <= fill)
                colour = ((1, .04, 0) if height >= .83 else
                          (1, .52, .01) if height >= .6 else (.015, 1, .1))
                if strength and height > fill - .065:
                    colour = (1, 1, 1)
            elif gifts:
                role, y = roles[index]
                if role == 0:  # Small: high percussion
                    strength, colour = high ** 2, (.55, .85, 1)
                elif role == 1:  # Medium: rising midrange fill
                    strength = min(1., max(0., (middle - y) * 8 + middle))
                    colour = (.05, 1, .55)
                else:  # Large: bass drum
                    strength, colour = low, (1, .16 + .4 * low, .025)
            elif pulse:
                # Fallback for presents without verified partitions.
                pos = band / 15
                if self.beat_count % 2:
                    pos = 1 - pos
                wave = max(0., 1 - abs(pos - phase * 1.35) / .35)
                strength = max(bass_level, min(1., 1.65 * wave))
                colour = tint if wave else (1, .52, .12)
            elif effect == SPECTRUM:
                energy = self.bands[band] / 255
                strength = energy * min(1, max(0, 8 * (energy - height) + 1))
                colour = PALETTE[band]
            else:
                strength = level * (.7 + .3 * (1 - height))
                colour = (1, .48 + .22 * accent, .09 + .24 * accent)
            if width == 4:
                result.append(0)
            for channel, floor in zip(colour, base):
                result.append(round(floor + (brightness - floor) * channel * strength * fade))
        return bytes(result)
