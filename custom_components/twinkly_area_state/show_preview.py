"""Read-only, browser-local Christmas show preview data."""
import base64
import json
import math
from pathlib import Path

import voluptuous as vol
from homeassistant.components import websocket_api

from .const import DOMAIN
from .show import SHOW_VARIANTS, build_timeline
from .preview_archive import archive_preview, archived_instrument_fixtures, GROUP_KEY

PROGRAMMES = {**SHOW_VARIANTS, "countdown": "countdown_test.json"}


def load_preview_plan(variant):
    plan = json.loads(Path(__file__).with_name(PROGRAMMES[variant]).read_text(encoding="utf-8"))
    timeline, duration = build_timeline(plan)
    return {"name": plan.get("name", "Countdown"), "soundtrack": plan["soundtrack"],
            "duration": duration, "timeline": timeline, "targets": plan["targets"],
            "narration": plan.get("narration", []), "house_rooms": plan.get("house_rooms", {})}


def _points(layout, count):
    try:
        coords = layout["coordinates"]
        if len(coords) != count:
            return None
        points = [[float(p["x"]), float(p["y"])] for p in coords]
        return points if all(math.isfinite(v) for p in points for v in p) else None
    except (KeyError, TypeError, ValueError):
        return None


def preview_geometry(ctx, archive):
    """Export coordinates and target memberships only; never MACs, IPs, or tokens."""
    records = archive.get("_area_manager", {}).get("groups", {})
    originals = archive.get("_area_manager", {}).get("maps_3d", {})
    maps, aliases, movies = {}, {}, {}
    for group in ctx.get("virtual_groups", []):
        leaves = []
        by_member = {}
        for entity in group.entities:
            member = getattr(entity, "member", None)
            if member is None:
                continue
            mac = member["mac"]
            index = getattr(entity, "index", None)
            partitions = group.pane_maps.get(mac, [])
            if index is None and partitions:
                continue
            if index is not None and index >= len(partitions):
                continue
            count = member["led_count"]
            indices = partitions[index] if index is not None else list(range(count))
            key = entity.show_key
            if not indices:
                continue
            saved = next((r for r in records.get(member["uid"], {}).get("members", [])
                          if r.get("mac") == mac and r.get("led_count") == count
                          and r.get("offset") == member["offset"] and r.get("size") == member["size"]
                          and r.get("role") == member["role"]), {})
            points = _points(saved.get("layout", {}), count)
            source = "2d"
            if points is None:
                original = originals.get(mac, {})
                points = _points(original.get("layout", {}), count) if original.get("led_count") == count else None
                source = "3d-projection" if points else "unmapped"
            geometry = (group.pane_geometry.get((mac, index)) if index is not None
                        else group.geometry.get(mac))
            selected = [points[i] for i in indices] if points else None
            normalized = None
            if points:
                xs, ys = zip(*points)
                dx, dy = max(xs)-min(xs), max(ys)-min(ys)
                if dx > 0 and dy > 0:
                    normalized = [[(points[i][0]-min(xs))/dx,
                                   (max(ys)-points[i][1])/dy] for i in indices]
            width = member["width"]
            # Exact static RGB(W) patterns, separated by parent vs pane cue.
            # None denotes a dynamic effect, which uses exported geometry instead.
            def pack(patterns, split):
                result = {}
                for label, frame in patterns.items():
                    if not isinstance(frame, bytes):
                        continue
                    if split:
                        frame = b"".join(frame[i*width:(i+1)*width] for i in indices)
                    if len(frame) == len(indices)*width:
                        result[label] = base64.b64encode(frame).decode("ascii")
                return result
            parent_patterns = pack(group.patterns.get(mac, {}), True)
            own_patterns = pack(group.pane_patterns.get((mac, index), {}), False) if index is not None else parent_patterns
            maps[key] = {"points": selected, "controller_xy": normalized,
                         "geometry": geometry, "source": source, "count": len(indices),
                         "width": width, "patterns": own_patterns, "parent_patterns": parent_patterns}
            leaves.append(key)
            by_member.setdefault(mac, []).append(key)
        for entity in group.entities:
            member = getattr(entity, "member", None)
            if member is not None and getattr(entity, "index", None) is None:
                aliases[entity.show_key] = by_member.get(member["mac"], [])
            elif member is None and getattr(entity, "group", None) is group:
                aliases[entity.show_key] = leaves
                movies[entity.show_key] = sorted(group.movies)
        for entity in ctx.get("combined_bushes", []):
            keys = [key for owner, member in entity.parts if owner is group
                    for key in by_member.get(member["mac"], [])]
            if keys:
                aliases.setdefault(entity.show_key, []).extend(keys)
    return {"maps": maps, "aliases": aliases, "movies": movies}


