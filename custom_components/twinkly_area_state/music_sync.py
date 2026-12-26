"""Receive Music Assistant WLED Audio Sync features. No audio or device commands."""
import asyncio
import colorsys
import math
import random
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


AUTO = "Shuffle each track"
ZONES = ("conservatory tree", "presents", ICICLES, "front")
# Sample each gradient once. The frame loop only indexes a lookup table.
def _gradient(*stops):
    ramp = []
    for step in range(256):
        position = step * (len(stops) - 1) / 255
        index = min(int(position), len(stops) - 2)
        mix = position - index
        rgb = tuple(a + mix * (b - a) for a, b in zip(stops[index], stops[index+1]))
        peak = max(rgb)
        ramp.append(tuple(channel / peak for channel in rgb))
    return tuple(ramp)


RAMPS = {
    "Rainbow": tuple(colorsys.hsv_to_rgb(i / 300, .96, 1) for i in range(256)),
    "Aurora ombré": _gradient((0,1,.28), (0,.8,1), (.62,.02,1)),
    "Sunset ombré": _gradient((.4,0,1), (1,.02,.32), (1,.62,.03)),
    "Ice ombré": _gradient((.02,.08,1), (0,.86,1), (.79,.95,1)),
    "Ember ombré": _gradient((1,.01,0), (1,.28,0), (1,.85,.28)),
    "Candy cane": _gradient((1,0,.02), (1,.84,.69), (.01,1,.14)),
    "Neon": _gradient((0,1,.94), (.36,0,1), (1,0,.62)),
}


# Order follows the installed house chase, returning across the upper floor.
WINDOWS = {
    "lounge": (0, 3), "bar": (3, 4),
    "office right": (7, 3), "office left": (10, 3),
    "landing": (13, 2), "master bedroom": (15, 2),
}
# Left to right from the street. Keep physical chase slots separate from
# frequency assignment. Wider downstairs windows repeat the centre or
# bridge adjacent columns; both floors share the same level and peak.
# (columns per pane, vertical offset, vertical scale)
WINDOW_BARS = {
    "lounge": ((0, (0, 1), 1), 0., .5),
    "master bedroom": ((0, 1), .5, .5),
    "landing": ((2, 3), 0., 1.),
    "bar": ((4, 5, 5, 6), 0., .5),
    "office left": ((4, 5, 6), .5, .5),
    "office right": ((7, 8, 9), 0., 1.),
}
# Each column has overlapping FFT bins and its own slow gain recovery.
BINS = ((0, 1, 2), (2, 3, 4), (4, 5), (5, 6, 7),
        (7, 8), (8, 9, 10), (10, 11), (11, 12, 13), (13, 14), (14, 15))


BUSHES = {
    "front left bottom": 0, "front left top": 0, "front right": 1,
    "mid right": 3, "backr bush bottom": 4, "backr bush top": 4,
    "backl bush": 5,
}


