import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from portal import app as p


class Bench(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p.DB = Path(tmp.name) / "test.sqlite3"
        p.db = p.database(p.DB)
        self.addCleanup(p.db.close)
        self.node = p.Node(
            dict(name="test", label="Test", host="127.0.0.1", bench_outputs=["relay"]), ""
        )
        p.nodes = {"test": self.node}
        self.node.discover(
            [
                p.esp.SwitchInfo(key=1, object_id="relay", name="Relay"),
                p.esp.SensorInfo(key=2, name="Temp", unit_of_measurement="C"),
                p.esp.BinarySensorInfo(key=3, name="Contact"),
            ]
        )
        self.node.client = self
        self.switch_command(1, False)
        self.plan = p.SequencePlan(
            name="Test",
            outputs=["test/0-Relay-1"],
            steps=[p.Step(seconds=10, on=["test/0-Relay-1"])],
        )

    def switch_command(self, key, state, device_id=0):
        self.node.report(p.esp.SwitchState(key=key, state=state))

    async def begin(self):
        eid = (await p.save(self.plan))["id"]
        result = await p.run_experiment(eid, p.BenchConfirmation(unloaded=True))
        await asyncio.sleep(0.03)
        self.assertEqual(self.node.channels["0-Relay-1"]["value"], "ON")
        return result["id"]

    async def test_stop(self):
        rid = await self.begin()
        with self.assertRaises(p.HTTPException):
            await p.relay("test", "0-Relay-1", p.Switch(on=True))
        await p.stop(rid)
        self.assertIsNone(p.progress)
        self.assertEqual(self.node.channels["0-Relay-1"]["value"], "OFF")
        self.assertEqual((await p.status(rid))["events"][0]["value"], "Stopped")

    async def test_disconnect(self):
        rid = await self.begin()
        self.node.client = None
        with self.assertLogs("uvicorn.error", level="ERROR"):
            await asyncio.wait_for(p.sequence, 1)
        self.assertIn("OFF unconfirmed", (await p.status(rid))["events"][0]["value"])

    async def test_sensor_history(self):
        p.begin_run("Readings", (await p.save(self.plan))["id"])
        self.node.report(p.esp.SensorState(key=2, state=23.5))
        self.node.report(p.esp.BinarySensorState(key=3, state=True))
        p.finish(1, "Completed")
        csv = "".join(p.export(1))
        self.assertIn("Sensor,Temp,23.5,C", csv)
        self.assertIn("Input,Contact,ON", csv)
        self.assertNotIn("Request", csv)
        self.assertNotIn("Temp", "".join(p.export(2)))

    async def test_restart(self):
        await p.save(self.plan)
        p.begin_run("Interrupted run", 1)
        p.db.close()
        with tempfile.TemporaryDirectory() as root:
            app_path = Path(root) / "portal"
            app_path.mkdir()
            (app_path / "nodes.json").write_text("[]")
            (app_path.parent / "esphome").mkdir()
            (app_path.parent / "esphome/secrets.yaml").write_text("{}")
            with patch.object(p, "HERE", app_path):
                async with p.lifespan(p.app):
                    result = await p.status()
                    self.assertEqual(result["sequences"][0]["name"], "Test")
                    self.assertIsNotNone(result["runs"][0]["end"])
                    self.assertIsNone(result["progress"])

    async def test_reject_unsafe_start(self):
        await p.save(self.plan)
        with self.assertRaises(p.HTTPException):
            await p.run_experiment(1, p.BenchConfirmation(unloaded=False))
        self.node.client = None
        with self.assertRaises(p.HTTPException):
            await p.run_experiment(1, p.BenchConfirmation(unloaded=True))

    async def test_day_limit(self):
        self.plan.steps = [p.Step(seconds=86400, on=[])]
        await p.save(self.plan)
        self.plan.steps.append(p.Step(seconds=1, on=[]))
        with self.assertRaises(p.HTTPException):
            await p.save(self.plan)
        for duration in [0, 0.5, 86401]:
            with self.assertRaises(ValueError):
                p.Step(seconds=duration, on=[])

    async def test_sensor_gap_and_recovery(self):
        report = p.esp.SensorState(key=2, state=22)
        self.node.report(report)
        self.node.last_sample["0-Sensor-2"] -= 4
        self.node.check_samples()
        self.node.check_samples()
        self.assertIsNone(self.node.channels["0-Sensor-2"]["value"])
        self.node.report(report)
        kinds = [r["kind"] for r in p.events(p.db, None) if r["channel"] == "Temp"]
        self.assertEqual(kinds, ["Sensor", "Resume", "Gap", "Sensor"])

    async def test_history_paging_and_restart(self):
        with patch.object(self, "switch_command") as command:
            p.begin_run("Day", (await p.save(self.plan))["id"])
            for i in range(220):
                self.node.report(p.esp.SensorState(key=2, state=i))
            p.finish(1, "Completed")
            command.assert_not_called()
        p.db.close()
        p.db = p.database(p.DB)
        self.addCleanup(p.db.close)
        cursor = None
        history = []
        while True:
            page = await p.status(1, cursor)
            history.extend(page["events"])
            if not page["older"]:
                break
            cursor = history[-1]["id"]
        self.assertEqual(
            [int(float(e["value"])) for e in reversed(history) if e["kind"] == "Sensor"],
            list(range(220)),
        )
        self.assertEqual(page["runs"][0]["name"], "Day")
        self.assertIsNotNone(page["runs"][0]["end"])

    def test_endurance_report_liveness(self):
        import json

        with tempfile.TemporaryDirectory() as tmp, patch.object(p, "HERE", Path(tmp)):
            self.assertIsNone(p.endurance_status())
            path = Path(tmp) / "endurance/20261214/status.json"
            path.parent.mkdir(parents=True)
            for state, stamp, expected in [
                ("Running", p.now(), "Running"),
                ("Running", "2000-01-01T00:00:00+00:00", "No recent update"),
                ("Passed", "2000-01-01T00:00:00+00:00", "Passed"),
            ]:
                path.write_text(json.dumps(dict(state=state, updated=stamp)))
                self.assertEqual(p.endurance_status()["state"], expected)

    async def test_archive_snapshot_and_recovery(self):
        import csv
        import json
        from datetime import datetime

        rid = await self.begin()
        root = p.DB.parent / "data"
        (folder,) = (root / "experiments").glob("*/*")
        (sequence,) = (root / "sequences").glob("*.json")
        self.assertEqual(sequence.read_bytes(), (folder / "sequence.json").read_bytes())
        self.assertEqual(json.loads(sequence.read_text())["format"], "envirolab-experiment-v1")
        self.assertEqual(json.loads((folder / "metadata.json").read_text())["status"], "Recording")
        self.node.report(p.esp.SensorState(key=2, state=23.5))
        await p.stop(rid)
        meta = json.loads((folder / "metadata.json").read_text())
        self.assertEqual(meta["status"], "Stopped")
        self.assertEqual(meta["sequence_id"], 1)
        self.assertIn(meta["start_local"][:10], folder.name)
        with (folder / "readings.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(meta["event_count"], len(rows))
        self.assertTrue(any(r["kind"] == "Sensor" for r in rows))
        for r in rows:
            self.assertEqual(
                datetime.fromisoformat(r["time"]), datetime.fromisoformat(r["time_local"])
            )
        original = (folder / "readings.csv").read_bytes()
        (folder / "readings.csv").unlink()
        self.assertTrue(p.archive.sync(p.DB))
        self.assertEqual(original, (folder / "readings.csv").read_bytes())

    async def test_legacy_archive_and_version_names(self):
        self.plan.name = "../../Test"
        await p.save(self.plan)
        await p.save(self.plan)
        root = p.DB.parent / "data"
        self.assertEqual(len(list((root / "sequences").glob("test-v*.json"))), 2)
        with p.db:
            p.db.execute("INSERT INTO runs(name,start) VALUES(?,?)", ("Legacy recording", p.now()))
        p.finish(1, "Completed")
        self.assertTrue(p.archive.sync(p.DB))
        (folder,) = (root / "experiments").glob("*/*")
        self.assertFalse((folder / "sequence.json").exists())
        self.assertTrue((folder / "readings.csv").is_file())

    async def test_only_sequences_start_runs(self):
        self.assertNotIn("/runs", {route.path for route in p.app.routes})
        rid = await self.begin()
        await p.stop(rid)
        self.assertEqual((await p.status())["runs"][0]["sequence_id"], 1)
        with self.assertRaises(p.HTTPException):
            await p.stop(rid)

    def rule(self, mode="while"):
        self.plan.steps[0].condition = p.Condition(
            mode=mode, sensor="test/0-Sensor-2", unit="C", operator="above", limit=20
        )

    async def test_required_sensor(self):
        self.rule()
        await p.save(self.plan)
        with self.assertRaises(p.HTTPException):
            await p.run_experiment(1, p.BenchConfirmation(unloaded=True))
        self.node.report(p.esp.SensorState(key=2, state=21))
        self.node.channels["0-Sensor-2"]["unit"] = "F"
        with self.assertRaises(p.HTTPException):
            await p.run_experiment(1, p.BenchConfirmation(unloaded=True))
        self.assertFalse((await p.status())["runs"])

    async def test_while_and_stale(self):
        self.rule()
        self.node.report(p.esp.SensorState(key=2, state=21))
        rid = await self.begin()
        for value, expected in [(20, "OFF"), (19, "OFF"), (21, "ON")]:
            self.node.report(p.esp.SensorState(key=2, state=value))
            await asyncio.sleep(0.25)
            self.assertEqual(self.node.channels["0-Relay-1"]["value"], expected)
        self.node.last_sample["0-Sensor-2"] -= 4
        await asyncio.wait_for(p.sequence, 1)
        self.assertEqual(self.node.channels["0-Relay-1"]["value"], "OFF")
        self.assertIn("Aborted", "".join(p.export(rid)))

    async def test_early_advance(self):
        self.rule("advance")
        self.node.report(p.esp.SensorState(key=2, state=20))
        rid = await self.begin()
        self.node.report(p.esp.SensorState(key=2, state=21))
        await asyncio.wait_for(p.sequence, 1)
        self.assertIn("Limit met", "".join(p.export(rid)))
        self.assertEqual(self.node.channels["0-Relay-1"]["value"], "OFF")

    async def test_indicator(self):
        self.assertEqual(self.node.indicator_mode(), 1)
        self.switch_command(1, True)
        self.assertEqual(self.node.indicator_mode(), 3)
        self.switch_command(1, False)
        rid = await self.begin()
        self.assertEqual(self.node.indicator_mode(), 2)
        await p.stop(rid)
        self.assertEqual(self.node.indicator_mode(), 1)
        self.node.offline()
        self.assertEqual(self.node.indicator_mode(), 0)

    async def test_named_gestures(self):
        from types import SimpleNamespace

        self.node.discover([p.esp.SensorInfo(key=2, name="Received gesture and touch events")])
        for code in (1, 0x22, 0x22, 0x25, 0x26):
            self.node.gesture_log(
                SimpleNamespace(
                    message=f"\x1b[0;32m[I][gesture:051]: GPIO9 event 0x{code:02x}\x1b[0m".encode()
                )
            )
        self.node.gesture_log(SimpleNamespace(message=b"[I][other:051]: GPIO9 event 0x01"))
        self.assertEqual(
            [e["value"] for e in (await p.status())["gestures"]],
            ["Touch 5", "Touch 2", "Touch 2", "Right"],
        )
        self.assertIn("Gesture,GPIO9,Touch 2", "".join(p.export(None)))

    async def test_separate_gesture_events(self):
        self.node.discover(
            [
                p.esp.SwitchInfo(key=1, object_id="relay", name="Relay"),
                p.esp.SensorInfo(
                    key=2, name="Received gesture and touch events", unit_of_measurement="events/s"
                ),
                p.esp.EventInfo(
                    key=3, name="Gesture event", event_types=["Left", "Right", "Touch 1"]
                ),
            ]
        )
        self.switch_command(1, False)
        self.node.report(p.esp.SensorState(key=2, state=0))
        off = "Left"
        rule = p.GestureRule(
            mode="gesture",
            sensor="test/0-Sensor-2",
            unit="events/s",
            activate="Right",
            deactivate=off,
        )
        self.plan.steps[0].condition = rule

        def send(label):
            self.node.report(p.esp.Event(key=3, event_type=label))

        async def expect(value):
            await asyncio.sleep(0.12)
            self.assertEqual(self.node.channels["0-Relay-1"]["value"], value)

        send("Right")
        eid = (await p.save(self.plan))["id"]
        rid = (await p.run_experiment(eid, p.BenchConfirmation(unloaded=True)))["id"]
        await expect("OFF")
        send("Right")
        await expect("ON")
        send("Right")
        send("Touch 1")
        await expect("ON")
        send(off)
        await expect("OFF")
        send("Right")
        send(off)
        await expect("OFF")
        send("Right")
        await expect("ON")
        await p.stop(rid)
        await expect("OFF")
        self.assertEqual(
            [
                e["value"]
                for e in reversed((await p.status(rid))["events"])
                if e["kind"] == "Request"
            ],
            ["ON", "OFF", "ON", "OFF"],
        )
        rule.deactivate = "Right"
        with self.assertRaises(p.HTTPException):
            await p.save(self.plan)
        rule.deactivate = "Left"
        self.node.last_sample["0-Sensor-2"] -= 5
        with self.assertRaises(p.HTTPException):
            await p.run_experiment(eid, p.BenchConfirmation(unloaded=True))

    async def test_names_preserve_identity_and_history(self):
        async def rename(node, sensor):
            await p.rename_device(
                "test",
                p.devices.DisplayNames(
                    controller=node,
                    channels={"0-Sensor-2": sensor, "0-Relay-1": "Pump", "0-Input-3": "Contact A"},
                ),
            )

        await rename("Rig A", "Bath")
        p.db.close()
        p.db = p.database(p.DB)
        self.addCleanup(p.db.close)
        current = (await p.status())["nodes"][0]
        self.assertEqual(current["label"], "Rig A")
        relay = next(c for c in current["channels"] if c["kind"] == "Relay")
        self.assertEqual(
            (relay["name"], relay["label"], relay["uid"]), ("Relay", "Pump", "0-Relay-1")
        )
        rid = p.begin_run("Day", (await p.save(self.plan))["id"])
        self.node.report(p.esp.SensorState(key=2, state=21))
        p.finish(rid, "Completed")
        await rename("Rig B", "Room")
        self.assertEqual((await p.status())["nodes"][0]["label"], "Rig B")
        tracks = p.history(p.DB, rid, p.now(), 3)["tracks"]
        self.assertIn(("Rig A", "Bath"), [(t["node"], t["name"]) for t in tracks])
        self.assertIn("Display name,Temp,Bath", "".join(p.export(rid)))
        with self.assertRaises(p.HTTPException):
            await rename("Rig C", "Pump")
        await rename("", "")
        self.assertEqual((await p.status())["nodes"][0]["label"], "Test")
