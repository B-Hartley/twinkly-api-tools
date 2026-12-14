"""Pure recovery policy: no device I/O and no automatic show restart."""
from math import isfinite

FAILURE_SECONDS = 600
RELOAD_COOLDOWN = 3600
DISCOVERY_GRACE = 60
DISCOVERY_PROBE_INTERVAL = 60


def reload_blocker(ctx, scheduler, clock, wall, last_attempt, *, own_wire_lock=False):
    """Return the first safety gate preventing reload, or None.

    Diagnostics and the decision itself share this policy. An absent blocker
    is not a request to reload; a separate failure threshold must be met.
    """
    if ctx.get("recovery_reloading"):
        return "reload_in_progress"
    if not scheduler.idle():
        return "scheduler_suspended"
    if (getattr(scheduler, "manual_holds_dirty", False)
            or getattr(scheduler, "hold_storage_status", None) == "save_failed"):
        return "manual_hold_storage"
    show = ctx["show"]
    if (show.status != "idle" or getattr(show, "prepared", None) is not None
            or getattr(show, "_pending_audio_cleanup", None) is not None
            or getattr(show, "lights", None) is not None
            or getattr(show, "house_lights", None) is not None
            or scheduler.house_task is not None or scheduler.house_controller is not None):
        return "show_or_house_activity"
    for name in ("soak", "visitor"):
        task = getattr(ctx.get(name), "task", None)
        if task is not None and not task.done():
            return name + "_activity"
    maintenance = ctx["maintenance"]
    transition = getattr(maintenance, "transition", None)
    if (getattr(maintenance, "enabled", False) or getattr(maintenance, "draining", False)
            or (transition is not None and transition.locked())):
        return "maintenance"
    lock = ctx.get("lock")
    if lock is not None and lock.locked() and not own_wire_lock:
        return "controller_io"
    # Reload would discard scheduler-owned, in-memory transition intent.
    # Never abandon a pending restoration, shutdown or daylight resume, even
    # if the persistent failure belongs to a different physical group.
    if any(g.active or g.error or getattr(g, "_flourish_recovery", None)
           or getattr(g, "flourish_render", None)
           for g in ctx.get("virtual_groups", [])):
        return "stream_or_group_error"
    groups = list(scheduler.groups())
    for key, group in groups:
        state = scheduler.state(key)
        if (state.get("daylight_resume") or state.get("recovery_shutdown")
                or state.get("window_shutdown_generation") is not None
                or state.get("daylight_shutdown_generation") is not None
                or state.get("custom") is not None
                or state.get("until", 0) > clock
                or state.get("override", 0) > clock):
            return "display_transition_or_override"
    if last_attempt is not None:
        if not isfinite(last_attempt):
            return "invalid_cooldown"
        if wall - last_attempt < RELOAD_COOLDOWN:
            return "reload_cooldown"
    return None


def safe_to_reload(ctx, scheduler, clock, wall, last_attempt, *, own_wire_lock=False):
    return reload_blocker(ctx, scheduler, clock, wall, last_attempt,
                          own_wire_lock=own_wire_lock) is None


def eligible(ctx, scheduler, clock, wall, last_attempt):
    return (safe_to_reload(ctx, scheduler, clock, wall, last_attempt)
            and transport_failure_threshold_met(scheduler, clock))


def transport_failure_threshold_met(scheduler, clock):
    """A sustained native-playback transport failure, regardless of safety gates."""
    return any(
        scheduler.profile(key).enabled and group.native_effect
        and not scheduler.state(key).get("daylight_block", False)
        and scheduler.state(key).get("transport_failure_since") is not None
        and clock - scheduler.state(key)["transport_failure_since"] >= FAILURE_SECONDS
        and scheduler.state(key).get("communication_failures", 0) >= 3
        for key, group in scheduler.groups()
    )

def discovery_candidates(ctx, scheduler, clock, wall, last_attempt, *, own_wire_lock=False):
    """Select only startup transport failures, never configuration errors."""
    if not safe_to_reload(ctx, scheduler, clock, wall, last_attempt,
                          own_wire_lock=own_wire_lock):
        return []
    # A startup retry is less urgent than preserving a healthy native movie.
    # Reuse the last-resort reload policy, but wait for quiet displays.
    if any(getattr(group, "native_effect", None)
           for group in ctx.get("virtual_groups", [])):
        return []
    snapshot = ctx.get("discovery", {})
    since = ctx.get("discovery_retry_since")
    if (snapshot.get("status") != "complete" or since is None
            or clock - since < DISCOVERY_GRACE):
        return []
    configured = {device["ip"] for device in ctx.get("devices", [])}
    return [row for row in snapshot.get("controllers", [])
            if row.get("status") == "unavailable"
            and row.get("stage") == "gestalt" and row.get("retryable") is True
            and row.get("ip") in configured]
