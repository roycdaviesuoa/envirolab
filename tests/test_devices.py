import base64
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from portal import devices as d


class Devices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "esphome"
        repo = Path(__file__).resolve().parents[1]
        for folder in ["catalog", "packages"]:
            shutil.copytree(repo / "esphome" / folder, self.root / folder)
        (self.root.parent / "portal").mkdir()
        shutil.copy(repo / "portal/nodes.json", self.root.parent / "portal")
        shutil.copy(repo / "esphome/envirolab-01.json", self.root)
        shutil.copy(repo / "esphome/secrets.example.yaml", self.root / "secrets.yaml")
        self.board = d.Board.model_validate_json((self.root / "envirolab-01.json").read_bytes())

    def test_pin_checks(self):
        self.board.modules.append(d.Module(type="sht31", slot=1, pins=[9, 10]))
        with self.assertRaises(HTTPException):
            d.settings(self.root, self.board)
        self.board.modules[2].pins = [11, 12]
        d.settings(self.root, self.board)
        self.board.modules[0].pins = [6]
        with self.assertRaises(HTTPException):
            d.settings(self.root, self.board)
        self.board.modules[0].pins = [28]
        with self.assertRaises(HTTPException):
            d.settings(self.root, self.board)
        self.board.modules[0].type = "../other"
        with self.assertRaises(HTTPException):
            d.settings(self.root, self.board)

    async def test_prepare_and_verify(self):
        self.board.number = 2
        self.board.modules.append(d.Module(type="relay", slot=2, pins=[4]))
        rev = (await d.prepare(self.root, self.board))["revision"]
        cfg, key = d.connection(self.root, self.board)
        self.assertEqual(len(base64.b64decode(key)), 32)
        self.assertEqual(cfg["host"], "10.42.77.2")
        self.assertEqual(cfg["bench_outputs"], ["relay_1", "relay_2"])
        self.assertNotIn(key, json.dumps(d.configs(self.root)))
        self.assertFalse(list(self.root.glob("*.active.json")))
        await d.prepare(self.root, self.board)
        self.assertEqual(d.connection(self.root, self.board)[1], key)
        with patch.object(d.esp, "APIClient") as api:
            api.return_value = client = AsyncMock()
            client.device_info.return_value = SimpleNamespace(
                project_name="envirolab.bench", project_version="other"
            )
            with self.assertRaises(HTTPException):
                await d.verify(self.root, 2, rev)
            client.device_info.return_value.project_version = rev
            client.list_entities_services.return_value = ([], [])
            with self.assertRaises(HTTPException):
                await d.verify(self.root, 2, rev)
            client.list_entities_services.return_value = (
                [d.esp.SwitchInfo(object_id=n) for n in cfg["bench_outputs"]],
                [],
            )
            self.assertEqual(await d.verify(self.root, 2, rev), (self.board, cfg, key))
            client.switch_command.assert_not_called()
