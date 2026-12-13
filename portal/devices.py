"""Prepare trusted ESPHome packages without accepting executable configuration from the browser."""

import asyncio
import base64
import hashlib
import json
import secrets
import sys
from typing import Literal

import aioesphomeapi as esp
import yaml
from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictInt
from serial.tools import list_ports

from portal import archive


class Module(BaseModel, extra="forbid"):
    type: str
    slot: StrictInt = Field(ge=1, le=32)
    pins: list[StrictInt] = Field(min_length=1, max_length=8)


class Board(BaseModel, extra="forbid"):
    board: Literal["esp32-c5"]
    number: StrictInt = Field(ge=1, le=9)
    modules: list[Module] = Field(max_length=16)

    @property
    def name(self):
        return f"envirolab-{self.number:02d}"

    @property
    def prefix(self):
        return f"managed-{self.number:02d}"


def catalog(root):
    items = [json.loads(p.read_text()) for p in sorted((root / "catalog").glob("*.json"))]
    return {item["id"]: item for item in items}


def usb_ports():
    return [
        dict(path=p.device, serial=p.serial_number)
        for p in list_ports.comports()
        if (p.vid, p.pid) == (0x303A, 0x1001)
        and p.serial_number
        and p.device.startswith("/dev/ttyACM")
    ]


def settings(root, board):
    definitions = catalog(root)
    base = definitions[board.board]
    host = "10.42.77.11" if board.number == 1 else base["hosts"][board.number - 2]
    pins = {}
    slots = set()
    outputs = []
    packages = ["  common: !include packages/common.yaml"]
    for m in board.modules:
        profile = definitions.get(m.type)
        if (
            not profile
            or "package" not in profile
            or m.pins not in profile["options"].values()
            or m.slot > profile["limit"]
            or len(m.pins) != len(profile["connections"])
        ):
            raise HTTPException(422, "Check module type, quantity and wiring")
        if (m.type, m.slot) in slots:
            raise HTTPException(422, "Each module needs its own slot")
        slots.add((m.type, m.slot))
        variables = {}
        for key, pin in zip(profile["connections"].values(), m.pins, strict=True):
            if pin not in profile["pins"] or pin not in base["pins"]:
                raise HTTPException(422, f"GPIO{pin} unavailable for {profile['name']}")
            if pin in pins:
                raise HTTPException(422, f"GPIO{pin} already assigned to {pins[pin]}")
            pins[pin] = profile["name"]
            variables[key] = f"GPIO{pin}"
            if m.type == "gesture":
                variables[key + "_num"] = str(pin)
        alias = f"{m.type}_{m.slot}"
        if m.type == "relay":
            variables.update(relay_id=alias, relay_name=f"Relay {m.slot}", active_low="false")
            outputs.append(alias)
        packages.extend(
            [f"  {alias}: !include", f"    file: packages/{profile['package']}", "    vars:"]
        )
        packages.extend(f"      {key}: {json.dumps(value)}" for key, value in variables.items())
    return dict(
        name=board.name, label=f"Envirolab {board.number:02d}", host=host, bench_outputs=outputs
    ), packages


def version(board):
    return hashlib.sha256(board.model_dump_json().encode()).hexdigest()[:16]


def render(root, board):
    cfg, packages = settings(root, board)
    key = "!secret node_01_api_key" if board.number == 1 else f"!include {board.prefix}.key"
    base = catalog(root)[board.board]
    return f"""substitutions:
  node_name: {board.name}
  friendly_name: {cfg["label"]}
  node_ip: {cfg["host"]}
esphome:
  project:
    name: envirolab.bench
    version: "{version(board)}"
esp32:
  variant: {base["variant"]}
  framework:
    type: esp-idf
packages:
{chr(10).join(packages)}
api:
  encryption:
    key: {key}
ota:
  - platform: esphome
    encryption: {{}}
"""


def configs(root):
    result = {}
    for file in [root / "envirolab-01.json", *sorted(root.glob("managed-??.json"))]:
        if file.exists():
            board = Board.model_validate_json(file.read_bytes())
            cfg, _ = settings(root, board)
            result[board.number] = dict(
                **board.model_dump(),
                host=cfg["host"],
                name=board.name,
                revision=version(board),
                prepared=file.stem == board.prefix,
            )
    return list(result.values())


def connection(root, board):
    cfg, _ = settings(root, board)
    key = (
        yaml.safe_load((root / "secrets.yaml").read_text())["node_01_api_key"]
        if board.number == 1
        else json.loads((root / f"{board.prefix}.key").read_text())
    )
    cfg["revision"] = version(board)
    return cfg, key


