"""Pure display scheduling policy; times are local wall-clock minutes."""
from dataclasses import dataclass
from math import isfinite


def minute(value):
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise ValueError("Expected HH:MM")
    h, m = value.split(":")
    if not (h.isdigit() and m.isdigit() and 0 <= int(h) < 24 and 0 <= int(m) < 60):
        raise ValueError("Invalid time")
    return int(h) * 60 + int(m)


@dataclass(frozen=True)
class DailySchedule:
    """Validated timing and brightness shared by weekday and weekend profiles."""
    morning_start: str
    morning_peak: str
    evening_start: str
    evening_end: str
    morning_min: int
    morning_max: int
    evening_max: int
    evening_min: int
    flourish_start: str
    flourish_end: str

    def __post_init__(self):
        points = [minute(t) for t in (self.morning_start, self.morning_peak,
                                     self.evening_start, self.evening_end)]
        if points != sorted(set(points)):
            raise ValueError("Brightness times must be strictly increasing")
        if minute(self.flourish_start) >= minute(self.flourish_end):
            raise ValueError("Invalid flourish window")
        for value in (self.morning_min, self.morning_max, self.evening_max, self.evening_min):
            if type(value) is not int or not 1 <= value <= 100:
                raise ValueError("Brightness must be 1–100")

    def brightness(self, now):
        t = now.hour * 60 + now.minute
        points = [(minute(self.morning_start), self.morning_min),
                  (minute(self.morning_peak), self.morning_max),
                  (minute(self.evening_start), self.evening_max),
                  (minute(self.evening_end), self.evening_min)]
        if t <= points[0][0]:
            return points[0][1]
        for (a, x), (b, y) in zip(points, points[1:]):
            if t <= b:
                return round(x + (y - x) * (t - a) / (b - a))
        return points[-1][1]

    def permits_display(self, now):
        """The operating window includes morning start, excludes evening end."""
        return minute(self.morning_start) <= now.hour * 60 + now.minute < minute(self.evening_end)

    def permits_flourish(self, now):
        return (self.permits_display(now)
                and minute(self.flourish_start) <= now.hour * 60 + now.minute < minute(self.flourish_end))


SCHEDULE_FIELDS = ("morning_start", "morning_peak", "evening_start", "evening_end", "morning_min", "morning_max", "evening_max", "evening_min", "flourish_start", "flourish_end")


