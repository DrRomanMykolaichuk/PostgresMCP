"""Named PostgreSQL connection settings. Never persist authentication secrets."""

import ipaddress
import json
import re
import secrets
from dataclasses import asdict, dataclass

from pgmcp.config import HOME, private


@dataclass(frozen=True)
class Profile:
    name: str
    mode: str
    host: str
    port: int
    user: str
    maintenance: str
    sslmode: str

    @classmethod
    def parse(cls, raw):
        if not isinstance(raw, dict):
            raise ValueError("Missing connection settings.")

        def field(key, limit=63):
            value = raw.get(key)
            if (
                not isinstance(value, str)
                or not value.strip()
                or not value.isprintable()
                or len(value.strip().encode()) > limit
            ):
                raise ValueError(f"Check {key}.")
            return value.strip()

        name = field("name", 100)
        mode = field("mode")
        host = field("host", 253)
        port = raw.get("port")
        ssl = field("sslmode")
        if mode not in ("local", "remote") or name.casefold() == "workshop":
            raise ValueError("Choose a profile name and server type.")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Port must be between 1 and 65535.")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if not all(
                re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", part)
                for part in host.split(".")
            ):
                raise ValueError("Enter one hostname or IP address.")
        if mode == "local" and host not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Choose Remote for a non-loopback host.")
        if ssl not in ("prefer", "disable", "require", "verify-full") or (
            mode == "remote" and ssl != "verify-full"
        ):
            raise ValueError("Remote connections require verify-full TLS.")
        return cls(name, mode, host, port, field("user"), field("maintenance"), ssl)


def profiles():
    path = HOME / "profiles.json"
    if not path.exists():
        return []
    try:
        return [asdict(Profile.parse(p)) for p in json.loads(path.read_text(encoding="utf8"))]
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid profiles.json. Check the saved settings.") from exc


def store_profile(profile, remove=False):
    records = [p for p in profiles() if p["name"] != profile.name]
    if not remove:
        records.append(asdict(profile))
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = HOME / ("profiles-" + secrets.token_hex(12) + ".tmp")
    private(temp, json.dumps(records, ensure_ascii=False, indent=2))
    temp.replace(HOME / "profiles.json")
    return records
