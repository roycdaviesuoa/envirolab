"""Real-time acquisition check, in a separate process and database. No switching."""

import argparse
import asyncio
import json
import os
import signal
import subprocess
import time
from datetime import datetime, timezone

import yaml
from virtual_bench import BUILD, build

from portal import app as portal

DATA = portal.HERE / "endurance"


class Observer(portal.Node):
    """Track arrival intervals without polling outputs or issuing commands."""

    def __init__(self, node):
        super().__init__({**node.cfg, "bench_outputs": []}, node.secret)
        self.samples = 0
        self.longest = 0
        self.previous = None

    async def command(self, *args, **kwargs):
        raise RuntimeError("Read-only observer")

    def report(self, state):
        super().report(state)
        if isinstance(state, portal.esp.SensorState):
            stamp = time.clock_gettime(time.CLOCK_BOOTTIME)
            if self.previous is not None:
                self.longest = max(self.longest, stamp - self.previous)
            self.previous = stamp
            self.samples += 1


async def observe(seconds, folder, virtual, hardware):
    portal.DB = folder / "reports.sqlite3"
    portal.db = portal.database(portal.DB)
    nodes = [Observer(n) for n, _ in virtual]
    if hardware:
        cfg = next(
            c
            for c in json.loads((portal.HERE / "nodes.json").read_text())
            if c["name"] == "envirolab-01"
        )
        keys = yaml.safe_load((portal.HERE.parent / "esphome/secrets.yaml").read_text())
        nodes.append(Observer(portal.Node(cfg, keys[cfg["key"]])))
    procs = []
    workers = []
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    loop.add_signal_handler(signal.SIGTERM, stop.set)
    loop.add_signal_handler(signal.SIGINT, stop.set)
    try:
        for _, program in virtual:
            procs.append(
                subprocess.Popen(
                    [program],
                    cwd=folder,
                    env={**os.environ, "HOME": str(folder)},
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
        await asyncio.sleep(0.5)
        workers = [asyncio.create_task(n.watch()) for n in nodes]
        async with asyncio.timeout(60):
            while not all(
                n.client and n.channels and all(c["time"] for c in n.channels.values())
                for n in nodes
            ):
                if stop.is_set():
                    return
                await asyncio.sleep(0.2)
        portal.db.execute("CREATE INDEX IF NOT EXISTS by_kind ON events(kind,id)")
        portal.record("test", "Test", "Acquisition", "Started")
        first = portal.db.execute("SELECT max(id) FROM events").fetchone()[0]
        started = portal.now()
        begin = time.clock_gettime(time.CLOCK_BOOTTIME)
        for n in nodes:
            n.samples = 0
            n.previous = begin
            n.longest = 0
        while True:
            elapsed = time.clock_gettime(time.CLOCK_BOOTTIME) - begin
            gaps = portal.db.execute(
                "SELECT COUNT(*) FROM events WHERE kind='Gap' AND id>?", (first,)
            ).fetchone()[0]
            stats = [
                dict(
                    name=n.name,
                    online=bool(n.client),
                    samples=n.samples,
                    longest=round(max(n.longest, begin + elapsed - n.previous), 3)
                    if n in nodes[:2]
                    else None,
                )
                for n in nodes
            ]
            state = "Running"
            if stop.is_set():
                state = "Stopped"
            elif any(w.done() for w in workers) or any(proc.poll() is not None for proc in procs):
                state = "Failed"
            elif elapsed >= seconds:
                valid = all(
                    s["longest"] <= portal.STALE_SECONDS and s["samples"] >= seconds * 0.98
                    for s in stats[:2]
                )
                integrity = portal.db.execute("PRAGMA integrity_check").fetchone()[0]
                state = (
                    "Passed"
                    if valid and not gaps and integrity == "ok" and all(n.client for n in nodes)
                    else "Review"
                )
            summary = dict(
                start=started,
                updated=portal.now(),
                seconds=seconds,
                elapsed=int(elapsed),
                gaps=gaps,
                state=state,
                nodes=stats,
            )
            temporary = folder / "status.tmp"
            temporary.write_text(json.dumps(summary, indent=2))
            temporary.replace(folder / "status.json")
            if state != "Running":
                portal.record("test", "Test", "Acquisition", state)
                print(json.dumps(summary), flush=True)
                if state == "Failed":
                    raise RuntimeError("A test process exited early")
                break
            try:
                await asyncio.wait_for(stop.wait(), min(5, seconds - elapsed))
            except TimeoutError:
                pass
    finally:
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(5)
        portal.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=86400)
    parser.add_argument("--observe-esp32", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 86400:
        parser.error("Choose 1 to 86400 seconds")
    os.umask(0o077)
    BUILD.mkdir(exist_ok=True)
    folder = DATA / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True)
    asyncio.run(observe(args.seconds, folder, [build(i) for i in (3, 4)], args.observe_esp32))
