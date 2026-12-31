"""Prepared, scene-based playback for the explicitly started Christmas show.

The show owns only its participating groups. Controller discovery, authentication,
movie lookup and the real-time warm-up all happen before the soundtrack starts.
Normal light services retain their existing last-light-off behaviour.
"""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import logging
import time

from homeassistant.exceptions import HomeAssistantError

from .parallel import communication_error

_LOGGER = logging.getLogger(__name__)
_MODE = "/xled/v1/led/mode"
_CHASES = ("Window Chase", "House and Garden Chase", "Bush and Window Chase V2")


async def _complete(awaitables):
    """Finish every independent operation, then report the first failure."""
    results = await asyncio.gather(*awaitables, return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result
    return results


class ShowLights:
    """A bounded lighting session; all public operations are cancellation safe."""

    def __init__(self, hass, ctx, entities):
        self.hass = hass
        self.ctx = ctx
        self.entities = entities
        self.groups = []
        self._owned = set()
        self._generations = {}
        self._retained = {}
        self._movies = {}
        self._paths = {}
        self._prepared = False
        self._display_snapshot = {}

    @staticmethod
    def _bindings(entity):
        if hasattr(entity, "targets"):
            return [(group, members, None, True) for group, members in entity.targets]
        group = entity.twinkly_group
        if hasattr(entity, "member"):
            return [(group, [entity.member], getattr(entity, "index", None), False)]
        return [(group, group.members, None, False)]

    @asynccontextmanager
    async def _locked(self):
        # Integration groups normally share one lock. Deduplication also makes
        # the helper safe if independent locks are introduced in the future.
        locks = {id(group.lock): group.lock for group in self.groups}
        async with AsyncExitStack() as stack:
            for key in sorted(locks):
                await stack.enter_async_context(locks[key])
            yield

    def owns(self, group):
        return (group in self._owned
                and self._generations.get(group) == group.control_generation()
                and not group.stream_release_reason())

    def _forget(self, group):
        self._owned.discard(group)
        self._generations.pop(group,None)
        self._retained.pop(group,None)
        self._display_snapshot.pop(group,None)

    async def prepare(self, plan):
        if self._prepared or self._owned:
            raise HomeAssistantError("Release the previous show lighting session first")
        for target in plan["targets"]:
            if target not in self.entities:
                raise HomeAssistantError("Show light not registered: " + target)
            for group, _, _, _ in self._bindings(self.entities[target]):
                if group not in self.groups:
                    self.groups.append(group)
        movie_groups = set()
        for section in plan["sections"]:
            for cue in section["cues"]:
                self._check_cue(cue, set(plan["targets"]), section["duration"])
                if cue.get("stored_movie") or str(cue.get("effect", "")).startswith("Movie: "):
                    for target in cue["targets"]:
                        bindings = self._bindings(self.entities[target])
                        if len(bindings) != 1 or bindings[0][2] is not None or len(bindings[0][1]) != len(bindings[0][0].members):
                            raise HomeAssistantError("Stored movies require a complete physical group")
                        movie_groups.add(bindings[0][0])
        async with self._locked():
            for group in self.groups:
                group._prepare_resilience = True
            try:
                # No playback writes until every group has passed preflight.
                await _complete([group.validate() for group in self.groups])
                for group in self.groups:
                    modes = await group.batch_members(
                        lambda member: group.call(member, _MODE, token=group.tokens[member["mac"]]))
                    for mode in modes:
                        current = mode.get("mode")
                        if current == "rt" and group.active:
                            continue
                        if current not in ("off", "movie", "playlist", "color", "effect"):
                            raise HomeAssistantError("Stop external streaming before starting the Christmas show")
                    group.previous = modes[group.members.index(group.master)].get("mode", "off")
                for group in movie_groups:
                    await group.refresh_movies()
                    self._movies[group] = {label: ids.copy() for label, ids in group.movies.items()}
                    if not self._movies[group] and plan.get("requires_stored_movies", False):
                        raise HomeAssistantError("The finale needs at least one stored movie present on every Front controller")
                    required = plan.get("required_movies", [])
                    resolver = getattr(group, "resolve_movie", lambda effect, movies: effect if effect in movies else None)
                    missing = [name for name in required if resolver("Movie: " + name, self._movies[group]) is None]
                    ambiguous = [name for name in required
                                 if any(label.startswith("Movie: " + name + " (") for label in self._movies[group])]
                    if missing or ambiguous:
                        details = []
                        if missing:
                            coverage = getattr(group, "movie_coverage", {})
                            details.append("missing: " + ", ".join(
                                f"{name} ({coverage[name]}/{len(group.members)} controllers; UUID/name consistency required)"
                                if name in coverage else name for name in missing))
                        if ambiguous:
                            details.append("ambiguous: " + ", ".join(ambiguous))
                        raise HomeAssistantError("Required Front movie catalogue — " + "; ".join(details))
                    if self._movies[group]:
                        self._paths[group] = {group.master["mac"]: await group.movie_current_path(group.master)}
                self._validate_scenes(plan)
                duration = float(plan.get("soundtrack", {}).get("duration", sum(s["duration"] for s in plan["sections"])))
                for group in self.groups:
                    await group.batch_members(group.login, [
                        member for member in group.members
                        if group.expiry.get(member["mac"], 0) < time.monotonic() + duration + float(plan.get("prepare_hold_seconds", 0)) + 15
                    ])
                # From this point cancellation must turn off every group whose
                # mode or brightness we may have touched, even partial failures.
                if plan.get("variant") == "symphony":
                    self._display_snapshot = {
                        group: self._snapshot_display(group) for group in self.groups
                    }
                for group in self.groups:
                    self._generations[group] = group.claim_control()
                    self._owned.add(group)
                    group.cancel_flourish_recovery()
                    group.flourish_render = None
                    self._detach(group)
                    self._black(group)
                    group.native_effect = None
                    group.hold_idle = True
                # A previous native movie may be deliberately dim. Extinguish
                # it before restoring the native output level for RGB frames;
                # otherwise preparation can produce a full-brightness flash.
                await _complete([group.mode("off") for group in self.groups])
                # External app use may have changed hardware brightness.
                for group in self.groups:
                    group._native_level_pct = None
                await _complete([group.native_level(100) for group in self.groups])
                for group in self.groups:
                    group.native_brightness = 255
                await _complete([group.mode("rt") for group in self.groups])
                await _complete([group.send() for group in self.groups])
                for group in self.groups:
                    group.active = True
                    group.error = False
                    group.task = self.hass.async_create_background_task(group.run(), "Twinkly Christmas show frames")
                    group.notify()
                self._prepared = True
            except BaseException:
                # Cleanup and live cues must not inherit preflight retries.
                for group in self.groups:
                    group._prepare_resilience = False
                await self._stop_locked()
                raise
            finally:
                for group in self.groups:
                    group._prepare_resilience = False

    def check_ready(self, duration=0):
        """Check held ownership locally; Start must not redo controller I/O."""
        if not self._prepared or set(self.groups) != self._owned:
            raise HomeAssistantError("Prepared lighting session was released; prepare again")
        for group in self.groups:
            if (not self.owns(group) or not group.active or group.error or not group.hold_idle or
                    group.native_effect or not group.task or group.task.done() or group.any_on()):
                raise HomeAssistantError("Prepared lighting stream changed; prepare again")
            if any(group.expiry.get(member["mac"], 0) < time.monotonic() + duration + 15
                   for member in group.members):
                raise HomeAssistantError("Prepared controller session expired; prepare again")

    async def play_orchestra(self, prepared, clock_ms, brightness=1.0, *, cleanup_on_error=True):
        """Transfer exclusive prepared ownership to the orchestral renderer.

        The show lifecycle can retain failed ownership to stop audio before
        controller cleanup. Other callers keep immediate cleanup by default.
        """
        from .orchestra_transport import OrchestraTransport
        self.orchestra_stats = None
        transport = None
        # Include the handoff itself in the cleanup scope. Cancellation at
        # any await must not strand a group in real-time mode.
        try:
            async with self._locked():
                self.check_ready(prepared.score.duration_ms / 1000)
                transport = OrchestraTransport(
                    self.groups, prepared, lambda group: self.owns(group)
                    and self._prepared and group.task is None and group.hold_idle)
                tasks = [group.task for group in self.groups]
                for group in self.groups:
                    group.task.cancel()
                    group.task = None
                await asyncio.gather(*tasks, return_exceptions=True)
                await transport.play(clock_ms, brightness)
            return {"sent": transport.sent, "skipped": transport.skipped}
        except BaseException:
            # Failed or cancelled playback must never restore a display.
            if cleanup_on_error:
                await self.stop()
            raise
        finally:
            if transport is not None:
                self.orchestra_stats = {"sent": transport.sent, "skipped": transport.skipped}

    async def restore_orchestra_display(self):
        """Hand back known scenes and report unknown scenes deliberately left off."""
        restored_groups = 0
        unrestorable_groups = 0
        async with self._locked():
            try:
                for group in tuple(self._owned):
                    if not self.owns(group):
                        await self._stop_group(group)
                        self._forget(group)
                        unrestorable_groups += 1
                        continue
                    group.guard()
                    snapshot = self._display_snapshot.get(group, {})
                    kind = snapshot.get("kind")
                    if kind not in ("movie", "realtime"):
                        await self._stop_group(group)
                        if kind == "off":
                            restored_groups += 1
                        else:
                            unrestorable_groups += 1
                        continue
                    await self._stop_group(group)
                    if kind == "movie":
                        await group.refresh_movies()
                        movie = group.resolve_movie(snapshot["movie"], group.movies)
                        if movie is None:
                            raise HomeAssistantError("Previous movie is no longer available")
                        paths = {group.master["mac"]: await group.movie_current_path(group.master)}
                        await group.native_level(round(snapshot["brightness"] * 100 / 255))
                        await group.select_movie(paths, group.movies[movie])
                        await group.mode("movie")
                        group.native_effect = movie
                        group.native_brightness = snapshot["brightness"]
                    else:
                        await group.validate()
                        for key, value in snapshot["scene"].items():
                            setattr(group, key, value)
                        group.previous = "off"
                        await group.native_level(100)
                        await group.mode("rt")
                        group.active = True
                        group.hold_idle = False
                        await group.send()
                        group.task = self.hass.async_create_background_task(
                            group.run(), "Restored Twinkly display")
                    group.notify()
                    restored_groups += 1
                # Hand ownership back only after every restore succeeds.
                self._owned.clear()
                self._generations.clear()
                self._retained.clear()
                self._display_snapshot.clear()
                self._prepared = False
                return {"restored_groups": restored_groups,
                        "unrestorable_groups": unrestorable_groups}
            except BaseException:
                await self._stop_locked(raise_errors=False)
                raise

    @staticmethod
    def _detach(group):
        group.detach_stream()

    @staticmethod
    def _black(group):
        group.clear_stream_state()

    @classmethod
    def _snapshot_display(cls, group):
        """Copy managed display state before preparation extinguishes it.

        Unknown native scenes are not restorable from cached HA state.
        Capture only; replay requires a separately validated ownership handoff.
        """
        mode = group.previous
        if group.error:
            kind = "unknown"
        elif mode == "rt" and group.active and group.task and not group.task.done():
            kind = "realtime"
        elif mode == "movie" and group.native_effect and not group.active:
            kind = "movie"
        elif mode == "off" and not group.active and not group.native_effect:
            kind = "off"
        else:
            kind = "unknown"
        return {"kind": kind, "mode": mode, "scene": cls._draft(group),
                "movie": group.native_effect, "brightness": group.native_brightness}

    @staticmethod
    def _draft(group):
        return {
            "state": group.state.copy(), "effects": group.effects.copy(),
            "pane_states": group.pane_states.copy(), "pane_effects": group.pane_effects.copy(),
            "pane_overrides": group.pane_overrides.copy(),
            "combined_selected": group.combined_selected.copy(),
            "chase_started": group.chase_started,
        }

    @staticmethod
    def _check_cue(cue, targets, duration):
        if not isinstance(cue.get("targets"), list) or not cue["targets"] or any(not isinstance(target, str) or target not in targets for target in cue["targets"]):
            raise HomeAssistantError("Every show cue must use declared lighting targets")
        at = cue.get("at")
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not 0 <= at <= duration:
            raise HomeAssistantError("Show cue time must be within its section")
        brightness = cue.get("brightness", 255)
        if isinstance(brightness, bool) or not isinstance(brightness, (int, float)) or not 0 <= brightness <= 255:
            raise HomeAssistantError("Show brightness must be between 0 and 255")
        for key in ("rgb", "fallback_rgb"):
            color = cue.get(key)
            if key in cue and (not isinstance(color, (list, tuple)) or len(color) != 3 or any(type(value) is not int or not 0 <= value <= 255 for value in color)):
                raise HomeAssistantError("Show RGB colours must contain three integers between 0 and 255")
        for key in ("effect", "fallback_effect"):
            if key in cue and (not isinstance(cue[key], str) or not cue[key]):
                raise HomeAssistantError("Show effects must have a nonempty name")
        if "movie_index" in cue and (type(cue["movie_index"]) is not int or cue["movie_index"] < 0):
            raise HomeAssistantError("Stored movie indices must be nonnegative integers")
        if any(key in cue and type(cue[key]) is not bool for key in ("off", "stored_movie")):
            raise HomeAssistantError("Show off and stored_movie fields must be booleans")

    def _validate_scenes(self, plan):
        """Dry-run the complete programme without changing any live state."""
        shadow = {group: self._draft(group) for group in self.groups}
        for group, draft in shadow.items():
            draft["state"] = {key: (False, value[1], value[2]) for key, value in draft["state"].items()}
            draft["pane_states"].clear()
            draft["pane_overrides"].clear()
            draft["combined_selected"].clear()
        for target in plan["targets"]:
            for group, members, index, _ in self._bindings(self.entities[target]):
                if index is not None:
                    member = members[0]
                    panes = group.pane_maps.get(member["mac"], [])
                    if (not panes or any(not pane for pane in panes)
                            or any(type(pixel) is not int for pane in panes for pixel in pane)
                            or sorted(pixel for pane in panes for pixel in pane) != list(range(member["led_count"]))):
                        raise HomeAssistantError("Show pane maps must cover each controller exactly once: " + target)
        scenes, offset = {}, 0.0
        for section in plan["sections"]:
            for cue in section["cues"]:
                scenes.setdefault(round(offset + cue["at"], 6), []).append(cue)
            offset += section["duration"]
        native = set()
        for at in sorted(scenes):
            drafts, movies = self._compile_scene(scenes[at], 100, shadow)
            if native.intersection(set(drafts) - set(movies)):
                raise HomeAssistantError("Stored movies must finish the show; real-time scenes cannot follow them")
            shadow.update(drafts)
            native.update(movies)

    @staticmethod
    def _stage(group, draft, members, index, combined, on, data, now):
        if index is not None:
            mac = members[0]["mac"]
            panes = group.pane_maps.get(mac, [])
            if not 0 <= index < len(panes) or not panes[index]:
                raise HomeAssistantError("Capture a valid pane map before starting the show")
            if mac not in draft["pane_overrides"]:
                for pane in range(len(panes)):
                    key = (mac, pane)
                    draft["pane_states"][key] = draft["state"][mac]
                    inherited = draft["effects"][mac]
                    draft["pane_effects"][key] = inherited if inherited in group.pane_patterns.get(key, {}) else "Solid"
            draft["pane_overrides"].add(mac)
            key = (mac, index)
            old = draft["pane_states"][key]
            effect = data.get("effect", "Solid" if "rgb_color" in data else draft["pane_effects"].get(key, "Solid"))
            if effect not in ("Solid", *group.pane_patterns.get(key, {})):
                raise HomeAssistantError("Show effect requires a captured pane map")
            color = tuple(data.get("rgb_color", old[2]))
            if len(color) == 3:
                color += (0,)
            draft["pane_states"][key] = (on, data.get("brightness", old[1]), color)
            draft["pane_effects"][key] = effect
            return
        for member in members:
            key = member["mac"]
            old = draft["state"][key]
            effect = data.get("effect", "Solid" if "rgb_color" in data else draft["effects"][key])
            if effect in _CHASES:
                zones = (getattr(group, "slide_zones", []) if effect == "Bush and Window Chase V2" else
                         group.house_zones if effect == "House and Garden Chase" else group.chase_zones)
                if not zones or len(members) != len(group.members):
                    if "effect" in data:
                        raise HomeAssistantError("Show chase requires the complete mapped Front group")
                    effect = "Solid"
            if effect not in ("Solid", *group.patterns[key], *_CHASES):
                raise HomeAssistantError("Show effect requires a captured controller map")
            if on and effect in _CHASES and draft["effects"][key] != effect:
                draft["chase_started"] = now
            color = tuple(data.get("rgb_color", old[2]))
            if len(color) == 3:
                color += (0,)
            draft["state"][key] = (on, data.get("brightness", old[1]), color)
            draft["effects"][key] = effect
            draft["pane_overrides"].discard(key)
            if combined and key in group.combined_geometry:
                draft["combined_selected"].add(key)
            else:
                draft["combined_selected"].discard(key)

    def _compile_scene(self, cues, brightness_pct, previous=None):
        """Resolve and stage one scene; shared by preflight and playback."""
        drafts, movies, lit_groups = {}, {}, set()
        now = time.monotonic()
        for cue in cues:
            on = not cue.get("off") and brightness_pct > 0
            brightness = max(1, min(255, round(cue.get("brightness", 255) * brightness_pct / 100)))
            for target in cue["targets"]:
                entity = self.entities[target]
                bindings = self._bindings(entity)
                effect = cue.get("effect")
                if on and cue.get("stored_movie"):
                    group = bindings[0][0]
                    available = sorted(self._movies.get(group, {}))
                    effect = available[int(cue.get("movie_index", 0)) % len(available)] if available else None
                available_effects = entity.effect_list or []
                if on and isinstance(effect, str) and effect.startswith("Movie: "):
                    group = bindings[0][0]
                    resolver = getattr(group, "resolve_movie", lambda label, movies: label if label in movies else None)
                    effect = resolver(effect, self._movies.get(group, {})) or effect
                if on and effect is not None and effect not in available_effects:
                    effect = cue.get("fallback_effect") if cue.get("fallback_effect") in available_effects else None
                data = {"brightness": brightness} if on else {}
                if on and effect is None and (cue.get("stored_movie") or "effect" in cue):
                    if "fallback_rgb" not in cue:
                        raise HomeAssistantError("Show effect is unavailable: " + target + ": " + str(cue.get("effect", "stored movie")))
                    effect = "Solid"
                    data["rgb_color"] = cue["fallback_rgb"]
                elif "rgb" in cue and on:
                    data["rgb_color"] = cue["rgb"]
                if effect is not None and on:
                    data["effect"] = effect
                if on and effect and effect.startswith("Movie: "):
                    group = bindings[0][0]
                    if effect not in self._movies.get(group, {}):
                        raise HomeAssistantError("Stored movie was not prepared before the soundtrack")
                    selection = (effect, brightness)
                    if group in movies and movies[group] != selection:
                        raise HomeAssistantError("A show scene cannot request two different movies on the same group")
                    movies[group] = selection
                    continue
                for group, members, index, combined in bindings:
                    if on:
                        lit_groups.add(group)
                    if group not in drafts:
                        if previous is not None and group in previous:
                            drafts[group] = {key: value.copy() if isinstance(value, (dict, set)) else value for key, value in previous[group].items()}
                        else:
                            drafts[group] = self._draft(group)
                    self._stage(group, drafts[group], members, index, combined, on, data, now)
        if lit_groups.intersection(movies):
            raise HomeAssistantError("A show scene cannot mix real-time lights and a stored movie on the same group")
        return drafts, movies

    async def apply(self, cues, brightness_pct):
        if not self._prepared:
            raise HomeAssistantError("Show lights have not been prepared")
        async with self._locked():
            try:
                drafts, movies = self._compile_scene(cues, brightness_pct)
                if any(not self.owns(group) for group in set(drafts) | set(movies)):
                    raise HomeAssistantError("Show no longer owns its lighting group")
                for group, draft in drafts.items():
                    if group in movies:
                        continue
                    if not group.active or group.native_effect:
                        raise HomeAssistantError("Show stream stopped unexpectedly; restart the show to resynchronise")
                    for key, value in draft.items():
                        setattr(group, key, value)
                # Every same-time off/on and pane operation is now committed.
                # A group sends one complete frame, never intermediate scenes.
                await _complete([group.send() for group in drafts if group not in movies])
                # Native movie transitions are best effort during the finale.
                # Do not shut down the entire show on a transient wire failure.
                # The next scheduled movie is a fresh selection, not a replay
                # of an uncertain write. Keep ownership for final cleanup.
                results = await asyncio.gather(
                    *(self._play_movie(group, *selection) for group, selection in movies.items()),
                    return_exceptions=True)
                for group, result in zip(movies, results):
                    if isinstance(result, BaseException):
                        if not isinstance(result, HomeAssistantError) or not communication_error(result):
                            raise result
                        group.native_effect = None
                        group.error = True
                        _LOGGER.warning("Finale movie communication failed; continuing soundtrack: %s", result)
                for group in set(drafts) | set(movies):
                    group.notify()
            except BaseException:
                await self._stop_locked()
                raise

    async def _play_movie(self, group, effect, brightness):
        if group.native_effect == effect:
            # With only one shared movie, the second finale slot continues it.
            if group.native_brightness != brightness:
                await group.native_level(round(brightness * 100 / 255))
                group.native_brightness = brightness
            return
        was_active = group.active
        already_movie = bool(group.native_effect) and not group.error and not was_active
        self._detach(group)
        self._black(group)
        group.hold_idle = False
        if was_active:
            # One immediate black frame, without the ordinary 1-second idle
            # drain: the prepared native mode immediately takes ownership next.
            await group.send()
        selection = self._movies[group][effect]
        # Do not issue brightness and selection commands simultaneously to one device.
        if group.native_brightness != brightness:
            await group.native_level(round(brightness * 100 / 255))
            group.native_brightness = brightness
        await group.select_movie(self._paths[group], selection)
        if not already_movie:
            await group.mode("movie")
        group.native_effect = effect
        group.native_brightness = brightness
        group.error = False

    async def _stop_group(self, group):
        if self._generations.get(group) != group.control_generation():
            # Another local command has taken ownership. Do not even mutate
            # its state, stop its worker or close its sockets.
            return False
        reason = group.stream_release_reason()
        if reason:
            # Recovery already relinquished ownership. Do not switch off
            # externally controlled or changed hardware during old cleanup.
            group.detach_stream()
            group.clear_stream_state()
            group.close_udp()
            group.cancel_flourish_recovery()
            group.flourish_render = None
            group.notify()
            _LOGGER.warning("Released show group without physical off confirmation: %s", reason)
            return False
        await group.finish_idle()
        return True

    async def _stop_locked(self, raise_errors=False):
        groups = list(self._owned)
        self._retained.clear()
        self._display_snapshot.clear()
        self._prepared = False
        results = await asyncio.gather(*(self._stop_group(group) for group in groups), return_exceptions=True)
        errors = []
        for group, result in zip(groups, results):
            if isinstance(result, BaseException):
                _LOGGER.error("Could not switch off a Christmas show group: %s", result)
                errors.append(result)
            else:
                self._forget(group)
        if errors and raise_errors:
            raise errors[0]

    async def finish(self, keep_movie=True):
        async with self._locked():
            keep = {group for group in self._owned if self.owns(group)
                    and keep_movie and group.native_effect and not group.active}
            stopping = list(self._owned - keep)
            self._prepared = False
            results = await asyncio.gather(*(self._stop_group(group) for group in stopping),
                                           return_exceptions=True)
            for group,result in zip(stopping,results):
                if not isinstance(result,BaseException):
                    self._forget(group)
            self._retained = {group: group.native_effect for group in keep}
            for group in keep:
                group.hold_idle = False
            for result in results:
                if isinstance(result,BaseException):
                    raise result

    async def stop(self):
        async with self._locked():
            # A later manual lighting choice releases a completed finale. Do
            # not turn that replacement scene off when stopping the old show.
            for group, effect in tuple(self._retained.items()):
                if not self.owns(group) or group.active or group.native_effect != effect:
                    self._forget(group)
            await self._stop_locked(raise_errors=True)
