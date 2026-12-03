"""Validate the installed Symphony release without downloading or playing media."""
import hashlib
from pathlib import Path
from urllib.parse import unquote, urlsplit

FILENAME = "christmas_symphony.mp3"
SHA256 = "2387295d0610ce82c64a70bdb3d6a60a4062e239cbf26ee75ac019b03189e6ca"
BYTES = 5761310


def verify_installed_audio(www, url):
    parsed = urlsplit(url)
    path = unquote(parsed.path)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or not path.startswith("/local/") or not path.endswith("/" + FILENAME)):
        raise ValueError("Use the Home Assistant HTTP(S) /local/ soundtrack URL")
    relative = path[len("/local/"):]
    if any(part in ("", ".", "..") for part in relative.split("/")) or "\\" in relative:
        raise ValueError("Invalid soundtrack path")
    root = Path(www).resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Soundtrack must be installed under Home Assistant www")
    if not target.is_file():
        raise ValueError("Install the released christmas_symphony.mp3 in the matching www folder")
    if target.stat().st_size != BYTES:
        raise ValueError("Installed soundtrack size differs from the release")
    with target.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
            raise ValueError("Installed soundtrack checksum differs from the release")
    return True
