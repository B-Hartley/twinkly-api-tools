"""Merge native inventory without dropping or renaming configured devices."""

import ipaddress
import json

_PRIVATE_LAN = tuple(
    ipaddress.ip_network(cidr)
    for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def _lan_address(address):
    return any(address in network for network in _PRIVATE_LAN)


def validate_devices(raw: str) -> list[dict[str, str]]:
    data = json.loads(raw)
    if not isinstance(data, list) or not data:
        raise ValueError("Expected a nonempty JSON list")
    names = set()
    ips = set()
    result = []
    for row in data:
        if not isinstance(row, dict):
            raise ValueError("Each controller must be an object")
        name, ip = row.get("name"), row.get("ip")
        if not isinstance(name, str) or not name.strip() or not isinstance(ip, str):
            raise ValueError("Each controller must have a name and IP")
        address = ipaddress.ip_address(ip)
        if not _lan_address(address):
            raise ValueError("Only private LAN IPv4 addresses are accepted")
        name = name.strip()
        if name.casefold() in names or str(address) in ips:
            raise ValueError("Names and IP addresses must be unique")
        names.add(name.casefold())
        ips.add(str(address))
        result.append({"name": name, "ip": str(address)})
    return result


def configured_twinkly_devices(entries):
    """Reuse HA's native Twinkly discovery/config entries; never scan LAN."""
    devices = []
    seen = set()
    names = set()
    for entry in entries:
        data = getattr(entry, "data", {}) or {}
        ip = data.get("host") or data.get("ip_address") or data.get("ip")
        if not isinstance(ip, str):
            continue
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if not _lan_address(address):
            continue
        ip = str(address)
        if ip in seen:
            continue
        name = str(getattr(entry, "title", "") or "").strip() or f"Twinkly {ip}"
        # Even titles that already contain an IP must remain unique.
        base = name
        suffix = 1
        while name.casefold() in names:
            name = f"{base} {ip}" if suffix == 1 else f"{base} {ip} ({suffix})"
            suffix += 1
        devices.append({"name": name, "ip": ip})
        names.add(name.casefold())
        seen.add(ip)
    return devices


def merge_controller_inventory(configured, native):
    result = [dict(d) for d in configured]
    ips = {d["ip"] for d in result}
    names = {d["name"].casefold() for d in result}
    for device in native:
        if device["ip"] in ips:
            continue
        d = dict(device)
        if d["name"].casefold() in names:
            # Ambiguous address change: never silently target a second device.
            continue
        result.append(d)
        ips.add(d["ip"])
        names.add(d["name"].casefold())
    return result


def effective_controller_inventory(configured, native, *, explicit=False):
    """Respect user selections; keep legacy native migration until explicitly saved."""
    if explicit is True:
        return [dict(device) for device in configured]
    return merge_controller_inventory(configured, native)


def removed_controller_ips(current, proposed):
    """An IP change is also a removal and must be explicitly confirmed."""
    return {device["ip"] for device in current} - {device["ip"] for device in proposed}
