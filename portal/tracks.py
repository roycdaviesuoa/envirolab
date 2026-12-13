"""Build time-aligned, read-only tracks from recorded ESPHome reports."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from itertools import groupby

from fastapi import HTTPException

KINDS = ("Relay", "Input", "Sensor")


def display_names(db, run):
    rows = (
        db.execute("SELECT node,original,label FROM display_names")
        if run is None
        else db.execute(
            "SELECT node,channel,value FROM events WHERE kind='Display name' AND run=?", (run,)
        )
    )
    return {(node, original): label for node, original, label in rows}


def compact(points, width):
    """Keep first, last, minimum and maximum readings per bin. Preserve breaks."""
    if len(points) <= 4000:
        return points
    result = []
    for _, group in groupby(points, lambda p: (int(p[0] / width), p[1] is None)):
        block = list(group)
        if block[0][1] is None:
            result.append(block[0])
            continue
        indices = range(len(block))

        def value(i):
            return block[i][1]

        for i in sorted({0, len(block) - 1, min(indices, key=value), max(indices, key=value)}):
            result.append(block[i])
    return result


def history(path, run, end_time, stale):
    end = datetime.fromisoformat(end_time)
    start = end - timedelta(minutes=15)
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        if run is not None:
            interval = db.execute("SELECT start,end FROM runs WHERE id=?", (run,)).fetchone()
            if not interval:
                raise HTTPException(404, "Unknown recording")
            start = datetime.fromisoformat(interval["start"])
            if interval["end"]:
                end = datetime.fromisoformat(interval["end"])
            rows = db.execute("SELECT * FROM events WHERE run=? ORDER BY id", (run,))
        else:
            # Prepend previous channel values and disconnects to the rolling window.
            boundary = start.isoformat(timespec="milliseconds")
            rows = db.execute(
                """
                WITH local AS (SELECT * FROM events WHERE run IS NULL OR run NOT IN
                    (SELECT run FROM ownership WHERE imported=1 OR person!=0)), prior AS (
                    SELECT max(id) AS id FROM local
                    WHERE time < ? AND (kind IN ('Relay','Input','Sensor')
                      OR (kind='Gap' AND (channel='Device' OR node='portal')))
                    GROUP BY node,kind,channel
                )
                SELECT * FROM events WHERE id IN (SELECT id FROM prior)
                UNION ALL SELECT * FROM local WHERE time >= ? ORDER BY id
                """,
                (boundary, boundary),
            )
        length = max(0.001, (end - start).total_seconds())
        tracks = {}
        gaps = []

        def add(key, t, value, window=None):
            channel = tracks[key]
            points = channel["points"]
            if channel["kind"] == "Sensor":
                if (
                    points
                    and points[-1][1] is not None
                    and t - points[-1][0] > stale + (window or 0)
                ):
                    points.append([points[-1][0] + stale, None])
                if window is not None:
                    channel["averaged"] = True
                if value is not None:
                    value = float(value)
            if t < 0:
                points.clear()
            if t < 0 and channel["kind"] == "Sensor" and t < -stale:
                value = None
            points.append([max(0, t), value])

        for row in rows:
            kind, node, name = row["kind"], row["node"], row["channel"]
            if kind not in (*KINDS, "Initial", "Gap", "Network"):
                continue
            t = min(length, (datetime.fromisoformat(row["time"]) - start).total_seconds())
            if kind == "Gap" or (kind == "Network" and row["value"] == "Offline"):
                for key in tracks:
                    if node == "portal" or (key[0] == node and name in ("Device", key[1])):
                        add(key, t, None)
                if t >= 0:
                    gaps.append(t)
                continue
            if kind == "Network":
                continue
            value = row["value"]
            if kind == "Initial":
                if run is None:
                    continue
                # Legacy snapshots stored names without entity types.
                previous = db.execute(
                    """SELECT kind FROM events WHERE node=? AND channel=?
                    AND kind IN ('Relay','Input','Sensor') AND run=? ORDER BY abs(id-?) LIMIT 1""",
                    (node, name, run, row["id"]),
                ).fetchone()
                kind = (
                    previous[0] if previous else ("Relay" if value in ("ON", "OFF") else "Sensor")
                )
                t = 0
            key = (node, name, kind)
            tracks.setdefault(
                key, dict(node=node, name=name, kind=kind, unit=row["unit"], points=[])
            )
            add(key, t, None if value == "Unknown" else value, row["window_s"])
        labels = display_names(db, run)
        for track in tracks.values():
            node, name = track["node"], track["name"]
            track["node"] = labels.get((node, ""), node)
            track["name"] = labels.get((node, name), name)
            if track["kind"] == "Sensor":
                points = track["points"]
                if (
                    not track.get("averaged")
                    and points
                    and points[-1][1] is not None
                    and length - points[-1][0] > stale
                ):
                    points.append([points[-1][0] + stale, None])
                track["points"] = compact(points, length / 1500)
    return dict(
        start=start.isoformat(),
        length=length,
        gaps=gaps,
        tracks=sorted(
            tracks.values(), key=lambda x: (KINDS.index(x["kind"]), x["node"], x["name"])
        ),
    )