@dataclass(frozen=True)
class DisplayProfile:
    enabled: bool = True
    auto_start: bool = False
    daylight_enabled: bool = True
    daylight_sensor: str = "sensor.drive_illuminance"
    daylight_lux: int = 5
    daylight_off_lux: int = 0  # 0 preserves the legacy single threshold
    daylight_minutes: int = 5
    daylight_off_minutes: int = 10
    daylight_min_on_minutes: int = 20
    daylight_min_off_minutes: int = 10
    morning_start: str = "05:30"
    morning_peak: str = "07:30"
    evening_start: str = "16:00"
    evening_end: str = "22:00"
    morning_min: int = 25
    morning_max: int = 100
    evening_max: int = 100
    evening_min: int = 25
    movie_seconds: int = 60
    flourish_seconds: int = 120
    flourish_movie_seconds: int = 5
    flourish_brightness: int = 100
    hourly_flourish: bool = False
    hourly_seconds: int = 300
    flourish_start: str = "16:00"
    flourish_end: str = "21:00"
    override_minutes: int = 60
    movies: tuple = ()
    flourish_movies: tuple = ()
    custom_flourishes: tuple = ("Window pane chase", "Bush chase", "Grand illumination", "Candy cane", "Christmas magic", "Countdown")
    palettes: tuple = ()
    house_participation: str = "away"
    weekend_enabled: bool = False
    weekend_morning_start: str | None = None
    weekend_morning_peak: str | None = None
    weekend_evening_start: str | None = None
    weekend_evening_end: str | None = None
    weekend_morning_min: int | None = None
    weekend_morning_max: int | None = None
    weekend_evening_max: int | None = None
    weekend_evening_min: int | None = None
    weekend_flourish_start: str | None = None
    weekend_flourish_end: str | None = None
    allow_manual_daylight: bool = False

    def __post_init__(self):
        if type(self.daylight_enabled) is not bool or not isinstance(self.daylight_sensor, str) or not self.daylight_sensor.startswith("sensor."):
            raise ValueError("Invalid daylight sensor or enable setting")
        if type(self.daylight_lux) is not int or not 1 <= self.daylight_lux <= 100000 or type(self.daylight_minutes) is not int or not 1 <= self.daylight_minutes <= 60:
            raise ValueError("Invalid daylight threshold or delay")
        if type(self.daylight_off_lux) is not int or not (self.daylight_off_lux == 0 or self.daylight_lux <= self.daylight_off_lux <= 100000):
            raise ValueError("Switch-off threshold must be zero or at least the switch-on threshold")
        for value in (self.daylight_off_minutes, self.daylight_min_on_minutes, self.daylight_min_off_minutes):
            if type(value) is not int or not 0 <= value <= 60:
                raise ValueError("Invalid daylight stability interval")
        from .house_flourish import POLICIES
        if self.house_participation not in POLICIES:
            raise ValueError("Invalid house participation policy")
        from .flourish_library import DURATIONS, PALETTES
        for values, allowed in ((self.custom_flourishes, DURATIONS), (self.palettes, PALETTES)):
            if not isinstance(values, (tuple, list)) or any(not isinstance(v, str) or v not in allowed for v in values):
                raise ValueError("Invalid custom flourish or palette")
        base = {key: getattr(self, key) for key in SCHEDULE_FIELDS}
        object.__setattr__(self, "_weekday", DailySchedule(**base))
        overrides = {key: getattr(self, "weekend_" + key) for key in SCHEDULE_FIELDS}
        try:
            weekend = DailySchedule(**{**base, **{key: value for key, value in overrides.items()
                                                   if value is not None}})
        except ValueError as exc:
            raise ValueError(f"Weekend schedule: {exc}") from exc
        object.__setattr__(self, "_weekend", weekend)
        if type(self.flourish_brightness) is not int or not 1 <= self.flourish_brightness <= 100:
            raise ValueError("Brightness must be 1–100")
        for v in (self.movie_seconds, self.flourish_seconds, self.flourish_movie_seconds,
                  self.hourly_seconds):
            if type(v) is not int or not 5 <= v <= 3600:
                raise ValueError("Duration must be 5–3600 seconds")
        if type(self.override_minutes) is not int or not 0 <= self.override_minutes <= 1440:
            raise ValueError("Invalid manual override duration")
        for names in (self.movies, self.flourish_movies):
            if not isinstance(names, (list, tuple)) or any(
                    not isinstance(n, str) or not n.startswith("Movie: ") for n in names):
                raise ValueError("Expected stored movie names")
        if any(type(value) is not bool for value in (self.enabled, self.auto_start, self.hourly_flourish, self.allow_manual_daylight,
                                                       self.weekend_enabled)):
            raise ValueError("Expected boolean")

    def schedule_kind(self, now):
        if not self.weekend_enabled:
            return "daily"
        return "weekend" if now.weekday() >= 5 else "weekday"

    def schedule_for(self, now):
        return self._weekend if self.schedule_kind(now) == "weekend" else self._weekday

    def brightness(self, now):
        return self.schedule_for(now).brightness(now)

    def permits_display(self, now):
        return self.schedule_for(now).permits_display(now)

    def permits_flourish(self, now):
        return self.schedule_for(now).permits_flourish(now)

    def next_movie(self, catalogue, previous, flourish=False):
        configured = self.flourish_movies if flourish else self.movies
        choices = list(dict.fromkeys(n for n in (configured or sorted(catalogue)) if n in catalogue))
        if not choices:
            return None
        if previous in choices:
            return choices[(choices.index(previous) + 1) % len(choices)]
        return choices[0]