def preview_targets():
    return set().union(*(set(load_preview_plan(variant)["targets"]) for variant in SHOW_VARIANTS))


def complete_preview(data, required):
    maps, aliases = data["maps"], data["aliases"]
    leaves = aliases.get(GROUP_KEY, [])
    if not leaves or len(leaves) != len(set(leaves)):
        return False
    for key in leaves:
        m = maps.get(key, {})
        count = m.get("count", 0)
        if not count or len(m.get("points") or []) != count or len(m.get("controller_xy") or []) != count:
            return False
    covered = set(leaves)
    return all(t in covered or (aliases.get(t) and set(aliases[t]) <= covered)
               for t in required if t.startswith("light.twinkly_"))


def loaded_preview_data(ctx, archive, required):
    """Reuse the already loaded projection on HA's event loop, without I/O."""
    try:
        live = preview_geometry(ctx, archive)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return None
    if complete_preview(live, required):
        keys = live["aliases"][GROUP_KEY]
        live["mapping_status"] = {"source": "loaded_archive",
                                  "mapped_leds": sum(live["maps"][k]["count"] for k in keys),
                                  "movie_catalogue_source": "last_loaded"}
        return live
    return None


def offline_preview_data(archive, required):
    """Reconstruct the same schema from permanent storage, with no live context."""
    data = archive_preview(archive, required)
    if not complete_preview(data, required):
        raise ValueError("Incomplete archived preview")
    return data


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/show_preview",
    vol.Required("variant"): vol.In(PROGRAMMES),
})
@websocket_api.async_response
async def websocket_preview(hass, connection, msg):
    entries = [ctx for ctx in hass.data.get(DOMAIN, {}).values()
               if isinstance(ctx, dict) and "store" in ctx]
    if len(entries) != 1:
        connection.send_error(msg["id"], "not_available", "Exactly one Area Manager installation is required")
        return
    ctx = entries[0]
    try:
        plan = await hass.async_add_executor_job(load_preview_plan, msg["variant"])
        archive = await ctx["store"].async_load() or {}
        # Always require the full house footprint, even for a countdown or
        # individual movie preview. A partial discovery must not trigger fake LEDs.
        required = await hass.async_add_executor_job(preview_targets)
        data = loaded_preview_data(ctx, archive, required)
        if data is None:
            data = await hass.async_add_executor_job(offline_preview_data, archive, required)
        connection.send_result(msg["id"], {**plan, **data})
    except (ValueError, KeyError, TypeError, OSError):
        connection.send_error(msg["id"], "preview_error",
                              "No complete saved LED map available for this show. "
                              "Check the existing group archive; no controller contact was attempted.")


