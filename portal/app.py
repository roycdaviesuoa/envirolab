import asyncio
import csv
import io
import json
import logging
import math
import re
import sqlite3
import tempfile
import time
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import aioesphomeapi as esp
import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from portal import archive, devices
from portal import workspaces as work
from portal.sampling import Windows
from portal.tracks import display_names, history

HERE = Path(__file__).resolve().parent
PORT = 8765
MAX_SECONDS = 24 * 60 * 60
STALE_SECONDS = 3
DB = HERE / "history.sqlite3"
log = logging.getLogger("uvicorn.error")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def database(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    # Keep the original on-disk table names so existing sequence IDs and run links survive.
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS display_names(
            node TEXT, uid TEXT, original TEXT, label TEXT, PRIMARY KEY(node,uid));
        CREATE TABLE IF NOT EXISTS experiments(id INTEGER PRIMARY KEY, plan TEXT);
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, time TEXT, node TEXT, kind TEXT,
            channel TEXT, value TEXT, unit TEXT, run INTEGER);
        CREATE INDEX IF NOT EXISTS names_by_run ON events(run) WHERE kind='Display name';
        CREATE INDEX IF NOT EXISTS by_gesture ON events(id) WHERE kind='Gesture';
        CREATE INDEX IF NOT EXISTS by_time ON events(time);
        CREATE INDEX IF NOT EXISTS by_run ON events(run,id);
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY, name TEXT, start TEXT, end TEXT);
    """)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='run_experiments'").fetchone():
        with db:
            db.execute("""CREATE TABLE run_experiments(
                run INTEGER PRIMARY KEY REFERENCES runs(id),
                experiment INTEGER NOT NULL REFERENCES experiments(id))""")
            db.execute("""INSERT OR IGNORE INTO run_experiments
                SELECT run, CAST(substr(value,9) AS INTEGER) FROM events
                WHERE kind='Experiment' AND run IS NOT NULL AND value LIKE 'Version %'""")
    existing = {r[1] for r in db.execute("PRAGMA table_info(events)")}
    for column, kind in [("samples", "INTEGER"), ("window_s", "REAL"), ("quality", "TEXT")]:
        if column not in existing:
            db.execute(f"ALTER TABLE events ADD COLUMN {column} {kind}")
    work.setup(db)
    return db


windows = None


def save_mean(key, value, n, duration, quality):
    node, uid, name, unit = key
    record(node, "Sensor", name, value, unit, n, duration, quality)


def record(node, kind, channel, value, unit="", samples=None, window=None, quality=None):
    with db:
        db.execute(
            """INSERT INTO events(time,node,kind,channel,value,unit,run,samples,window_s,quality)
            VALUES (?,?,?,?,?,?,(SELECT id FROM runs WHERE end IS NULL),?,?,?)""",
            (now(), node, kind, channel, value, unit, samples, window, quality),
        )


TYPES = {
    esp.SwitchInfo: ("Relay", esp.SwitchState),
    esp.SensorInfo: ("Sensor", esp.SensorState),
    esp.BinarySensorInfo: ("Input", esp.BinarySensorState),
}


# Only consume validated frames emitted by packages/gesture.yaml.
GESTURES = {
    1: "Right",
    2: "Left",
    3: "Back",
    4: "Forward",
    5: "Pull up",
    6: "Pull down",
    7: "Hand removed",
    **{0x20 + i: f"Touch {i}" for i in range(1, 6)},
}
GESTURE_LOG = re.compile(rb"\[gesture:\d+\]: GPIO(9|10) event 0x([0-9a-fA-F]{2})\b")


class Node:
    def __init__(self, cfg, secret):
        self.cfg = cfg
        self.secret = secret
        self.serial = None
        self.indicator = None
        self.name = cfg["name"]
        self.client = None
        self.channels = {}
        self.gesture_source = None
        self.gesture_index = 0
        self.gesture_order = {}
        self.pending = {}
        self.last_sample = {}
        self.stale = set()
        self.offline_since = None

    def offline(self):
        self.client = None
        self.last_sample.clear()
        self.stale.clear()
        for ch in self.channels.values():
            ch.update(value=None, time=None)
        if not self.offline_since:
            self.offline_since = now()
            record(self.name, "Gap", "Device", "Offline · reports unavailable")

    def check_samples(self):
        clock = asyncio.get_running_loop().time()
        for uid, seen in self.last_sample.items():
            if uid not in self.stale and clock - seen > STALE_SECONDS:
                self.stale.add(uid)
                ch = self.channels[uid]
                ch["value"] = None
                record(self.name, "Gap", ch["name"], "No sensor report for 3 seconds")

    def gesture_log(self, message):
        match = GESTURE_LOG.search(message.message)
        if match and (label := GESTURES.get(int(match[2], 16))):
            record(self.name, "Gesture", "GPIO" + match[1].decode(), label)

    def snapshot(self):
        labels = devices.aliases(db, self.name)
        return dict(
            name=self.name,
            label=labels.get("", self.cfg["label"]),
            host=self.cfg["host"],
            online=self.client is not None,
            offline_since=self.offline_since,
            channels=[
                dict(ch, label=labels.get(uid, ch["name"])) for uid, ch in self.channels.items()
            ],
        )

    @property
    def has_gestures(self):
        return any(c["name"] == "Received gesture and touch events" for c in self.channels.values())

    def discover(self, entities):
        self.channels.clear()
        self.gesture_source = next(
            (e for e in entities if isinstance(e, esp.EventInfo) and e.name == "Gesture event"),
            None,
        )
        self.gesture_order.clear()
        for info in entities:
            if type(info) not in TYPES:
                continue
            kind, _ = TYPES[type(info)]
            uid = f"{info.device_id}-{kind}-{info.key}"
            self.channels[uid] = dict(
                uid=uid,
                name=info.name or info.object_id,
                kind=kind,
                unit=getattr(info, "unit_of_measurement", ""),
                writable=kind == "Relay" and info.object_id in self.cfg["bench_outputs"],
                value=None,
                time=None,
                key=info.key,
                device=info.device_id,
            )

        if self.gesture_source:
            for ch in self.channels.values():
                if (
                    ch["device"] == self.gesture_source.device_id
                    and ch["kind"] == "Sensor"
                    and ch["name"] == "Received gesture and touch events"
                ):
                    ch["gestures"] = [
                        v for v in self.gesture_source.event_types if v in GESTURES.values()
                    ]

    def report(self, state):
        if isinstance(state, esp.Event):
            source = self.gesture_source
            if (
                source
                and state.device_id == source.device_id
                and state.key == source.key
                and state.event_type in source.event_types
                and state.event_type in GESTURES.values()
            ):
                self.gesture_index += 1
                self.gesture_order[state.event_type] = self.gesture_index
                record(self.name, "Gesture", source.name, state.event_type)
            return
        for kind, cls in TYPES.values():
            if isinstance(state, cls):
                break
        else:
            return
        uid = f"{state.device_id}-{kind}-{state.key}"
        channel = self.channels.get(uid)
        if not channel:
            return
        if getattr(state, "missing_state", False) or not math.isfinite(state.state):
            value = None
        elif kind == "Sensor":
            value = str(state.state)
        else:
            value = "ON" if state.state else "OFF"
        if kind == "Sensor":
            self.last_sample[uid] = asyncio.get_running_loop().time()
            if uid in self.stale:
                self.stale.remove(uid)
                record(self.name, "Resume", channel["name"], "Sensor reporting")
        channel.update(value=value, time=now())
        if kind == "Sensor" and progress:
            if windows:
                windows.add(
                    asyncio.get_running_loop().time(),
                    (self.name, uid, channel["name"], channel["unit"]),
                    value,
                )
            return
        record(self.name, kind, channel["name"], value or "Unknown", channel["unit"])
        if uid in self.pending and value == self.pending[uid][0]:
            self.pending[uid][1].set()

    async def command(self, uid, on, force=False):
        ch = self.channels.get(uid)
        if (
            not self.client
            or not ch
            or not ch["writable"]
            or ch["value"] is None
            or uid in self.pending
        ):
            raise HTTPException(409, "Relay unavailable or busy")
        target = "ON" if on else "OFF"
        if ch["value"] == target and not force:
            return
        event = asyncio.Event()
        self.pending[uid] = (target, event)
        try:
            record(self.name, "Request", ch["name"], target)
            self.client.switch_command(ch["key"], on, device_id=ch["device"])
            if force and ch["value"] == "OFF":
                # Allow a delayed ON report to arrive before accepting a duplicate OFF.
                await asyncio.sleep(0.35)
                if self.client and ch["value"] == "OFF":
                    return
            await asyncio.wait_for(event.wait(), 4)
        except (TimeoutError, esp.APIConnectionError):
            record(self.name, "Unconfirmed", ch["name"], target)
            raise HTTPException(504, "No confirmation. Check the device directly.")
        finally:
            self.pending.pop(uid, None)

    def indicator_mode(self):
        reports = [ch["value"] for ch in self.channels.values() if ch["kind"] == "Relay"]
        if not self.client or None in reports or len(reports) < len(self.cfg["bench_outputs"]):
            return 0
        if progress:
            return 2
        return 3 if "ON" in reports else 1

    async def watch(self):
        while True:
            client = esp.APIClient(
                self.cfg["host"],
                self.cfg.get("port", 6053),
                None,
                noise_psk=self.secret,
                expected_name=self.name,
            )
            lost = asyncio.Event()

            async def stopped(expected, event=lost):
                event.set()

            try:
                await client.connect(on_stop=stopped, login=True, log_errors=False)
                info = await client.device_info()
                self.serial = info.mac_address.upper()
                if (info.project_name == "envirolab.bench" or "revision" in self.cfg) and (
                    info.project_name != "envirolab.bench"
                    or info.project_version != self.cfg.get("revision")
                ):
                    raise ValueError("Installed settings changed. Verify the controller in Admin.")
                entities, services = await client.list_entities_services()
                indicator = next(
                    (
                        s
                        for s in services
                        if s.name == "envirolab_status"
                        and len(s.args) == 1
                        and s.args[0].name == "mode"
                        and s.args[0].type == esp.UserServiceArgType.INT
                    ),
                    None,
                )
                self.indicator = indicator
                self.discover(entities)
                self.client = client
                if self.offline_since:
                    record(self.name, "Resume", "Device", f"Gap since {self.offline_since}")
                    self.offline_since = None
                record(self.name, "Network", "Device", "Online")
                self.last_sample = {
                    uid: asyncio.get_running_loop().time()
                    for uid, ch in self.channels.items()
                    if ch["kind"] == "Sensor"
                }
                client.subscribe_states(self.report)
                if self.has_gestures and not self.gesture_source:
                    client.subscribe_logs(
                        self.gesture_log, log_level=esp.LogLevel.LOG_LEVEL_INFO, dump_config=False
                    )
                previous = None
                renew = 0
                while not lost.is_set():
                    if indicator:
                        mode = self.indicator_mode()
                        clock = asyncio.get_running_loop().time()
                        if mode != previous or clock >= renew:
                            try:
                                await client.execute_service(indicator, {"mode": mode})
                            except Exception:
                                log.warning("Indicator unavailable for %s", self.name)
                                indicator = None
                            previous = mode
                            renew = clock + 1
                    try:
                        await asyncio.wait_for(lost.wait(), 0.25 if indicator else 1)
                    except TimeoutError:
                        self.check_samples()
            except Exception as exc:
                log.warning("%s connection failed (%s)", self.name, type(exc).__name__)
            finally:
                if self.client or not self.offline_since:
                    self.offline()
                await client.disconnect(force=True)
            await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(app):
    global db, nodes, watchers
    secret_file = HERE.parent / "esphome/secrets.yaml"
    if not secret_file.exists():
        raise RuntimeError("Create esphome/secrets.yaml using the README setup instructions.")
    secrets = yaml.safe_load(secret_file.read_text())
    nodes = {
        c["name"]: Node(c, secrets[c["key"]]) for c in json.loads((HERE / "nodes.json").read_text())
    }
    for file in sorted(secret_file.parent.glob("managed-??.active.json")):
        board = devices.Board.model_validate_json(file.read_bytes())
        cfg, key = devices.connection(secret_file.parent, board)
        nodes[board.name] = Node(cfg, key)
    db = database(DB)
    previous = db.execute(
        "SELECT time FROM events WHERE run IS NULL OR run NOT IN (SELECT run FROM ownership WHERE imported=1) ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if previous:
        record("portal", "Gap", "Recorder", f"Restart · last event {previous['time']}")
    for r in db.execute("SELECT id FROM runs WHERE end IS NULL").fetchall():
        finish(r["id"], "Interrupted · verify outputs")
    await asyncio.to_thread(archive.sync, DB)
    record("portal", "System", "Recorder", "Started")
    watchers = {n.name: asyncio.create_task(n.watch()) for n in nodes.values()}
    try:
        yield
    finally:
        if progress:
            if progress["phase"] != "Stopping":
                sequence.cancel()
            await sequence
        for task in watchers.values():
            task.cancel()
        await asyncio.gather(*watchers.values(), return_exceptions=True)
        record("portal", "System", "Recorder", "Stopped")
        db.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method != "GET" and (
        request.headers.get("origin")
        not in {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
        or request.headers.get("x-envirolab") != "1"
    ):
        return JSONResponse({"detail": "Local dashboard only"}, 403)
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    return response


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/tracks")
def tracks(run: int | None = None):
    return history(DB, run, now(), STALE_SECONDS)


@app.get("/admin")
@app.get("/login")
async def people_page():
    return FileResponse(HERE / "people.html")


@app.get("/activity")
async def activity():
    return {"progress": live_progress()}


@app.get("/sequences")
@app.get("/experiments")
@app.get("/")
async def index():
    return FileResponse(HERE / "index.html")


def events(conn, run, before=None):
    params = []
    clauses = []
    if run is not None:
        clauses.append("run=?")
        params.append(run)
    else:
        clauses.append(
            "(run IS NULL OR run NOT IN (SELECT run FROM ownership WHERE imported=1 OR person!=0))"
        )
    if before is not None:
        clauses.append("id<?")
        params.append(before)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    return conn.execute("SELECT * FROM events" + where + " ORDER BY id DESC", params)


def endurance_status():
    report = max((HERE / "endurance").glob("*/status.json"), default=None)
    if not report:
        return None
    try:
        data = json.loads(report.read_text())
        age = datetime.now(timezone.utc) - datetime.fromisoformat(data["updated"])
        if data["state"] == "Running" and age.total_seconds() > 20:
            data["state"] = "No recent update"
        return data
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("Unable to load endurance report")
        return None


@app.get("/status")
async def status(run: int | None = None, before: int | None = None, person: int = 0):
    name = work.person(db, person)
    if (
        run is not None
        and not db.execute(
            "SELECT 1 FROM ownership WHERE run=? AND person=?", (run, person)
        ).fetchone()
    ):
        raise HTTPException(404, "Run outside this workspace")
    display = display_names(db, run)
    page = events(db, run, before).fetchmany(101) if run is not None or not person else []
    return dict(
        progress=live_progress(),
        person=name,
        gestures=[
            dict(row)
            for row in db.execute(
                """
            SELECT time,node,value FROM events WHERE kind='Gesture'
            AND (run IS NULL OR run IN (SELECT run FROM ownership WHERE person=? AND imported=0))
            ORDER BY id DESC LIMIT 6""",
                (person,),
            )
        ]
        if any(n.has_gestures for n in nodes.values())
        else None,
        studies=[
            dict(r)
            for r in db.execute("SELECT * FROM studies WHERE person=? ORDER BY id DESC", (person,))
        ],
        sensor_conditions=True,
        gesture_names=list(GESTURES.values()),
        endurance=endurance_status(),
        sequences=[
            dict(id=r["id"], **json.loads(r["plan"]))
            for r in db.execute(
                "SELECT * FROM experiments JOIN library ON sequence=id WHERE person=? ORDER BY id DESC",
                (person,),
            )
        ],
        nodes=[n.snapshot() for n in nodes.values()],
        runs=[
            dict(r)
            for r in db.execute(
                """SELECT runs.*, experiment AS sequence_id, study
                    FROM runs LEFT JOIN run_experiments ON runs.id=run_experiments.run
                    JOIN ownership o ON o.run=runs.id WHERE person=? ORDER BY runs.start DESC,runs.id DESC""",
                (person,),
            )
        ],
        older=len(page) > 100,
        events=[
            dict(
                r,
                node_label=display.get((r["node"], "")),
                channel_label=display.get((r["node"], r["channel"]))
                if r["channel"] and r["kind"] != "Display name"
                else None,
            )
            for r in page[:100]
        ],
    )


class Switch(BaseModel):
    on: StrictBool


@app.post("/relay/{name}/{uid}")
async def relay(name: str, uid: str, body: Switch):
    if progress or hardware_lock.locked() and body.on:
        raise HTTPException(409, "Finish the experiment or board setup before manual control")
    if name not in nodes:
        raise HTTPException(404, "Unknown node")
    await nodes[name].command(uid, body.on)
    return {"ok": True}


def begin_run(name, experiment, person=0, study=None):
    name = name.strip()
    if not 1 <= len(name) <= 80 or db.execute("SELECT id FROM runs WHERE end IS NULL").fetchone():
        raise HTTPException(409, "Enter a run name or finish the active run")
    with db:
        rid = db.execute("INSERT INTO runs(name,start) VALUES(?,?)", (name, now())).lastrowid
        db.execute("INSERT INTO run_experiments VALUES(?,?)", (rid, experiment))
        db.execute("INSERT INTO ownership(run,person,study) VALUES(?,?,?)", (rid, person, study))
    record("portal", "Run", name, "Started")
    for n in nodes.values():
        for uid, label in devices.aliases(db, n.name).items():
            if not uid or uid in n.channels:
                record(n.name, "Display name", n.channels[uid]["name"] if uid else "", label)
        if not n.client:
            record(n.name, "Gap", "Device", "Offline at start")
        for ch in n.channels.values():
            if ch["kind"] == "Sensor":
                continue
            record(n.name, "Initial", ch["name"], ch["value"] or "Unknown", ch["unit"])
    archive.sync(DB, run=rid)
    return rid


@app.post("/runs/{rid}/stop")
async def stop(rid: int):
    if progress and progress["id"] == rid:
        if progress["phase"] != "Stopping" and not sequence.cancelling():
            sequence.cancel()
        await asyncio.shield(sequence)
        return {"ok": True}
    raise HTTPException(409, "Run is not active")


class SensorRule(BaseModel, extra="forbid"):
    sensor: str = Field(min_length=1, max_length=200)
    unit: str

    def source(self):
        name, _, uid = self.sensor.partition("/")
        node = nodes.get(name)
        ch = node.channels.get(uid) if node and node.client else None
        if (
            not ch
            or ch["kind"] != "Sensor"
            or ch["unit"] != self.unit
            or ch["value"] is None
            or uid not in node.last_sample
            or asyncio.get_running_loop().time() - node.last_sample[uid] > STALE_SECONDS
        ):
            raise HTTPException(
                409, f"Fresh sensor reading required for {self.sensor} ({self.unit})"
            )
        return node, ch


class Condition(SensorRule):
    mode: Literal["while", "advance"]
    operator: Literal["above", "below"]
    limit: float = Field(strict=True, allow_inf_nan=False)

    def describe(self):
        return f"{self.sensor} {self.operator} {self.limit:g} {self.unit}"

    def evaluate(self, armed=None):
        _, ch = self.source()
        value = float(ch["value"])
        return value > self.limit if self.operator == "above" else value < self.limit


class GestureRule(SensorRule):
    mode: Literal["gesture"]
    activate: str
    deactivate: str

    def describe(self):
        return f"{self.sensor} ON {self.activate} · OFF {self.deactivate}"

    def evaluate(self, armed=None):
        node, ch = self.source()
        if not {self.activate, self.deactivate}.issubset(ch.get("gestures", [])):
            raise HTTPException(409, "Gesture events unavailable on this controller")
        if armed is None:
            return False
        client, baseline = armed
        if client is not node.client:
            raise HTTPException(409, "Gesture controller reconnected")
        # The most recent matching event wins. Ignore all events before this hold.
        return node.gesture_order.get(self.activate, 0) > max(
            baseline, node.gesture_order.get(self.deactivate, 0)
        )


class Step(BaseModel, extra="forbid"):
    interval: int | None = Field(default=None, strict=True, ge=1, le=86400)
    condition: Condition | GestureRule | None = None
    seconds: int = Field(strict=True, ge=1, le=MAX_SECONDS)
    on: list[str]


class SequencePlan(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=80)
    outputs: list[str] = Field(min_length=1, max_length=32)
    steps: list[Step] = Field(min_length=1, max_length=100)


class BenchConfirmation(BaseModel):
    name: str = Field(default="", max_length=80)
    unloaded: StrictBool
    person: int = 0
    study: int | None = None


sequence = None
progress = None
listeners = set()


def notify_clock():
    for listener in listeners:
        listener.set()


@app.get("/clock/{rid}")
async def run_clock(rid: int):
    """Push phase changes immediately. Heartbeats bound stale animation."""

    async def messages():
        changed = asyncio.Event()
        listeners.add(changed)
        try:
            while progress and progress["id"] == rid:
                changed.clear()
                yield f"data: {json.dumps(live_progress())}\n\n"
                try:
                    await asyncio.wait_for(changed.wait(), 1)
                except TimeoutError:
                    pass
            yield "data: null\n\n"
        finally:
            listeners.discard(changed)

    return StreamingResponse(messages(), media_type="text/event-stream")


def validate_plan(plan):
    for step in plan.steps:
        rule = step.condition
        if isinstance(rule, GestureRule) and (
            rule.activate == rule.deactivate
            or not {rule.activate, rule.deactivate}.issubset(GESTURES.values())
        ):
            raise HTTPException(422, "Choose different ON and OFF events")
    if (
        not plan.name.strip()
        or len(set(plan.outputs)) != len(plan.outputs)
        or any(
            s.condition and s.condition.mode in ("while", "gesture") and not s.on
            for s in plan.steps
        )
        or any(set(s.on) - set(plan.outputs) for s in plan.steps)
        or sum(s.seconds for s in plan.steps) > MAX_SECONDS
    ):
        raise HTTPException(422, "Check name, relay selection and 24-hour bench limit")


hardware_lock = asyncio.Lock()


def check_bench_idle():
    if progress or restoring or any(n.pending for n in nodes.values()):
        raise HTTPException(409, "Finish the current run or bench operation first")


def named_boards():
    known = {
        n.name: (n.cfg["label"], {uid: c["name"] for uid, c in n.channels.items()})
        for n in nodes.values()
    }
    for b in devices.configs(HERE.parent / "esphome"):
        known.setdefault(b["name"], (f"Envirolab {b['number']:02d}", {}))
    return known


@app.post("/devices/{name}/names")
async def rename_device(name: str, item: devices.DisplayNames):
    check_bench_idle()
    known = named_boards()
    if name not in known:
        raise HTTPException(404, "Save the board settings before naming it")
    devices.apply_names(db, name, item, known)
    return {"ok": True}


@app.get("/devices")
async def device_inventory():
    root = HERE.parent / "esphome"
    return dict(
        profiles=devices.catalog(root),
        names={
            name: dict(default=default, channels=channels, labels=devices.aliases(db, name))
            for name, (default, channels) in named_boards().items()
        },
        boards=devices.configs(root),
        ports=devices.usb_ports(),
        connected=[
            dict(
                name=n.name,
                online=bool(n.client),
                serial=n.serial,
                indicator=bool(n.client and n.indicator),
                revision=n.cfg.get("revision"),
            )
            for n in nodes.values()
        ],
    )


@app.post("/devices/{number}/refresh-led")
async def refresh_led(number: int):
    async with hardware_lock:
        check_bench_idle()
        node = nodes.get(f"envirolab-{number:02d}")
        if not node or not node.client or not node.indicator or node.indicator_mode() != 1:
            raise HTTPException(409, "Wait for an idle, online controller with all relays OFF")
        # Briefly request amber. The regular heartbeat restores the current colour.
        client = node.client
        try:
            for _ in range(5):
                await client.execute_service(node.indicator, {"mode": 0})
                await asyncio.sleep(0.125)
        except esp.APIConnectionError:
            raise HTTPException(409, "Controller disconnected")
        return {"ok": True}


@app.post("/devices")
async def prepare_device(board: devices.Board):
    async with hardware_lock:
        check_bench_idle()
        return await devices.prepare(HERE.parent / "esphome", board)


@app.post("/devices/{number}/verify")
async def register_device(number: int, revision: str):
    async with hardware_lock:
        check_bench_idle()
        root = HERE.parent / "esphome"
        board, cfg, key = await devices.verify(root, number, revision)
        check_bench_idle()
        archive.write_json(root / f"{board.prefix}.active.json", board.model_dump())
        old = watchers.pop(board.name, None)
        if old:
            old.cancel()
            await asyncio.gather(old, return_exceptions=True)
        node = Node(cfg, key)
        nodes[board.name] = node
        watchers[board.name] = asyncio.create_task(node.watch())
        return {"name": board.name}


@app.get("/people")
async def people():
    return work.people(db)


@app.post("/people")
async def edit_person(item: work.Person, key: int | None = None):
    if progress:
        raise HTTPException(409, "Wait for the current run to finish")
    return {"id": work.save_person(db, item.name, key)}


@app.post("/people/{key}/visibility")
async def visibility(key: int, hidden: bool):
    if progress or key == 0:
        raise HTTPException(409, "Cannot change this profile now")
    with db:
        db.execute("UPDATE people SET hidden=? WHERE id=?", (hidden, key))
    return {"ok": True}


@app.post("/studies")
async def new_study(item: work.Study, person: int):
    work.person(db, person)
    return {"id": work.study(db, person, item)}


@app.get("/backup")
async def backup(person: int):
    work.person(db, person)
    if progress:
        raise HTTPException(409, "Finish the current run before backing up")
    return StreamingResponse(
        work.bundle(DB, person),
        media_type="application/octet-stream",
        headers={"Content-Disposition": "attachment; filename=envirolab-work.envirolab"},
    )


def parse_plan(data):
    plan = SequencePlan.model_validate(data)
    validate_plan(plan)
    return plan.model_dump_json(exclude_none=True)


def restore_file(source):
    with closing(sqlite3.connect(DB)) as conn, conn:
        result = work.restore(conn, source, parse_plan)
        work.person(conn, result["id"])
        return result


restoring = False


@app.post("/restore")
async def restore(request: Request):
    global restoring
    with tempfile.TemporaryFile() as source:
        async for block in request.stream():
            source.write(block)
        source.seek(0)
        if progress or restoring:
            raise HTTPException(409, "Wait for the current run or restore to finish")
        restoring = True
        try:
            return await asyncio.to_thread(restore_file, source)
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, sqlite3.IntegrityError):
            raise HTTPException(422, "Invalid or incomplete Envirolab backup. No changes saved.")
        finally:
            restoring = False


@app.post("/sequences")
@app.post("/experiments")
async def save(plan: SequencePlan, person: int = 0):
    work.person(db, person)
    validate_plan(plan)
    with db:
        cursor = db.execute(
            "INSERT INTO experiments(plan) VALUES (?)", (plan.model_dump_json(exclude_none=True),)
        )
        db.execute("INSERT INTO library(sequence,person) VALUES(?,?)", (cursor.lastrowid, person))
    await asyncio.to_thread(archive.sync, DB, sequence=cursor.lastrowid)
    return {"id": cursor.lastrowid}


def finish(rid, result):
    record("portal", "Run", str(rid), result)
    with db:
        db.execute("UPDATE runs SET end=? WHERE id=?", (now(), rid))


async def ensure_off(node, uid):
    try:
        await node.command(uid, False, force=True)
        return bool(node.client and node.channels[uid]["value"] == "OFF")
    except Exception:
        record(node.name, "Warning", uid, "OFF unconfirmed")
        return False


async def execute(plan, outputs, rid):
    global progress, windows
    result = "Completed"
    offset = 0
    loop = asyncio.get_running_loop()
    try:
        for index, step in enumerate(plan.steps, 1):
            if windows:
                windows.advance(loop.time(), final=True)
                windows = None
            progress.update(step=index, phase="Switching", deadline=None, position=offset)
            notify_clock()
            record("portal", "Step", str(index), f"{step.seconds} s")
            rule = step.condition
            armed = None
            deadline = None
            active = None
            matched = None
            offset += step.seconds
            while True:
                if windows:
                    windows.advance(loop.time())
                if active is not None:
                    for key, (node, uid) in outputs.items():
                        expected = "ON" if key in active else "OFF"
                        if not node.client or node.channels[uid]["value"] != expected:
                            raise RuntimeError("Lost device or unexpected output")
                if rule:
                    current = rule.evaluate(armed)
                    if current != matched:
                        matched = current
                        record(
                            "portal",
                            "Condition",
                            str(index),
                            f"{rule.describe()} · {matched} · {rule.mode}",
                        )
                    if rule.mode == "advance" and matched:
                        record("portal", "Advance", str(index), "Limit met")
                        break
                if deadline is not None and loop.time() >= deadline:
                    if rule and rule.mode == "advance":
                        record("portal", "Advance", str(index), "Time limit")
                    break
                desired = (
                    [] if rule and rule.mode in ("while", "gesture") and not matched else step.on
                )
                if active != desired:
                    # Always clear unselected outputs before requesting ON.
                    for target in (False, True):
                        for key, (node, uid) in outputs.items():
                            if (key in desired) == target:
                                if (
                                    target
                                    and rule
                                    and (
                                        rule.evaluate(armed) != matched
                                        or deadline is not None
                                        and loop.time() >= deadline
                                    )
                                ):
                                    raise HTTPException(409, "Condition changed during switching")
                                await node.command(uid, target)
                    active = desired
                    if deadline is None:
                        if isinstance(rule, GestureRule):
                            sensor_node, _ = rule.source()
                            armed = (sensor_node.client, sensor_node.gesture_index)
                        start = loop.time()
                        deadline = start + step.seconds
                        channels = [
                            (n.name, uid, ch["name"], ch["unit"])
                            for n in nodes.values()
                            for uid, ch in n.channels.items()
                            if ch["kind"] == "Sensor"
                        ]
                        windows = Windows(start, deadline, step.interval or 1, channels, save_mean)
                        progress.update(phase="Holding", deadline=deadline, position=offset)
                        notify_clock()
                    continue
                await asyncio.sleep(min(0.05 if armed else 0.2, max(0, deadline - loop.time())))
            if armed and active:
                # Do not carry an ON latch across step boundaries.
                for key in active:
                    node, uid = outputs[key]
                    await node.command(uid, False)
    except asyncio.CancelledError:
        result = "Stopped"
    except HTTPException as exc:
        record("portal", "Warning", "Run", exc.detail)
        result = "Aborted"
    except Exception:
        result = "Aborted"
        log.exception("Experiment aborted")
    finally:
        pending, windows = windows, None
        if pending:
            try:
                pending.advance(loop.time(), final=True)
            except Exception:
                log.exception("Final average could not be saved")
                result = "Aborted · average unavailable"
        progress.update(phase="Stopping", deadline=None, position=live_progress()["position"])
        notify_clock()
        confirmed = await asyncio.gather(*(ensure_off(*pair) for pair in outputs.values()))
        if not all(confirmed):
            result += " · OFF unconfirmed"
        finish(rid, result)
        progress = None
        notify_clock()
        await asyncio.to_thread(archive.sync, DB, run=rid)


@app.post("/sequences/{eid}/runs")
@app.post("/experiments/{eid}/run")
async def run_experiment(eid: int, confirmation: BenchConfirmation):
    global sequence, progress
    if (
        hardware_lock.locked()
        or restoring
        or not confirmation.unloaded
        or progress
        or any(n.pending for n in nodes.values())
    ):
        raise HTTPException(409, "Confirm an unloaded, idle bench")
    owner = confirmation.person
    work.person(db, owner)
    if owner or confirmation.study is not None:
        if not db.execute(
            "SELECT 1 FROM studies WHERE id=? AND person=? AND sequence=?",
            (confirmation.study, owner, eid),
        ).fetchone():
            raise HTTPException(409, "Choose a saved experiment for this sequence")
    row = db.execute(
        "SELECT plan FROM experiments JOIN library ON sequence=id WHERE id=? AND person=?",
        (eid, owner),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Experiment missing")
    plan = SequencePlan.model_validate_json(row["plan"])
    validate_plan(plan)
    available = {
        n.name + "/" + uid: (n, uid)
        for n in nodes.values()
        for uid, ch in n.channels.items()
        if n.client and ch["writable"] and ch["value"] == "OFF"
    }
    if set(plan.outputs) - available.keys():
        raise HTTPException(409, "All selected relays must be online and OFF")
    for step in plan.steps:
        if step.condition:
            step.condition.evaluate()
    outputs = {key: available[key] for key in plan.outputs}
    rid = begin_run(confirmation.name.strip() or plan.name, eid, owner, confirmation.study)
    record("portal", "Experiment", plan.name, f"Version {eid}")
    progress = dict(
        id=rid,
        experiment=eid,
        person=owner,
        study=confirmation.study,
        step=0,
        total=len(plan.steps),
        phase="Starting",
        deadline=None,
        position=0,
    )
    sequence = asyncio.create_task(execute(plan, outputs, rid))
    await asyncio.sleep(0)
    return {"id": rid}


def live_progress():
    if not progress:
        return None
    sample = progress.copy()
    deadline = sample.pop("deadline")
    remaining = max(0, deadline - asyncio.get_running_loop().time()) if deadline else 0
    sample["position"] -= remaining
    sample["sample_ms"] = time.time_ns() / 1_000_000
    sample["seconds"] = math.ceil(remaining) if deadline else None
    return sample


def export(run):
    conn = sqlite3.connect(DB, check_same_thread=False)
    try:
        cursor = events(conn, run)
        buf = io.StringIO()
        writer = csv.writer(buf)
        for row in archive.csv_rows(cursor):
            writer.writerow(row)
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate()
        yield buf.getvalue()
    finally:
        conn.close()


@app.get("/events.csv")
async def download(run: int | None = None):
    filename = "envirolab.csv"
    if run is not None:
        row = db.execute("SELECT start FROM runs WHERE id=?", (run,)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown run")
        filename = archive.run_name(run, row["start"]) + ".csv"
    return StreamingResponse(
        export(run),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
