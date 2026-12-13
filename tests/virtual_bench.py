"""Integration check. Uses two native ESPHome processes, never the real bench."""

import asyncio
import base64
import csv
import io
import json
import os
import secrets
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from playwright.async_api import async_playwright

from portal import app as p

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".venv/sim"


def build(i):
    name = f"sim-{i}"
    folder = BUILD / ".esphome/build" / name
    config = BUILD / f"node{i}.yaml"
    template = Path(__file__).with_name("virtual-node.yaml.in").read_text()
    key = base64.b64encode(secrets.token_bytes(32)).decode()
    port = 16500 + i
    text = template.replace("NODE", str(i)).replace("KEY", key).replace("PORT", str(port))
    config.write_text(text)
    subprocess.run([sys.executable, "-m", "esphome", "compile", str(config)], check=True)
    cfg = dict(name=name, label=name, host="127.0.0.1", port=port, bench_outputs=["relay"])
    return p.Node(cfg, key), folder / ".pioenvs" / name / "program"


async def main():
    os.umask(0o077)
    BUILD.mkdir(exist_ok=True)
    devices = [build(i) for i in (1, 2)]
    p.PORT = 18765
    origin = f"http://127.0.0.1:{p.PORT}"
    procs = []
    with tempfile.TemporaryDirectory() as tmp:
        p.DB = Path(tmp) / "simulation.sqlite3"

        @asynccontextmanager
        async def simulation(app):
            p.db = p.database(p.DB)
            p.nodes = {n.name: n for n, _ in devices}
            tasks = [asyncio.create_task(n.watch()) for n in p.nodes.values()]
            try:
                yield
            finally:
                if p.progress:
                    await p.stop(p.progress["id"])
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                p.db.close()

        p.app.router.lifespan_context = simulation
        server = uvicorn.Server(
            uvicorn.Config(
                p.app, host="127.0.0.1", port=p.PORT, log_level="warning", access_log=False
            )
        )

        def launch(i):
            return subprocess.Popen(
                [devices[i][1]],
                cwd=tmp,
                env={**os.environ, "HOME": tmp},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        runner = None
        try:
            for i in range(2):
                procs.append(launch(i))
            await asyncio.sleep(0.5)
            assert all(proc.poll() is None for proc in procs)
            runner = asyncio.create_task(server.serve())
            while not server.started:
                if runner.done():
                    await runner
                await asyncio.sleep(0.05)
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(executable_path="/usr/bin/google-chrome")
                page = await browser.new_page()
                page.set_default_timeout(15000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                dialogs = []

                async def on_dialog(dialog):
                    dialogs.append(dialog.message)
                    await dialog.accept()

                page.on("dialog", on_dialog)
                await page.goto(origin + "/login")
                await page.select_option("#picker", "0")
                await page.click("#enter button")
                await page.wait_for_url(origin + "/")
                await page.goto(origin + "/sequences")
                await page.wait_for_function(
                    "document.querySelectorAll('.checks input').length===4"
                )
                await page.fill("#title", "Two-node alternating test")
                assert await page.input_value("#scale") == "60"
                await page.fill("#length", "10")
                await page.click("#resize")
                assert await page.locator(".step input[type=number]").first.input_value() == "5"
                assert "min" in await page.inner_text("#preview .ruler")
                await page.select_option("#scale", "1")
                assert await page.input_value("#length") == "600"
                await page.fill("#length", "4")
                await page.click("#resize")
                seconds = page.locator('.step input[type="number"]').first
                await seconds.fill("86399")
                await page.click("#save")
                assert "24 hours" in await page.inner_text("#warning")
                await seconds.fill("86398")
                assert "24h of 24h" in await page.inner_text("#duration")
                await seconds.fill("2")
                await page.click('#preview [data-step="0"][data-lane="0"]')
                assert (
                    await page.locator(".step")
                    .nth(0)
                    .locator("input[type=checkbox]")
                    .first.is_checked()
                )
                await page.locator(".step").nth(1).locator("input[type=checkbox]").last.check()
                await page.click("#save")
                await page.wait_for_selector("#download:enabled")
                async with page.expect_download() as download:
                    await page.click("#download")
                saved = Path(tmp) / "plan.json"
                await (await download.value).save_as(saved)
                assert json.loads(saved.read_text())["steps"][0]["seconds"] == 2
                await page.click("#new")
                await page.set_input_files("#file", saved)
                await page.wait_for_selector("#download:enabled")
                assert await page.input_value("#library") == "1"
                assert not list(p.db.execute("SELECT * FROM runs"))
                await page.reload()
                await page.select_option("#library", "1")
                assert not await page.locator("#play").is_visible()
                await page.click("#useSequence")
                assert not await page.locator("#unloaded").count()
                await page.wait_for_selector("#play:enabled")
                assert not await page.locator("#save").is_visible()
                assert not await page.locator("#runPreview button.clip").count()
                for iteration in (1, 2):
                    await page.fill("#runName", f"Repeat {iteration}")
                    await page.set_viewport_size(
                        {"width": 1280 if iteration == 1 else 390, "height": 950}
                    )
                    await page.evaluate("window.scrollTo(0,0)")
                    position = "() => document.querySelector('#runPreview .ruler').getBoundingClientRect().top + window.scrollY"
                    before = await page.evaluate(position)
                    await page.click("#play")
                    await page.wait_for_selector("#notice button")
                    during = await page.evaluate(position)
                    await page.wait_for_function("sample?.phase === 'Holding'")
                    frames = await page.evaluate("""async () => {
                      const values = []
                      for (let i = 0; i < 16; i++) {
                        await new Promise(requestAnimationFrame)
                        values.push(planned.t)
                      }
                      return values
                    }""")
                    assert len(set(frames)) > 8, frames
                    print("Frames", len(set(frames)), "Position", before, during, flush=True)
                    assert abs(before - during) < 1
                    await page.wait_for_function(
                        "document.querySelector('#notice').innerText.includes('Step 2')"
                    )
                    await page.wait_for_selector("#notice button", state="hidden")
                    after = await page.evaluate(position)
                    assert abs(before - after) < 1, (before, during, after)
                    assert (
                        p.db.execute("SELECT name FROM runs WHERE id=?", (iteration,)).fetchone()[0]
                        == f"Repeat {iteration}"
                    )
                    rows = list(p.events(p.db, iteration))
                    assert rows[0]["value"] == "Completed", dict(rows[0])
                    assert {r["node"] for r in rows if r["kind"] == "Sensor"} == {"sim-1", "sim-2"}
                    assert any(r["kind"] == "Input" and r["value"] == "ON" for r in rows)
                    assert [
                        (r["node"], r["value"]) for r in reversed(rows) if r["kind"] == "Relay"
                    ] == [("sim-1", "ON"), ("sim-1", "OFF"), ("sim-2", "ON"), ("sim-2", "OFF")]
                    await page.wait_for_function(
                        f"document.getElementById('filter').value==='{iteration}'"
                    )
                    await page.wait_for_selector("#recorded .strip svg path")
                    assert await page.locator("#recorded .readout").count() == 6
                    assert (
                        p.db.execute(
                            "SELECT experiment FROM run_experiments WHERE run=?", (iteration,)
                        ).fetchone()[0]
                        == 1
                    )
                    print("Completed repeat", iteration, len(rows), "events", flush=True)
                await page.click("#play")
                await page.wait_for_selector("#notice button")
                await page.click("#notice button")
                await page.wait_for_selector("#notice button", state="hidden")
                assert next(p.events(p.db, 3))["value"] == "Stopped"
                await page.goto(origin + "/sequences")
                await page.select_option("#library", "1")
                await page.select_option('[aria-label="Step 1 action"]', "while")
                await page.select_option('[aria-label="Step 1 sensor"]', index=1)
                await page.fill('[aria-label="Step 1 limit"]', "18")
                await page.select_option('[aria-label="Step 2 action"]', "advance")
                await page.select_option('[aria-label="Step 2 comparison"]', "below")
                await page.fill('[aria-label="Step 2 limit"]', "25")
                await page.click("#save")
                await page.wait_for_selector("#download:enabled")
                async with page.expect_download() as download:
                    await page.click("#download")
                await (await download.value).save_as(saved)
                assert json.loads(saved.read_text())["format"].endswith("v2")
                await page.click("#new")
                await page.set_input_files("#file", saved)
                await page.wait_for_selector("#download:enabled")
                assert await page.input_value("#library") == "2"
                await page.click("#useSequence")
                await page.wait_for_selector("#play:enabled")
                assert "below 25" in await page.inner_text("#rules")
                await page.click("#play")
                await page.wait_for_selector("#notice button")
                await page.wait_for_selector("#notice button", state="hidden")
                rows = list(p.events(p.db, 4))
                assert rows[0]["value"] == "Completed"
                assert any(r["kind"] == "Advance" and r["value"] == "Limit met" for r in rows)
                assert [
                    r["node"] for r in rows if r["kind"] == "Request" and r["value"] == "ON"
                ] == ["sim-1"]
                print("Conditional sequence passed", flush=True)
                await page.goto(origin)
                await page.wait_for_selector("#devices .connection")
                assert not await page.locator("#start").count()
                assert not await page.locator("#recorded").is_visible()
                await page.wait_for_function(
                    "document.querySelector('#devices').innerText.includes('°C')"
                )
                await page.click("#past summary")
                procs[0].terminate()
                procs[0].wait(5)
                await page.wait_for_selector("#devices article:first-child button:disabled")
                assert await page.locator("#devices article:last-child button").is_enabled()
                procs[0] = launch(0)
                await page.wait_for_selector("#devices article:first-child button:enabled")
                assert {"Gap", "Resume"} <= {
                    r["kind"] for r in p.events(p.db, None) if r["node"] == "sim-1"
                }
                await page.select_option("#filter", "1")
                await page.wait_for_function(
                    "document.querySelector('#csv').href.endsWith('run=1')"
                )
                resp = await page.request.get(origin + "/events.csv?run=1")
                exported = list(csv.DictReader(io.StringIO(await resp.text())))
                assert len(exported) == len(list(p.events(p.db, 1))) and all(
                    r["run"] == "1" for r in exported
                )
                assert "+0.000 s" in await page.inner_text(
                    "#events"
                ) or "+0.00" in await page.inner_text("#events")
                assert not errors, errors
                assert not dialogs, dialogs
                print("Passed Stop, disconnect, disabled controls, reconnect, gap and CSV checks")
                await page.click("#logout")
                await page.click("#switchPage")
                for name in ["Ana", "Ben"]:
                    await page.fill("#personName", name)
                    await page.click("#addPerson button")
                    await page.wait_for_selector("#roster b:text('" + name + "')")
                await page.click("#switchPage")
                await page.select_option("#picker", label="Ana")
                await page.click("#enter button")
                await page.click('a[href="/sequences"]')
                await page.wait_for_selector("#steps .step")
                assert await page.locator("#library option").count() == 1
                await page.fill("#title", "Student sequence")
                await page.select_option("#scale", "1")
                await page.fill("#length", "4")
                await page.click("#resize")
                await page.select_option('[aria-label="Step 1 averaging interval"]', "10")
                await page.click("#save")
                await page.wait_for_selector("#download:enabled")
                await page.click("#useSequence")
                await page.fill("#studyName", "Cooling")
                await page.fill("#description", "Measure temperature")
                await page.click("#storeStudy")
                await page.wait_for_selector("#play:enabled")
                await page.click("#play")
                await page.wait_for_selector("#notice button")
                await page.wait_for_selector("#notice button", state="hidden")
                await page.wait_for_selector("#events :text('Partial')")
                await page.evaluate("window.showSaveFilePicker=undefined")
                async with page.expect_download() as export:
                    await page.click("#backup")
                copy = Path(tmp) / "saved.envirolab"
                await (await export.value).save_as(copy)
                await page.click("#logout")
                await page.select_option("#picker", label="Ben")
                await page.click("#enter button")
                await page.click('a[href="/experiments"]')
                await page.wait_for_selector("#studyForm")
                assert await page.locator("#selectedPlan option").count() == 1
                assert not await page.is_visible("#history")
                await page.click("#logout")
                await page.set_input_files("#backupFile", copy)
                await page.wait_for_selector("#message:text('0 items added')")
                await page.click("#enter button")
                await page.click('a[href="/experiments"]')
                await page.wait_for_selector("#studyNote:text('Measure temperature')")
                await page.wait_for_selector("#events :text('Partial')")
                assert not errors, errors
                print(
                    "Passed login, named experiment, averaging, backup, second student and restore",
                    flush=True,
                )
                await browser.close()
        finally:
            if runner:
                server.should_exit = True
                await runner
            for proc in procs:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(5)


if __name__ == "__main__":
    asyncio.run(main())
