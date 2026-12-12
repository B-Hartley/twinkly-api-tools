"""Pure recovery policy: no device I/O and no automatic show restart."""
from math import isfinite

FAILURE_SECONDS = 600
RELOAD_COOLDOWN = 3600

def eligible(ctx, scheduler, clock, wall, last_attempt):
    if not scheduler.idle() or ctx.get("recovery_reloading"):
        return False
    show = ctx["show"]
    if (show.status != "idle" or getattr(show, "prepared", None) is not None
            or getattr(show, "_pending_audio_cleanup", None) is not None
            or getattr(show, "lights", None) is not None
            or getattr(show, "house_lights", None) is not None
            or scheduler.house_task is not None or scheduler.house_controller is not None):
        return False
    for name in ("soak", "visitor"):
        task = getattr(ctx.get(name), "task", None)
        if task is not None and not task.done():
            return False
    if getattr(ctx["maintenance"], "draining", False):
        return False
    lock = ctx.get("lock")
    if lock is not None and lock.locked():
        return False
    # Reload would discard scheduler-owned, in-memory transition intent.
    # Never abandon a pending restoration, shutdown or daylight resume, even
    # if the persistent failure belongs to a different physical group.
    if any(g.active or g.error or getattr(g, "_flourish_recovery", None)
           or getattr(g, "flourish_render", None)
           for g in ctx.get("virtual_groups", [])):
        return False
    groups = list(scheduler.groups())
    for key, group in groups:
        state = scheduler.state(key)
        if (state.get("daylight_resume") or state.get("recovery_shutdown")
                or state.get("custom") is not None
                or state.get("until", 0) > clock
                or state.get("override", 0) > clock):
            return False
    if last_attempt is not None:
        if not isfinite(last_attempt) or wall - last_attempt < RELOAD_COOLDOWN:
            return False
    return any(
        scheduler.profile(key).enabled and group.native_effect
        and not scheduler.state(key).get("daylight_block", False)
        and scheduler.state(key).get("transport_failure_since") is not None
        and clock - scheduler.state(key)["transport_failure_since"] >= FAILURE_SECONDS
        and scheduler.state(key).get("communication_failures", 0) >= 3
        for key, group in groups
    )