def front_points(name, points, panes):
    """Cache physical pane order and normalize heights within each window pane."""
    if name not in WINDOWS and name != "front right":
        return points
    start, count = WINDOWS.get(name, (1, 2))
    if (not panes or len(panes) != count or not all(panes)
            or sorted(j for pane in panes for j in pane) != list(range(len(points)))):
        return points
    mapped = list(points)
    for i, indices in enumerate(panes):
        ys = [points[j][1] for j in indices]
        low, span = min(ys), max(ys) - min(ys)
        slot = start + (count - 1 - i if start >= 7 else i)
        for j, y in zip(indices, ys):
            mapped[j] = (slot, (y-low)/span if span else 0.)
    return tuple(mapped)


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
    front_points = staticmethod(front_points)

    def __init__(self):
        self.track = None
        self.palette = "Classic"
        self.options = dict.fromkeys(ZONES, AUTO)
        self.sock = None
        self.last = self.hit = -math.inf
        self.bands = bytes(16)
        self.volume = 0
        self.received = 0

    def change_track(self, title, artist):
        title = (title or "").strip().casefold()
        artist = (artist or "").strip().casefold()
        if not title or title in ("unknown", "unavailable"):
            return False
        if self.track and self.track[0] == title:
            if not artist or not self.track[1] or artist == self.track[1]:
                if artist:
                    self.track = (title, artist)
                return False
        self.track = (title, artist)
        self.palette = random.choice([key for key in RAMPS if key != self.palette])
        return True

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
            self.kick = -math.inf
            self.kicks = 0
            self.bar_reference = [1.] * len(BINS)
            self.bar_levels = [0.] * len(BINS)
            self.bar_peaks = [0.] * len(BINS)
            self.bar_hold = [now] * len(BINS)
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
        if rise >= 48 and now - self.kick >= .34:
            self.kick = now
            self.kicks += 1
        onset = rise >= 48 or (peak and not self.previous_peak and max(bands) >= 24)
        if onset and now - self.beat >= .34:
            self.beat = now
            self.beat_count += 1
        self.previous_peak = bool(peak)
        window_drive = []
        for i, raw_level in enumerate(bands):
            # Compare each band with its own recent level to expose quieter hits.
            energy = max(0, raw_level - 5) / 250
            delta = energy - self.mean[i]
            # Keep absolute headroom for windows. The punchy effects below
            # deliberately clip transients before smoothing.
            window_drive.append(max(0., .62 * energy + .63 * delta))
            target = min(1., max(0., .32 * energy + 1.5 * delta))
            self.mean[i] += delta * (1 - math.exp(-dt / .65))
            tau = .012 if target > self.levels[i] else .115
            self.levels[i] += (target - self.levels[i]) * (1 - math.exp(-dt / tau))
            if self.levels[i] >= self.peaks[i]:
                self.hold[i] = now + .22
            decay = max(0, now - max(self.last, self.hold[i])) * 2.3
            self.peaks[i] = max(self.levels[i], self.peaks[i] - decay)
        # Update once per packet, never once per controller. Limit gain on
        # quiet inputs and release the marker after a short hold.
        recovery = math.exp(-dt / 6.)
        for i, bins in enumerate(BINS):
            drive = max(window_drive[b] for b in bins)
            # Office Right covers bins 11-15. Leave extra space for cymbals
            # and avoid treating the loudest recent quiet sound as full scale.
            floor = 1.36 if bins[0] >= 11 else 1.05
            ref = max(floor, drive, self.bar_reference[i] * recovery)
            self.bar_reference[i] = ref
            target = drive / ref
            previous = self.bar_levels[i]
            tau = .008 if target > previous else .085
            value = previous + (target - previous) * (1 - math.exp(-dt / tau))
            self.bar_levels[i] = value
            if value >= self.bar_peaks[i]:
                self.bar_hold[i] = now + .17
            fall = 1.7 * max(0., now - max(self.last, self.bar_hold[i]))
            self.bar_peaks[i] = max(value, self.bar_peaks[i] - fall)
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
        spectrum = effect == SPECTRUM
        zone = name if name in self.options else "front"
        option = self.options[zone]
        ramp = RAMPS.get(self.palette if option == AUTO else option) if spectrum else None
        window = (spectrum and name in WINDOWS and panes
                  and len(panes) == WINDOWS[name][1] and all(panes))
        bush = spectrum and name in BUSHES
        roof = spectrum and name == "icicles"
        if window or bush or roof:
            elapsed = max(0., now - self.beat)
            kick_age = max(0., now - self.kick)
            # Alternate the direction of each bass wave, never run a free clock.
            reverse = self.kicks % 2 == 0
            bass_drive = max(self.levels[:4])
            if window:
                columns, offset, scale = WINDOW_BARS[name]
                values = {}
                for pane, column in zip(panes, columns):
                    indices = column if isinstance(column, tuple) else (column,)
                    value = max(self.bar_levels[j] for j in indices)
                    peak = max(self.bar_peaks[j] for j in indices)
                    slot = points[pane[0]][0]
                    marker = None
                    if peak > .025 and offset < peak <= offset + scale:
                        # Snap to an actual row, including sparse LED layouts.
                        marker = min((points[j][1] for j in pane),
                                     key=lambda h: abs(offset + scale * h - peak))
                    values[slot] = value, marker
        bars = spectrum and name == ICICLES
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
        tree = spectrum and name in ("conservatory tree", "light tree")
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
            if bush:
                stop = band if name == "front right" and band in (1, 2) else BUSHES[name]
                distance = 5 - stop if reverse else stop
                wave = max(0., 1 - abs(kick_age - distance * .058) / .135)
                strength = min(1., .52 * bass_drive + wave)
                colour = (1., .16 + .55 * wave, .025) if not reverse else (.8, .1, 1.)
            elif window:
                value, marker = values[band]
                y = offset + scale * height
                strength = min(1., max(0., (value - y) * 24))
                colour = ((1., .035, 0.) if y >= .82 else
                          (1., .48, 0.) if y >= .55 else (.01, 1., .08))
                if height == marker:
                    strength, colour = 1., (1., 1., 1.)
            elif roof:
                # High-frequency transients fall from the roof in staggered drops.
                treble = self.levels[11 + band * 5 // 16]
                drop = max(0., 1 - abs(1 - height - elapsed * 3 + (band % 4) * .08) * 4)
                strength = min(1., 1.5 * treble + .7 * drop)
                colour = (.14 + .86 * drop, .68 + .32 * drop, 1.)
            elif bars:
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
            if ramp and colour != (1, 1, 1):
                # Match upstairs and downstairs bars along the same vertical axis.
                if window:
                    position = y
                elif gifts:
                    position = (.92, .5, .08)[role]
                elif bush:
                    position = stop / 5
                elif roof or bars:
                    position = band / 15
                else:
                    position = height
                colour = ramp[max(0, min(255, round(position * 255)))]
            if width == 4:
                result.append(0)
            for channel, floor in zip(colour, base):
                result.append(round(floor + (brightness - floor) * channel * strength * fade))
        return bytes(result)
