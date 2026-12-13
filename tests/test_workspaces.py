import asyncio
import io
import tempfile
import unittest
from pathlib import Path

from portal import app as p
from portal import workspaces as work
from portal.sampling import Windows


class WorkspaceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p.DB = Path(tmp.name) / "bench.db"
        p.db = p.database(p.DB)
        self.addCleanup(p.db.close)
        self.a = work.save_person(p.db, "Ana")
        self.b = work.save_person(p.db, "Ben")
        self.node = p.Node(
            dict(name="sim", label="Sim", host="localhost", bench_outputs=["relay"]), ""
        )
        self.node.discover(
            [
                p.esp.SensorInfo(key=1, name="Temp"),
                p.esp.SwitchInfo(key=2, name="Relay", object_id="relay"),
            ]
        )
        self.node.client = self
        p.nodes = {"sim": self.node}
        self.switch_command(2, False)
        self.plan = p.SequencePlan(
            name="Average",
            outputs=["sim/0-Relay-2"],
            steps=[p.Step(on=[], seconds=30, interval=10)],
        )

    def switch_command(self, key, state, device_id=0):
        self.node.report(p.esp.SwitchState(key=key, state=state))

    async def test_student_roundtrip(self):
        sid = (await p.save(self.plan, self.a))["id"]
        item = work.Study(name="Cooling", description="Mean over time", sequence=sid)
        study = work.study(p.db, self.a, item)
        with self.assertRaises(p.HTTPException):
            work.study(p.db, self.b, item)
        with self.assertRaises(p.HTTPException):
            await p.run_experiment(
                sid, p.BenchConfirmation(person=self.b, study=study, unloaded=True)
            )
        rid = (
            await p.run_experiment(
                sid, p.BenchConfirmation(person=self.a, study=study, unloaded=True)
            )
        )["id"]
        await asyncio.sleep(0.025)
        for value in (12, 18):
            self.node.report(p.esp.SensorState(key=1, state=value))
        await p.stop(rid)
        self.assertFalse((await p.status(person=self.b))["sequences"])
        self.assertFalse((await p.status(person=self.b))["runs"])
        with self.assertRaises(p.HTTPException):
            await p.status(rid, person=self.b)
        events = (await p.status(rid, person=self.a))["events"]
        (sensor,) = [e for e in events if e["kind"] == "Sensor"]
        self.assertEqual(
            (sensor["samples"], sensor["value"], sensor["quality"]), (2, "15.0", "Partial")
        )
        self.assertIn("Partial", "".join(p.export(rid)))
        data = b"".join(work.bundle(p.DB, self.a))
        self.assertNotIn(b"Ben", data)
        p.DB = p.DB.with_name("other.db")
        p.db = p.database(p.DB)
        self.addCleanup(p.db.close)
        work.save_person(p.db, "Ben")
        with self.assertRaises(ValueError):
            p.restore_file(io.BytesIO(data[:-12]))
        self.assertEqual(len(work.people(p.db)), 2)
        result = p.restore_file(io.BytesIO(data))
        self.assertEqual(result["added"], 3)
        self.assertEqual(p.restore_file(io.BytesIO(data))["added"], 0)
        state = await p.status(person=result["id"])
        self.assertEqual(state["studies"][0]["description"], item.description)
        self.assertEqual(state["runs"][0]["study"], state["studies"][0]["id"])
        self.assertEqual(state["runs"][0]["sequence_id"], state["sequences"][0]["id"])
        self.assertEqual(data, b"".join(work.bundle(p.DB, result["id"])))
        self.assertTrue(p.history(p.DB, state["runs"][0]["id"], p.now(), 3)["tracks"])
        await p.visibility(result["id"], True)
        with self.assertRaises(p.HTTPException):
            await p.status(person=result["id"])
        await p.visibility(result["id"], False)
        self.assertEqual((await p.status(person=result["id"]))["runs"], state["runs"])

    def test_same_name_on_another_machine(self):
        original = b"".join(work.bundle(p.DB, self.a))
        work.save_person(p.db, "Ana Smith", self.a)
        self.assertEqual(p.restore_file(io.BytesIO(original))["id"], self.a)
        p.DB = p.DB.with_name("new.db")
        db = p.database(p.DB)
        self.addCleanup(db.close)
        local = work.save_person(db, "Ana")
        restored = p.restore_file(io.BytesIO(original))["id"]
        self.assertNotEqual(local, restored)
        self.assertEqual(work.person(db, restored), "Ana (2)")

    def test_intervals(self):
        rows = []
        w = Windows(0, 25, 10, ["T"], lambda *args: rows.append(args))
        for i in range(10):
            w.add(i, "T", i)
        w.add(10, "T", 42)
        w.advance(25)
        self.assertEqual(
            rows,
            [
                ("T", "4.5", 10, 10, "Complete"),
                ("T", "42.0", 1, 10, "Missing"),
                ("T", "Unknown", 0, 5, "Partial, Missing"),
            ],
        )