async def available_instrument_fixtures(hass, ctx, archive):
    """Live saved projections take precedence over unambiguous offline maps."""
    from .orchestra_preview import instrument_fixtures
    try:
        loaded = instrument_fixtures(preview_geometry(ctx, archive))
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        loaded = {}
    required = await hass.async_add_executor_job(preview_targets)
    saved = await hass.async_add_executor_job(archived_instrument_fixtures, archive, required)
    return {**saved, **loaded}


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/orchestra_fixtures",
})
@websocket_api.async_response
async def websocket_orchestra_fixtures(hass, connection, msg):
    entries = [ctx for ctx in hass.data.get(DOMAIN, {}).values()
               if isinstance(ctx, dict) and "store" in ctx]
    if len(entries) != 1:
        connection.send_error(msg["id"], "not_available", "Exactly one Area Manager installation is required")
        return
    try:
        ctx = entries[0]
        archive = await ctx["store"].async_load() or {}
        fixtures = await available_instrument_fixtures(hass, ctx, archive)
        connection.send_result(msg["id"], {"fixtures": [
            {"key": key, "count": len(fixture["points"])}
            for key, fixture in sorted(fixtures.items())]})
    except (ValueError, KeyError, TypeError, OSError, IndexError, AttributeError):
        connection.send_error(msg["id"], "preview_error", "Unable to read saved instrument maps")


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/orchestra_audition",
    vol.Required("fixture"): str,
    vol.Required("preset"): str,
    vol.Optional("bpm", default=120): vol.All(int, vol.Range(min=40,max=200)),
    vol.Optional("brightness", default=0.5): vol.All(vol.Coerce(float),vol.Range(min=0,max=1)),
    vol.Optional("start_frame", default=0): vol.All(int,vol.Range(min=0,max=599)),
    vol.Optional("count", default=30): vol.All(int,vol.Range(min=1,max=30)),
})
@websocket_api.async_response
async def websocket_orchestra_audition(hass, connection, msg):
    from .orchestra_preview import audition
    entries = [ctx for ctx in hass.data.get(DOMAIN, {}).values()
               if isinstance(ctx, dict) and "store" in ctx]
    if len(entries) != 1:
        connection.send_error(msg["id"], "not_available", "Exactly one Area Manager installation is required")
        return
    ctx = entries[0]
    try:
        archive = await ctx["store"].async_load() or {}
        fixtures = await available_instrument_fixtures(hass, ctx, archive)
        key = msg["fixture"]
        fixture = fixtures.get(key)
        if fixture is None:
            raise ValueError("Unknown, ambiguous or incomplete saved 2D fixture")
        keys, points = fixture["leaves"], fixture["points"]
        result = await hass.async_add_executor_job(
            lambda: audition(points, msg["preset"], bpm=msg["bpm"],
                             brightness=msg["brightness"], start_frame=msg["start_frame"],
                             count=msg["count"]))
        connection.send_result(msg["id"], {**result, "points": points,
                                            "fixture": key, "leaves": keys})
    except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        connection.send_error(msg["id"], "preview_error", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/symphony_preview",
    vol.Required("roles"): dict,
    vol.Required("start_frame"): vol.All(int, vol.Range(min=0,max=3599)),
    vol.Optional("count", default=15): vol.All(int,vol.Range(min=1,max=15)),
    vol.Optional("brightness", default=0.5): vol.All(vol.Coerce(float),vol.Range(min=0,max=1)),
})
@websocket_api.async_response
async def websocket_symphony_preview(hass, connection, msg):
    from .symphony_preview import preview_chunk
    entries = [ctx for ctx in hass.data.get(DOMAIN, {}).values()
               if isinstance(ctx, dict) and "store" in ctx]
    if len(entries) != 1:
        connection.send_error(msg["id"], "not_available", "Exactly one Area Manager installation is required")
        return
    ctx = entries[0]
    try:
        archive = await ctx["store"].async_load() or {}
        required = await hass.async_add_executor_job(preview_targets)
        data = loaded_preview_data(ctx, archive, required)
        if data is None:
            data = await hass.async_add_executor_job(offline_preview_data, archive, required)
        result = await hass.async_add_executor_job(
            lambda: preview_chunk(data, msg["roles"], msg["start_frame"],
                                  msg["count"], msg["brightness"]))
        connection.send_result(msg["id"], result)
    except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        connection.send_error(msg["id"], "preview_error", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/orchestra_seasons",
    vol.Required("action"): vol.In(("list","save","review","activate","assess","archive","preview","soundtrack")),
    vol.Optional("offset"): vol.All(int, vol.Range(min=0)),
    vol.Optional("output_profile"): dict,
    vol.Optional("name"): str,
    vol.Optional("roles"): dict,
    vol.Optional("revision"): vol.Any(None,vol.All(int,vol.Range(min=1))),
    vol.Optional("start_frame"): vol.All(int,vol.Range(min=0,max=3599)),
    vol.Optional("count", default=15): vol.All(int,vol.Range(min=1,max=15)),
    vol.Optional("brightness", default=0.5): vol.All(vol.Coerce(float),vol.Range(min=0,max=1)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_orchestra_seasons(hass, connection, msg):
    from homeassistant.exceptions import HomeAssistantError
    from .orchestra_seasons import SeasonLibrary, render_archived_preview
    from .symphony_history import soundtrack_chunk
    entries = [(key,ctx) for key,ctx in hass.data.get(DOMAIN, {}).items()
               if isinstance(ctx, dict) and "store" in ctx]
    if len(entries) != 1:
        connection.send_error(msg["id"], "not_available", "Exactly one Area Manager installation is required")
        return
    key,ctx = entries[0]
    if "orchestra_seasons" not in ctx:
        ctx["orchestra_seasons"] = SeasonLibrary(hass,key,ctx)
    library = ctx["orchestra_seasons"]
    try:
        action=msg["action"]
        if action=="list":
            result=await library.list()
        elif action in ("preview", "soundtrack"):
            # Archived simulation never depends on live discovery or devices.
            name, revision = msg["name"], msg["revision"]
            profile = await library.archived_profile(name, revision)
            if action == "soundtrack":
                result = await hass.async_add_executor_job(soundtrack_chunk, profile, msg["offset"])
            else:
                result = await hass.async_add_executor_job(
                    render_archived_preview, profile, msg["start_frame"],
                    msg.get("count", 15), msg.get("brightness", 0.5))
            result.update(season_name=name, season_revision=revision)
        else:
            show=ctx.get("show")
            if show is None:
                raise HomeAssistantError("Show controller unavailable; wait for setup to finish")
            # Serialize the entire mutation with Prepare/GO/Stop, including
            # geometry reads and persistence. A check before this lock could
            # approve an edit just as a show acquires the same season.
            async with show._lifecycle_lock:
                show.guard()
                if (show.prepared is not None or (show.task and not show.task.done())
                        or show.status in ("preparing", "ready", "starting", "running", "stopping")):
                    raise HomeAssistantError("Stop the prepared or active show before changing seasons")
                if (getattr(getattr(show, "lights", None), "_owned", None)
                        or getattr(getattr(show, "house_lights", None), "_owned", None)
                        or getattr(show, "_pending_audio_cleanup", None) is not None):
                    raise HomeAssistantError("Stop the previous show and finish cleanup before changing seasons")
                name=msg["name"]
                library.validate_name(name)
                archive=await ctx["store"].async_load() or {}
                if action in ("assess", "archive"):
                    # Compare only current loaded topology and its saved maps.
                    # Do not silently substitute an old offline preview.
                    geometry=preview_geometry(ctx,archive)
                    if action=="assess":
                        result=await library.assess(name,geometry,msg["revision"])
                    else:
                        result=await library.archive(name,geometry,msg["revision"])
                else:
                    required=await hass.async_add_executor_job(preview_targets)
                    geometry=loaded_preview_data(ctx,archive,required)
                    if geometry is None:
                        geometry=await hass.async_add_executor_job(offline_preview_data,archive,required)
                    if action=="save":
                        result=await library.save(name,msg["roles"],geometry,msg.get("revision"),
                                                  msg.get("output_profile"))
                    elif action=="review":
                        result=await library.review(name,geometry,msg["revision"],msg.get("output_profile"))
                    else:
                        result=await library.activate(name,geometry,msg["revision"])
        connection.send_result(msg["id"],result)
    except (HomeAssistantError,ValueError,KeyError,TypeError,OSError,IndexError) as exc:
        connection.send_error(msg["id"],"season_error",str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/symphony_preflight",
    vol.Optional("include_house", default=False): bool,
    vol.Optional("include_car", default=False): bool,
    vol.Optional("audio_base", default=""): vol.All(str, vol.Length(max=2048)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_symphony_preflight(hass, connection, msg):
    from homeassistant.exceptions import HomeAssistantError
    entries = [ctx for ctx in hass.data.get(DOMAIN, {}).values()
               if isinstance(ctx, dict) and "show" in ctx]
    if len(entries) != 1:
        connection.send_error(msg["id"], "not_available", "Exactly one Area Manager installation is required")
        return
    show = entries[0]["show"]
    try:
        async with show._lifecycle_lock:
            show.guard()
            if show.task and not show.task.done():
                raise HomeAssistantError("Stop the active show before validating")
            include_house = msg["include_house"]
            include_car = msg["include_car"]
            if include_car and not include_house:
                raise HomeAssistantError("Guest car requires house choreography")
            plan = await show._symphony_plan(include_house=include_house)
            from .show import build_timeline
            from .house_lights import HouseLights
            timeline, _ = build_timeline(plan)
            room_counts, warnings = {}, []
            if include_house:
                house = HouseLights(hass)
                room_counts = {key: len(leaves) for key, leaves in house.resolve(plan).items()}
                warnings = list(house.warnings)
            car_available = all(
                (state := hass.states.get(entity)) is not None
                and state.state not in ("unavailable", "unknown")
                for entity in ("button.jyggy_wake", "button.jyggy_flash_lights"))
            speaker = hass.states.get(plan["speaker"])
            speaker_ready = bool(speaker and speaker.state in ("idle", "standby", "off", "paused")
                                 and not speaker.attributes.get("is_volume_muted")
                                 and len(speaker.attributes.get("group_members") or [plan["speaker"]]) <= 1)
            from .symphony_audio_release import installed_audio_diagnostics
            audio_install = await hass.async_add_executor_job(
                installed_audio_diagnostics, hass.config.path("www"), msg.get("audio_base", ""))
        score = plan["_prepared_orchestra"]
        season_name, season_revision, *_ = plan["_season_identity"]
        output = plan.get("_output_profile")
        eligible = not include_car and (output is None or output["symphony_house"] == include_house)
        connection.send_result(msg["id"], {
            "mapping_valid": True,
            "live_released": False,
            "output_profile": output,
            "score_version": plan.get("_show_revision", {}).get("score_version"),
            "silent_rehearsal_available": eligible and (output is None or not output["audio"]),
            "audible_rehearsal_available": (eligible and (output is None or output["audio"]) and speaker_ready
                                            and plan["soundtrack"]["available"]
                                            and audio_install["status"] == "verified"),
            "active_season": season_name,
            "season_revision": season_revision,
            "installed_audio": audio_install,
            "silent_rehearsal_max_brightness_pct": 10,
            "house_rehearsal_max_brightness_pct": 25,
            "audio_available": plan["soundtrack"]["available"],
            "duration_seconds": plan["soundtrack"]["duration"],
            "controllers": len(score.season.controllers),
            "leds": sum(c.count for c in score.season.controllers.values()),
            "groups": sum(not key.startswith("house:") for key in plan["targets"]),
            "house_requested": include_house,
            "house_rooms": room_counts,
            "house_scenes": len(timeline),
            "house_warnings": warnings,
            "car_requested": include_car,
            "car_available": car_available,
            "speaker_ready": speaker_ready,
            "optional_skipped": score.skipped,
        })
    except (HomeAssistantError, ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        connection.send_error(msg["id"], "preflight_error", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/flourish_preview",
    vol.Required("entity_id"): str,
    vol.Required("flourish"): str,
    vol.Required("palette"): str,
    vol.Required("brightness"): vol.All(int, vol.Range(min=1,max=100)),
    vol.Required("start"): vol.All(int, vol.Range(min=0,max=299)),
    vol.Required("count"): vol.All(int, vol.Range(min=1,max=10)),
    vol.Optional("simulate_house", default=False): bool,
})
@websocket_api.async_response
async def websocket_flourish_preview(hass, connection, msg):
    from types import SimpleNamespace
    from .flourish_preview import preview_chunk, preview_house_frames
    entries = [ctx for ctx in hass.data.get(DOMAIN, {}).values()
               if isinstance(ctx, dict) and "display_scheduler" in ctx]
    if len(entries) != 1:
        connection.send_error(msg["id"], "not_available", "Exactly one Area Manager installation is required")
        return
    ctx = entries[0]
    try:
        group = dict(ctx["display_scheduler"].groups()).get(msg["entity_id"])
        if group is None:
            raise ValueError("Display is not available")
        # Snapshot immutable renderer inputs; no controller reads or writes.
        snapshot = SimpleNamespace(
            members=[dict(m) for m in group.members],
            chase_zones=[(mac,tuple(indices)) for mac,indices in group.chase_zones],
            house_zones=[tuple((mac,tuple(indices)) for mac,indices in zone) for zone in group.house_zones],
            patterns={mac: dict(patterns) for mac,patterns in group.patterns.items()})
        # Pixel indices in the flattened RGB frame, keyed by existing preview leaves.
        offsets = {}
        offset = 0
        for member in snapshot.members:
            offsets[member["mac"]] = offset
            offset += member["led_count"]
        leaves = {}
        for entity in group.entities:
            member = getattr(entity, "member", None)
            if member is None:
                continue
            mac = member["mac"]
            index = getattr(entity, "index", None)
            partitions = group.pane_maps.get(mac, [])
            if index is None and partitions:
                continue
            indices = partitions[index] if index is not None else range(member["led_count"])
            leaves[entity.show_key] = [offsets[mac] + i for i in indices]
        archive = await ctx["store"].async_load() or {}
        result = await hass.async_add_executor_job(
            preview_chunk, snapshot, archive, msg["flourish"], msg["palette"],
            msg["brightness"], msg["start"], msg["count"])
        result["leaf_indices"] = leaves
        result["house_frames"] = preview_house_frames(msg["flourish"], msg["palette"],
            msg["start"], msg["count"], result["duration"],
            msg.get("simulate_house", False) and msg["entity_id"] == "light.twinkly_front")
        connection.send_result(msg["id"], result)
    except (ValueError, KeyError, TypeError, OSError, IndexError, AttributeError) as exc:
        connection.send_error(msg["id"], "preview_error", str(exc))
