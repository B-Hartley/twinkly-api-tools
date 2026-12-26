"""Visitor settings and equaliser colours."""
import asyncio
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event
from .music_sync import AUTO, RAMPS, ZONES
from homeassistant.components.select import SelectEntity
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity
from .const import DOMAIN
from .visitor import DEFAULT_SPEAKER, SPEAKERS, DEFAULT_COOLDOWN, DEFAULT_START, DEFAULT_END, MASTER_WINDOWS


async def async_setup_entry(hass, entry, async_add_entities):
    ctx = entry.runtime_data
    visitor = ctx["visitor"]
    feed = ctx["music_sync"]
    colours = [EqualiserColour(entry.entry_id, feed, zone) for zone in ZONES]
    players = sorted(hass.states.async_entity_ids("media_player"))
    async_add_entities([*colours, TrackSource(entry.entry_id, feed, players, colours)])
    times = [f"{h:02d}:{m:02d}" for h in range(24) for m in range(0, 60, 15)]
    async_add_entities([VisitorSpeaker(entry.entry_id, visitor),
        VisitorSetting(entry.entry_id, visitor, "cooldown", "Visitor cooldown minutes",
                       [str(m) for m in range(61)], str(DEFAULT_COOLDOWN)),
        VisitorSetting(entry.entry_id, visitor, "start_time", "Visitor start time", times, DEFAULT_START),
        VisitorSetting(entry.entry_id, visitor, "end_time", "Visitor end time", times, DEFAULT_END),
        *[VisitorSetting(entry.entry_id, visitor, key, "Visitor " + key.replace("_", " "),
                         times, value) for key, value in MASTER_WINDOWS.items()]])


class VisitorSpeaker(SelectEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_name = "Visitor announcement speaker"
    _attr_icon = "mdi:speaker"
    _attr_options = list(SPEAKERS)

    def __init__(self, entry_id, visitor):
        self.visitor = visitor
        self._attr_unique_id = entry_id + "_visitor_announcement_speaker"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)}, name="Twinkly Area Manager")

    @property
    def current_option(self):
        return self.visitor.speaker

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        self.visitor.speaker = (
            previous.state if previous and previous.state in SPEAKERS
            else DEFAULT_SPEAKER)

    async def async_select_option(self, option):
        if option not in SPEAKERS:
            raise ValueError("Unknown visitor announcement speaker")
        self.visitor.speaker = option
        self.async_write_ha_state()


class VisitorSetting(SelectEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:clock-outline"

    def __init__(self, entry_id, visitor, key, name, options, default):
        self.visitor, self.key, self.default = visitor, key, default
        self._attr_name = name
        self._attr_options = options
        self._attr_unique_id = entry_id + "_visitor_" + key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)}, name="Twinkly Area Manager")

    @property
    def current_option(self):
        return str(getattr(self.visitor, self.key))

    def _set(self, option):
        setattr(self.visitor, self.key, int(option) if self.key == "cooldown" else option)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        self._set(previous.state if previous and previous.state in self.options else self.default)

    async def async_select_option(self, option):
        if option not in self.options:
            raise ValueError("Invalid visitor setting")
        self._set(option)
        self.async_write_ha_state()


class EqualiserColour(SelectEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:palette"
    _attr_options = [AUTO, "Classic", *RAMPS]

    def __init__(self, entry_id, feed, zone):
        self.feed, self.zone = feed, zone
        self._attr_name = f"{zone.capitalize()} equaliser colours"
        self._attr_unique_id = entry_id + "_colours_" + zone.replace(" ", "_")
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})

    @property
    def current_option(self):
        return self.feed.options[self.zone]

    @property
    def extra_state_attributes(self):
        return {"active_palette": self.feed.palette if self.current_option == AUTO
                else self.current_option}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        if previous and previous.state in self.options:
            self.feed.options[self.zone] = previous.state

    async def async_select_option(self, option):
        if option not in self.options:
            raise ValueError("Unknown equaliser palette")
        self.feed.options[self.zone] = option
        self.async_write_ha_state()


class TrackSource(SelectEntity, RestoreEntity):
    """Use one player for metadata. Audio Sync packets contain no song titles."""
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_name = "Equaliser track source"
    _attr_icon = "mdi:music-note"
    _attr_current_option = "media_player.kitchen_sonos"

    def __init__(self, entry_id, feed, players, colours):
        self.feed, self.colours = feed, colours
        self._attr_unique_id = entry_id + "_equaliser_track_source"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})
        self._attr_options = sorted(set(players) | {self.current_option})
        self.unsubscribe = self.pending = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        if previous and previous.state.startswith("media_player."):
            if previous.state not in self.options:
                self._attr_options = sorted([*self.options, previous.state])
            self._attr_current_option = previous.state
        self.watch()

    def clear_watch(self):
        if self.unsubscribe:
            self.unsubscribe()
            self.unsubscribe = None
        if self.pending:
            self.pending.cancel()
            self.pending = None

    async def async_will_remove_from_hass(self):
        self.clear_watch()
        await super().async_will_remove_from_hass()

    async def async_select_option(self, option):
        if option not in self.options:
            raise ValueError("Unknown track source")
        self._attr_current_option = option
        self.watch()
        self.async_write_ha_state()

    def watch(self):
        self.clear_watch()
        self.unsubscribe = async_track_state_change_event(
            self.hass, [self.current_option], self.schedule_read)
        self.schedule_read()

    @callback
    def schedule_read(self, event=None):
        # Coalesce split title/artist updates without letting position ticks starve us.
        if self.pending is None:
            self.pending = asyncio.get_running_loop().call_later(1.2, self.read_track)

    def read_track(self):
        self.pending = None
        state = self.hass.states.get(self.current_option)
        if state and state.state == "playing" and self.feed.change_track(
                state.attributes.get("media_title"), state.attributes.get("media_artist")):
            for entity in self.colours:
                if entity.hass and entity.entity_id:
                    entity.async_write_ha_state()
