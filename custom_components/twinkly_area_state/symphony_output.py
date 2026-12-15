"""Optional, revision-specific rehearsal settings. Never grant production access."""
import hashlib
import json


def validate_output(settings):
    """Only store settings that affect this rehearsal. URLs stay in service calls."""
    fields = {"brightness_pct", "audio", "symphony_house"}
    if not isinstance(settings, dict) or not fields <= settings.keys():
        raise ValueError("Specify Twinkly brightness, audio and house selection")
    if type(settings["audio"]) is not bool or type(settings["symphony_house"]) is not bool:
        raise ValueError("Audio and house selection must be boolean")

    def integer(key, low, high):
        value = settings.get(key)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} must be an integer from {low} to {high}")

    integer("brightness_pct", 1, 10)
    if settings["symphony_house"]:
        fields.add("house_brightness_pct")
        integer("house_brightness_pct", 1, 25)
    if settings["audio"]:
        fields.update(("volume", "offset_ms"))
        volume = settings.get("volume")
        if (type(volume) not in (int, float) or not 0 <= volume <= 1
                or round(volume, 2) != volume):
            raise ValueError("Use whole percentage points for volume from 0 to 100%")
        integer("offset_ms", -2000, 2000)
    if settings.keys() != fields:
        raise ValueError("Unexpected or inactive rehearsal setting")
    return dict(settings)


def approval_id(name, profile):
    """Tie the confirmed settings to one reviewed map, wire layout and release."""
    payload = [name, profile["revision"], profile["fingerprint"], profile["physical_fingerprint"],
               profile["show_revision"], validate_output(profile["output_profile"])]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()


def approved_output(name, profile):
    """Legacy and flexible seasons still use the existing rehearsal limits."""
    if "output_profile" not in profile and "output_approval" not in profile:
        return None
    if ("output_profile" not in profile or not profile.get("reviewed")
            or profile.get("output_approval") != approval_id(name, profile)):
        raise ValueError("Rehearsal settings changed or unapproved. Save and review a new draft.")
    return dict(profile["output_profile"])
