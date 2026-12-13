"""Check a day's worth of synthetic readings without waiting or using hardware."""

import asyncio
import csv
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from portal import app as p


async def main():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    count = 86400
    with tempfile.TemporaryDirectory() as tmp:
        p.nodes = {}
        p.DB = Path(tmp) / "sample.sqlite3"
        p.db = p.database(p.DB)
        with p.db:
            p.db.execute(
                "INSERT INTO runs VALUES(1,?,?,?)",
                ("Synthetic day", start.isoformat(), (start + timedelta(days=1)).isoformat()),
            )
            p.db.executemany(
                "INSERT INTO events(time,node,kind,channel,value,unit,run) "
                "VALUES(?, 'sim', 'Sensor','Temperature',?,'C',1)",
                (
                    (
                        (start + timedelta(seconds=i)).isoformat(timespec="milliseconds"),
                        str(20 + (i % 10) / 10),
                    )
                    for i in range(count)
                ),
            )
        p.db.close()
        p.db = p.database(p.DB)
        cursor = None
        seen = 0
        while True:
            data = await p.status(1, cursor)
            for row in data["events"]:
                assert row["id"] == count - seen
                seen += 1
            if not data["older"]:
                break
            cursor = data["events"][-1]["id"]
        assert seen == count
        path = Path(tmp) / "sample.csv"
        with path.open("w", newline="") as file:
            file.writelines(p.export(1))
        with path.open(newline="") as file:
            n = 0
            for n, row in enumerate(csv.DictReader(file), 1):
                assert datetime.fromisoformat(row["time"]) == start + timedelta(seconds=count - n)
                assert row["run"] == "1" and row["unit"] == "C"
            assert n == count
        with sqlite3.connect(Path(tmp) / "archive.sqlite3") as archive:
            p.db.backup(archive)
            assert archive.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert archive.execute("SELECT count(*) FROM events").fetchone()[0] == count
        archive.close()
        p.db.close()
        print(
            f"{seen:,} samples, {p.DB.stat().st_size:,} SQLite bytes, {path.stat().st_size:,} CSV bytes"
        )


if __name__ == "__main__":
    asyncio.run(main())
