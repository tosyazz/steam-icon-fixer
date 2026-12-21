"""Identify blocked Steam icon endpoints independently of proxy software or comments."""

from __future__ import annotations

import ctypes
import errno
import re
import socket
import sys
from dataclasses import dataclass
from pathlib import Path

from .safe_files import install_file, read_regular
from .winhttp_client import OFFICIAL_ICON_HOSTS


@dataclass(frozen=True)
class HostsPlan:
    original: bytes
    updated: bytes
    domains: tuple[str, ...]
    restoring: bool = False


_DISABLED = b"# SteamIconFixer disabled: "
_BOM = b"\xef\xbb\xbf"


def _mapping(line: bytes) -> tuple[str, str] | None:
    match = re.fullmatch(
        rb"[ \t]*(127\.0\.0\.1|::1|0\.0\.0\.0|::)[ \t]+([a-z0-9.-]+?)\.?[ \t]*(?:#.*)?",
        line.rstrip(b"\r\n"), re.I,
    )
    if match:
        address, domain = (value.decode("ascii").lower() for value in match.groups())
        if domain in OFFICIAL_ICON_HOSTS:
            return address, domain
    return None


def system_hosts() -> Path:
    if sys.platform != "win32":
        raise OSError("Windows only")
    buf = ctypes.create_unicode_buffer(32768)
    if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf)) < len(buf):
        raise ctypes.WinError()
    return Path(buf.value) / "drivers" / "etc" / "hosts"


def _refused(address: str) -> bool:
    # A timeout, TLS failure or unknown error does not prove the proxy is down.
    family = socket.AF_INET6 if address == "::1" else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.settimeout(4)
            return sock.connect_ex((address, 443)) in (errno.ECONNREFUSED, 10061)
    except OSError:
        return False


def inspect_hosts() -> HostsPlan:
    data = read_regular(system_hosts())
    if data is None or b"\0" in data:
        raise OSError("Missing or unsupported hosts file")
    lines = data.removeprefix(_BOM).splitlines(keepends=True)
    domains = []
    # Unspecified addresses block resolution. Probe only explicit loopback proxies.
    refused = {"0.0.0.0": True, "::": True}
    for index, line in enumerate(lines):
        mapping = _mapping(line)
        if not mapping:
            continue
        address, domain = mapping
        if address not in refused:
            refused[address] = _refused(address)
        if refused[address]:
            domains.append(domain)
            lines[index] = _DISABLED + line
    updated = (_BOM if data.startswith(_BOM) else b"") + b"".join(lines)
    return HostsPlan(data, updated, tuple(dict.fromkeys(domains)))


def _restore_domains(current: bytes, prior: bytes) -> tuple[str, ...]:
    """Allow only removal of our own markers from whitelisted, otherwise identical lines."""
    if current.startswith(_BOM) != prior.startswith(_BOM) or b"\0" in prior:
        return ()
    before = prior.removeprefix(_BOM).splitlines(keepends=True)
    after = current.removeprefix(_BOM).splitlines(keepends=True)
    if len(before) != len(after):
        return ()
    domains = []
    for old, new in zip(before, after):
        if old == new:
            continue
        mapping = _mapping(old)
        if not mapping or new != _DISABLED + old:
            return ()
        domains.append(mapping[1])
    return tuple(dict.fromkeys(domains))


def inspect_hosts_restore() -> HostsPlan:
    """Find the closest matching backup, even after the program has been restarted."""
    path = system_hosts()
    current = read_regular(path)
    if current is None or b"\0" in current:
        raise OSError("Missing or unsupported hosts file")
    best = HostsPlan(current, current, (), restoring=True)
    if _DISABLED not in current:
        return best
    for candidate in path.parent.glob("hosts.SteamIconFixer-*.bak"):
        if not re.fullmatch(r"hosts\.SteamIconFixer-[0-9a-f]{32}\.bak", candidate.name):
            continue
        try:
            prior = read_regular(candidate)
        except OSError:
            continue
        if not prior or (best.domains and len(prior) <= len(best.updated)):
            continue
        domains = _restore_domains(current, prior)
        if domains:
            best = HostsPlan(current, prior, domains, restoring=True)
    return best


def apply_confirmed_hosts(plan: HostsPlan) -> Path:
    """Called after a GUI confirmation. Re-check the exact file and proxy status."""
    inspect = inspect_hosts_restore if plan.restoring else inspect_hosts
    if not plan.domains or inspect() != plan:
        raise FileExistsError("Hosts file or proxy status changed")
    path = system_hosts()
    backup = install_file(path, plan.original, plan.updated)
    if not backup or backup.read_bytes() != plan.original or path.read_bytes() != plan.updated:
        raise OSError(f"Could not verify hosts or its backup: {backup}")
    return backup
