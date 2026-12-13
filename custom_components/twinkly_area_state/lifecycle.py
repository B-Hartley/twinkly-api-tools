"""Retryable integration teardown, independent of Home Assistant platform APIs."""
import logging

_LOGGER = logging.getLogger(__name__)


def publish_unload_state(ctx):
    scheduler = ctx.get("display_scheduler")
    if scheduler is not None:
        try:
            scheduler.notify()
        except Exception:
            _LOGGER.debug("Cannot publish unload status", exc_info=True)


async def drain_entry(ctx):
    """Stop independent producers and close owned streams before removing entities.

    Keep the entry suspended on failure. Retain references and retryable
    cleanup intent until a subsequent unload succeeds. Cancellation propagates.
    """
    ctx["unloading"] = True
    ctx["unload_errors"] = ["Cleanup in progress"]
    publish_unload_state(ctx)
    errors = []

    async def attempt(label, operation):
        try:
            await operation()
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}")
            _LOGGER.exception("Twinkly unload cleanup failed: %s", label)

    async with ctx["maintenance"].transition:
        await attempt("Recovery", ctx["recovery"].close)
        await attempt("Display scheduler", ctx["display_scheduler"].close)
        await attempt("Network soak", ctx["soak"].stop)
        await attempt("Visitor", ctx["visitor"].close)
        await attempt("Show", ctx["show"].stop)
        if getattr(ctx["show"], "_pending_audio_cleanup", None) is not None:
            errors.append("Show audio cleanup pending")
        # Wait for previously admitted capture/refresh, including no groups.
        async with ctx["lock"]:
            pass
        for index, group in enumerate(list(ctx.get("virtual_groups", [])), 1):
            await attempt(f"Controller group {index}", group.close)
        # The last admitted light command may finish and update its manual
        # hold while we are waiting for the wire lock. Flush after draining.
        await attempt("Manual display holds", ctx["display_scheduler"].flush_manual_holds)

    ctx["unload_errors"] = errors
    publish_unload_state(ctx)
    return not errors
