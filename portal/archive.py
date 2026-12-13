"""Export portable sequences and timestamped bench records from SQLite."""

import csv
import json
import logging
import re
import sqlite3
import tempfile
import unicodedata
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Pacific/Auckland")
log = logging.getLogger("uvicorn.error")


def local(utc):
    return datetime.fromisoformat(utc).astimezone(ZONE)


def run_name(rid, start):
    return f"run-{rid:03d}-{local(start):%Y-%m-%d_%H-%M-%S}"


def root_for(path):
    # Keep disposable test databases and their exports together.
    parent = Path(path).resolve().parent
    return (parent.parent if parent == Path(__file__).resolve().parent else parent) / "data"


@contextmanager
def atomic(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8", newline="", delete=False
    ) as stream:
        temp = Path(stream.name)
        try:
            yield stream
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def write_json(path, obj):
    with atomic(path) as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def portable(plan):
    data = json.loads(plan)
    version = 2 if any(s.get("condition") for s in data["steps"]) else 1
    if any(s.get("interval") for s in data["steps"]):
        version = 3
    if any((s.get("condition") or {}).get("mode") == "gesture" for s in data["steps"]):
        version = 4
    return {"format": f"envirolab-experiment-v{version}", **data}


def csv_rows(cursor):
    """Use the original UTC time plus a local timestamp with its actual offset."""
    yield [c[0] for c in cursor.description] + ["time_local"]
    for row in cursor:
        values = []
        for x in row:
            if isinstance(x, str) and x.lstrip().startswith(("=", "+", "@", "-")):
                try:
                    float(x)
                except ValueError:
                    x = "'" + x
            values.append(x)
        yield values + [local(row[1]).isoformat(timespec="milliseconds")]


def write_run(db, root, row):
    rid = row["id"]
    start = local(row["start"])
    folder = root / "experiments" / start.date().isoformat() / run_name(rid, row["start"])
    meta = folder / "metadata.json"
    readings = folder / "readings.csv"
    snapshot = folder / "sequence.json"
    if row["plan"] and not snapshot.exists():
        write_json(snapshot, portable(row["plan"]))
    if row["end"] and meta.exists() and readings.exists():
        try:
            if json.loads(meta.read_text())["end_utc"] == row["end"]:
                return
        except (ValueError, KeyError):
            pass
    end = local(row["end"]) if row["end"] else None
    result = "Recording"
    count = None
    if end:
        with atomic(readings) as stream:
            writer = csv.writer(stream)
            cursor = db.execute("SELECT * FROM events WHERE run=? ORDER BY id", (rid,))
            for count, record in enumerate(csv_rows(cursor)):
                writer.writerow(record)
        last = db.execute(
            "SELECT value FROM events WHERE run=? AND kind='Run' ORDER BY id DESC LIMIT 1", (rid,)
        ).fetchone()
        result = last[0] if last else "Closed"
    write_json(
        meta,
        dict(
            run_id=rid,
            name=row["name"],
            sequence_id=row["experiment"],
            experimenter=row["person_name"],
            experiment=row["study_name"],
            description=row["description"],
            timezone=ZONE.key,
            start_local=start.isoformat(timespec="milliseconds"),
            end_local=end.isoformat(timespec="milliseconds") if end else None,
            start_utc=row["start"],
            end_utc=row["end"],
            status=result,
            event_count=count,
            timestamp_basis="Portal receipt time. time is UTC and time_local includes the Auckland offset.",
        ),
    )


def sync(path, *, sequence=None, run=None):
    """Create missing exports at startup or refresh one record after a write."""
    root = root_for(path)
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            if run is None:
                query = "SELECT * FROM experiments"
                rows = (
                    db.execute(query)
                    if sequence is None
                    else db.execute(query + " WHERE id=?", (sequence,))
                )
                for row in rows:
                    plan = portable(row["plan"])
                    name = (
                        unicodedata.normalize("NFKD", plan["name"])
                        .encode("ascii", "ignore")
                        .decode()
                    )
                    slug = re.sub("[^a-z0-9]+", "-", name.lower()).strip("-") or "sequence"
                    target = root / "sequences" / f"{slug}-v{row['id']:03d}.json"
                    if not target.exists():
                        write_json(target, plan)
            if sequence is None:
                query = """SELECT runs.*, experiment, plan,p.name AS person_name,s.name AS study_name,s.description FROM runs
                   LEFT JOIN ownership o ON o.run=runs.id LEFT JOIN people p ON p.id=o.person
                   LEFT JOIN studies s ON s.id=o.study
                   LEFT JOIN run_experiments ON runs.id=run_experiments.run
                   LEFT JOIN experiments ON experiments.id=run_experiments.experiment"""
                rows = (
                    db.execute(query)
                    if run is None
                    else db.execute(query + " WHERE runs.id=?", (run,))
                )
                for row in rows:
                    write_run(db, root, row)
        return True
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError):
        log.exception("File export failed. Retrying missing files on next portal start.")
        return False
