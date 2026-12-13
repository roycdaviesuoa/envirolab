# Bench operations

Run commands from the repository root. See the [setup guide](installation.md) for installation.

## Acquisition and archiving

For future numeric sensors, set a one-second update interval and enable repeated reports for unchanged values where supported. Check the actual report cadence for each device. Binary inputs are recorded on changes. The portal marks missing numeric reports after three seconds, device disconnects and recorder restarts as gaps. Gap detection uses receipt time, so network buffering affects timestamps. No interpolation or backfill is applied.

Data is retained until manually archived. To archive the full database, run the following from the project root with a new destination filename. Keep the resulting file on backed-up storage. The online backup includes experiments, runs and events. CSV export alone omits saved experiment definitions.

```sh
umask 077
archive="envirolab-$(date +%Y%m%d-%H%M%S).sqlite3"
sqlite3 portal/history.sqlite3 ".backup '$archive'"
sqlite3 "$archive" 'PRAGMA integrity_check'
```

## Virtual bench verification

Install the development requirements from the README. Run `PYTHONPATH=. .venv/bin/python tests/virtual_bench.py` on the bench computer with Chrome and a C++ compiler. It builds two native ESPHome processes with fresh API keys on ports 16501 and 16502, opens an isolated portal on loopback port 18765, and exercises the browser against temporary data. It never loads the physical node configuration. See [the plan](../PLAN.md) for physical checks still outstanding.

For a storage and export check, run `PYTHONPATH=. .venv/bin/python tests/day_history.py`. It generates 86,400 synthetic samples in a temporary database, checks every page and exported timestamp, and verifies an archive copy. It does not communicate with devices.

## Real-time endurance check

The dashboard shows the most recently started acquisition test. Two encrypted native ESPHome processes publish simulated readings every second. The optional observer subscribes to Envirolab 01 without issuing commands. This checks API connectivity only. It cannot verify physical sensors or relay contacts.

Run one test at a time from the project root. The test uses the existing ESPHome installation, Chrome test dependencies described above and ports 16503 and 16504. For a short simulation use `PYTHONPATH=. .venv/bin/python tests/endurance.py --seconds 10`. For a day with the physical controller observed, run

```sh
systemd-run --user --unit=envirolab-endurance --working-directory="$PWD" \
  --setenv=PYTHONPATH=. --property=UMask=0077 --property=Nice=5 \
  "$PWD/.venv/bin/python" tests/endurance.py --observe-esp32
```

Keep the host awake, signed in and connected. Closing the browser is fine. The test does not disable sleep or resume automatically after a reboot. Check `systemctl --user status envirolab-endurance` or stop early with `systemctl --user stop envirolab-endurance`. A running report older than 20 seconds appears as **No recent update**.

Each test writes `status.json` and `reports.sqlite3` under a UTC-named directory in `portal/endurance/`. The initial connection and final shutdown are outside the measurement window. A pass requires an intact database, all observers online at completion, no recorded gaps and at least 98% of expected reports from each simulated stream with no arrival interval over three seconds. These are diagnostic thresholds for this test. Review the individual intervals and counts against the lab's one-second target. Record counts include initial connection samples in SQLite, while the dashboard starts counting at the measurement boundary.