def check_addresses(root, board):
    cfg, _ = settings(root, board)
    for item in json.loads((root.parent / "portal/nodes.json").read_text()):
        if board.number == 1 and item["name"] == board.name and item["host"] == cfg["host"]:
            continue
        if item["name"] == board.name or item["host"] == cfg["host"]:
            raise HTTPException(409, "This name or address is in use in nodes.json")


async def prepare(root, board):
    check_addresses(root, board)
    text = render(root, board)
    key = root / f"{board.prefix}.key"
    if board.number != 1 and not key.exists() and (root / f"{board.prefix}.json").exists():
        raise HTTPException(409, "Restore the original controller key from backup before editing")
    if board.number != 1 and not key.exists():
        archive.write_json(key, base64.b64encode(secrets.token_bytes(32)).decode())
    candidate = root / f"{board.prefix}-check.yaml"
    try:
        with archive.atomic(candidate) as stream:
            stream.write(text)
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "esphome",
            "config",
            str(candidate),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            if await asyncio.wait_for(proc.wait(), 30):
                raise HTTPException(
                    422,
                    "ESPHome rejected the configuration. Check module settings and local secrets.",
                )
        except TimeoutError:
            raise HTTPException(504, "ESPHome validation timed out. No settings were saved.")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        candidate.replace(root / f"{board.prefix}.yaml")
        archive.write_json(root / f"{board.prefix}.json", board.model_dump())
    finally:
        candidate.unlink(missing_ok=True)
    return {"revision": version(board)}


async def verify(root, number, revision):
    if number not in range(1, 10):
        raise HTTPException(404, "Unknown board")
    path = root / f"managed-{number:02d}.json"
    if not path.exists():
        raise HTTPException(404, "Save this configuration first")
    board = Board.model_validate_json(path.read_bytes())
    if board.number != number or version(board) != revision:
        raise HTTPException(409, "Settings changed. Reload the saved board.")
    check_addresses(root, board)
    cfg, key = connection(root, board)
    client = esp.APIClient(cfg["host"], 6053, None, noise_psk=key, expected_name=cfg["name"])
    try:
        async with asyncio.timeout(12):
            await client.connect(login=True)
            info = await client.device_info()
            if info.project_name != "envirolab.bench" or info.project_version != revision:
                raise HTTPException(
                    409,
                    "The connected board is running different firmware. Install the saved version first.",
                )
            entities, _ = await client.list_entities_services()
            found = {e.object_id for e in entities if isinstance(e, esp.SwitchInfo)}
            if found != set(cfg["bench_outputs"]):
                raise HTTPException(409, "Reported relays differ from the saved settings")
    except (esp.APIConnectionError, TimeoutError, OSError):
        raise HTTPException(
            409, "Board unavailable. Check power, hotspot, address and installation."
        )
    finally:
        await client.disconnect(force=True)
    return board, cfg, key


class DisplayNames(BaseModel, extra="forbid"):
    controller: str
    channels: dict[str, str]


def aliases(db, name):
    return dict(db.execute("SELECT uid,label FROM display_names WHERE node=?", (name,)))


def apply_names(db, name, item, known):
    # An empty uid refers to the controller. Blank labels restore firmware defaults.
    if item.channels.keys() != known[name][1].keys():
        raise HTTPException(409, "Channels changed. Reload Devices before naming them.")
    labels = {"": item.controller, **item.channels}
    labels = {uid: value.strip() for uid, value in labels.items()}
    if any(len(value) > 60 or not value.isprintable() for value in labels.values()):
        raise HTTPException(422, "Use up to 60 printable characters per name")
    controller = labels[""] or known[name][0]
    for other, (default, _) in known.items():
        if (
            other != name
            and controller.casefold() == aliases(db, other).get("", default).casefold()
        ):
            raise HTTPException(422, "Choose a distinct controller name")
    channels = [(labels[uid] or original).casefold() for uid, original in known[name][1].items()]
    if len(set(channels)) != len(channels):
        raise HTTPException(422, "Give each channel on this controller a distinct name")
    with db:
        for uid, label in labels.items():
            if label:
                db.execute(
                    "INSERT OR REPLACE INTO display_names VALUES (?,?,?,?)",
                    (name, uid, known[name][1].get(uid, ""), label),
                )
            else:
                db.execute("DELETE FROM display_names WHERE node=? AND uid=?", (name, uid))
