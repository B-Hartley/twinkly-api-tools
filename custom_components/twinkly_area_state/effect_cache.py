"""Read generated effects only through Home Assistant's authenticated connection."""
import json
import logging
from pathlib import Path
import re

NAME = "twinkly-preview-cache"
FILE = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.json")
_LOGGER = logging.getLogger(__name__)


def read_asset(root: Path, filename: str):
    if filename != "index.json" and not FILE.fullmatch(filename):
        raise ValueError("Invalid effect name")
    path = root / filename
    if (root.is_symlink() or path.is_symlink() or not path.is_file()
            or path.stat().st_nlink != 1 or path.stat().st_size > 16 * 1024 * 1024):
        raise ValueError("Unsafe or missing effect")
    return json.loads(path.read_text(encoding="utf-8"))


def migrate(config: Path):
    """Move the complete generated library atomically. Never merge or overwrite."""
    source = config / "www" / NAME
    target = config / NAME
    if not source.exists():
        return
    try:
        if (source.parent.is_symlink() or target.exists() or target.is_symlink()
                or source.is_symlink() or not source.is_dir()):
            raise ValueError("Check source and destination directories")
        files = list(source.iterdir())
        if not files:
            return
        index = read_asset(source, "index.json")
        if index.get("version") != 1 or not isinstance(index.get("effects"), list):
            raise ValueError("Unknown index")
        expected = {"index.json"}
        for item in index["effects"]:
            name = item["file"]
            if not FILE.fullmatch(name) or name != item["id"] + ".json":
                raise ValueError("Unexpected entry")
            expected.add(name)
        if {p.name for p in files} != expected or any(
            p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1 for p in files
        ):
            raise ValueError("Library incomplete or contains other files")
        source.rename(target)
    except (AttributeError, KeyError, TypeError, OSError, ValueError) as err:
        _LOGGER.warning("Preview files remain public. Check www/%s: %s", NAME, err)


async def register(hass):
    import voluptuous as vol
    from homeassistant.components import websocket_api

    root = Path(hass.config.path(NAME))

    @websocket_api.websocket_command({
        vol.Required("type"): "twinkly_area_state/preview_asset",
        vol.Required("file"): str,
    })
    @websocket_api.async_response
    async def preview_asset(hass, connection, msg):
        try:
            data = await hass.async_add_executor_job(read_asset, root, msg["file"])
        except (ValueError, OSError):
            connection.send_error(msg["id"], "not_found", "Preview asset unavailable")
            return
        connection.send_result(msg["id"], data)

    await hass.async_add_executor_job(migrate, root.parent)
    websocket_api.async_register_command(hass, preview_asset)
