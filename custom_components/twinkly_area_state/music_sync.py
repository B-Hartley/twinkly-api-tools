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


def positions(layout, count):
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

    def render(self, effect, points, width, now, brightness):
        """Return wire-order bytes, fading to a dim warm background on loss."""
        age = max(0, now - self.last)
        fade = max(0, min(1, (1 - age) / .7))
        accent = max(0, 1 - max(0, now - self.hit) / .38)
        bass = max(self.bands[:4]) / 255
        level = min(1, .45 * bass + .35 * self.volume + .20 * accent)
        cap = min(brightness, 64)
        base = (round(.08 * cap), round(.035 * cap), round(.01 * cap))
        if not fade or not brightness:
            return bytes(((0,) if width == 4 else ()) + base) * len(points)
        result = bytearray()
        for band, height in points:
            if effect == SPECTRUM:
                energy = self.bands[band] / 255
                strength = energy * min(1, max(0, 8 * (energy - height) + 1))
                colour = PALETTE[band]
            else:
                strength = level * (.7 + .3 * (1 - height))
                colour = (1, .48 + .22 * accent, .09 + .24 * accent)
            if width == 4:
                result.append(0)
            for channel, floor in zip(colour, base):
                result.append(round(floor + (cap - floor) * channel * strength * fade))
        return bytes(result)
