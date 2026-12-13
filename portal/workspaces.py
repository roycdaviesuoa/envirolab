"""Named workspaces and portable, line-delimited bench records."""

import hashlib
import json
import math
import sqlite3
from contextlib import closing
from datetime import datetime

from fastapi import HTTPException
from pydantic import BaseModel, Field


class Person(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class Study(Person):
    description: str = Field(max_length=4000)
    sequence: int


def setup(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS people(
          id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, hidden INTEGER DEFAULT 0,
          token TEXT UNIQUE DEFAULT (hex(randomblob(16))));
        INSERT OR IGNORE INTO people(id,name,token) VALUES(0,'Shared bench','00000000000000000000000000000000');
        CREATE TABLE IF NOT EXISTS library(
          sequence INTEGER PRIMARY KEY, person INTEGER, token TEXT DEFAULT (hex(randomblob(16))),
          UNIQUE(person,token));
        CREATE TABLE IF NOT EXISTS studies(
          id INTEGER PRIMARY KEY, person INTEGER, name TEXT, description TEXT, sequence INTEGER,
          token TEXT DEFAULT (hex(randomblob(16))), UNIQUE(person,token));
        CREATE TABLE IF NOT EXISTS ownership(
          run INTEGER PRIMARY KEY, person INTEGER, study INTEGER, imported INTEGER DEFAULT 0,
          token TEXT DEFAULT (hex(randomblob(16))), UNIQUE(person,token));
        INSERT OR IGNORE INTO library(sequence,person) SELECT id,0 FROM experiments;
        INSERT OR IGNORE INTO ownership(run,person) SELECT id,0 FROM runs;
    """)


def people(db):
    return [
        dict(row)
        for row in db.execute("""
        SELECT id,name,hidden,(SELECT count(*) FROM library WHERE person=p.id) sequences,
        (SELECT count(*) FROM studies WHERE person=p.id) studies,
        (SELECT count(*) FROM ownership WHERE person=p.id) runs
        FROM people p ORDER BY id=0,name COLLATE NOCASE""")
    ]


def person(db, key):
    row = db.execute("SELECT name FROM people WHERE id=? AND hidden=0", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Choose an experimenter")
    return row[0]


def save_person(db, name, key=None):
    name = name.strip()
    if not name or key == 0:
        raise HTTPException(422, "Choose a different name")
    try:
        with db:
            if key is None:
                return db.execute("INSERT INTO people(name) VALUES(?)", (name,)).lastrowid
            person(db, key)
            db.execute("UPDATE people SET name=? WHERE id=?", (name, key))
            return key
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This name is already listed. Choose it or add an initial.")


def study(db, owner, item):
    if (
        not item.name.strip()
        or not db.execute(
            "SELECT 1 FROM library WHERE sequence=? AND person=?", (item.sequence, owner)
        ).fetchone()
    ):
        raise HTTPException(422, "Enter an experiment name and choose your saved sequence")
    with db:
        return db.execute(
            """INSERT INTO studies(person,name,description,sequence)
          VALUES(?,?,?,?)""",
            (owner, item.name.strip(), item.description.strip(), item.sequence),
        ).lastrowid


def records(db, owner):
    identity = db.execute("SELECT token FROM people WHERE id=?", (owner,)).fetchone()[0]
    yield ["envirolab-work-v1", person(db, owner), identity]
    for row in db.execute(
        """SELECT token,plan FROM library JOIN experiments ON id=sequence
            WHERE person=? ORDER BY id""",
        (owner,),
    ):
        yield ["sequence", row[0], json.loads(row[1])]
    for row in db.execute(
        """SELECT s.token,s.name,s.description,l.token FROM studies s
            JOIN library l ON l.sequence=s.sequence WHERE s.person=? ORDER BY s.id""",
        (owner,),
    ):
        yield ["experiment", *row]
    for row in db.execute(
        """SELECT o.token,r.name,r.start,r.end,l.token,s.token,r.id
            FROM ownership o JOIN runs r ON r.id=o.run
            LEFT JOIN run_experiments x ON x.run=r.id
            LEFT JOIN library l ON l.sequence=x.experiment
            LEFT JOIN studies s ON s.id=o.study WHERE o.person=? AND r.end IS NOT NULL
            ORDER BY r.id""",
        (owner,),
    ):
        yield ["run", *row[:-1]]
        for event in db.execute(
            """SELECT time,node,kind,channel,value,unit,samples,window_s,quality FROM events
                WHERE run=? ORDER BY id""",
            (row[-1],),
        ):
            yield ["event", *event]


def bundle(path, owner):
    # Stream large runs in chunks, with a trailer to detect incomplete copies.
    digest = hashlib.sha256()
    block = bytearray()
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        for row in records(db, owner):
            line = (json.dumps(row, ensure_ascii=False) + "\n").encode()
            digest.update(line)
            block.extend(line)
            if len(block) >= 65536:
                yield bytes(block)
                block.clear()
    block.extend(json.dumps(["end", digest.hexdigest()]).encode())
    yield bytes(block)


def check(condition):
    if not condition:
        raise ValueError("Invalid workspace record")


def stamp(value):
    dt = datetime.fromisoformat(value)
    check(dt.tzinfo is not None and 1 < dt.year < 9999)
    return dt


def restore(db, source, parse_plan):
    digest = hashlib.sha256()
    sequences, studies = {}, {}
    owner = run = None
    added = 0
    for line in source:
        row = json.loads(line)
        check(isinstance(row, list) and len(row) >= 2)
        kind, token = row[:2]
        if kind == "end":
            check(owner is not None and digest.hexdigest() == token and not source.read(1))
            return dict(id=owner, added=added)
        digest.update(line)
        if owner is None:
            check(
                kind == "envirolab-work-v1"
                and isinstance(token, str)
                and 0 < len(token.strip()) <= 80
            )
            identity = row[2]
            check(isinstance(identity, str) and len(identity) == 32)
            match = db.execute("SELECT id,hidden FROM people WHERE token=?", (identity,)).fetchone()
            if match:
                if match[1]:
                    raise HTTPException(
                        409, "Restore this person in Admin before loading their backup."
                    )
                owner = match[0]
            else:
                # Two students from different machines can have the same display name.
                name = token.strip()
                number = 1
                while db.execute("SELECT 1 FROM people WHERE name=?", (name,)).fetchone():
                    number += 1
                    name = f"{token.strip()[:65]} ({number})"
                owner = db.execute(
                    "INSERT INTO people(name,token) VALUES(?,?)", (name, identity)
                ).lastrowid
            continue
        if kind == "event":
            _, time, node, event, channel, value, unit, samples, interval, quality = row
            check(run is not None and all(isinstance(v, str) for v in row[:7]))
            check(
                (samples is None and interval is None and quality is None)
                or (
                    event == "Sensor"
                    and type(samples) is int
                    and samples >= 0
                    and isinstance(interval, (float, int))
                    and 0 <= interval <= 86400
                    and isinstance(quality, str)
                )
            )
            stamp(time)
            if event == "Sensor" or event == "Initial" and value not in ("ON", "OFF"):
                check(value == "Unknown" or math.isfinite(float(value)))
            if event in ("Input", "Relay"):
                check(value in ("ON", "OFF", "Unknown"))
            if run:
                db.execute(
                    """INSERT INTO events(time,node,kind,channel,value,unit,samples,window_s,quality,run)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (*row[1:], run),
                )
            continue
        run = None
        check(isinstance(token, str) and len(token) == 32)
        if kind == "sequence":
            plan = parse_plan(row[2])
            old = db.execute(
                """SELECT sequence,plan FROM library JOIN experiments ON id=sequence
                WHERE person=? AND token=?""",
                (owner, token),
            ).fetchone()
            if old:
                check(json.loads(old[1]) == json.loads(plan))
                sequences[token] = old[0]
                continue
            sid = db.execute("INSERT INTO experiments(plan) VALUES(?)", (plan,)).lastrowid
            db.execute("INSERT INTO library VALUES(?,?,?)", (sid, owner, token))
            sequences[token] = sid
        elif kind == "experiment":
            _, _, name, description, seq = row
            item = Study(name=name, description=description, sequence=sequences[seq])
            old = db.execute(
                "SELECT id,name,description,sequence FROM studies WHERE person=? AND token=?",
                (owner, token),
            ).fetchone()
            if old:
                check(tuple(old[1:]) == (item.name, item.description, item.sequence))
                studies[token] = (old[0], seq)
                continue
            sid = db.execute(
                """INSERT INTO studies(person,name,description,sequence,token)
                VALUES(?,?,?,?,?)""",
                (owner, name, description, item.sequence, token),
            ).lastrowid
            studies[token] = (sid, seq)
        elif kind == "run":
            _, _, name, start, end, seq, study_id = row
            check(isinstance(name, str) and 0 < len(name) <= 80 and stamp(start) <= stamp(end))
            if db.execute(
                "SELECT 1 FROM ownership WHERE person=? AND token=?", (owner, token)
            ).fetchone():
                run = 0
                continue
            link = None
            if study_id is not None:
                link, original = studies[study_id]
                check(seq == original)
            run = db.execute(
                "INSERT INTO runs(name,start,end) VALUES(?,?,?)", (name, start, end)
            ).lastrowid
            db.execute("INSERT INTO ownership VALUES(?,?,?,1,?)", (run, owner, link, token))
            if seq is not None:
                db.execute("INSERT INTO run_experiments VALUES(?,?)", (run, sequences[seq]))
        else:
            raise ValueError
        added += 1
    raise ValueError("Incomplete file")
