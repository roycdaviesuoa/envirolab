# Envirolab

Envirolab is a local experiment editor and recorder for ESPHome controllers. Build a sequence once, run it on different occasions, and compare relay reports with sensor readings on a shared timeline. The portal uses the encrypted ESPHome API and stores data in SQLite. Each controller retains its own web page. Home Assistant is optional.

> **Unloaded bench use only.** Disconnect all loads, including gas valves. An ESPHome report cannot establish physical contact or valve position. Software Stop requests OFF, but a loss of power, connectivity or service can leave an output energised. Review the [bench limits and outstanding checks](PLAN.md) before using hardware.

## Start here

Use Python 3.12 on Linux. From the repository root, create the environment and install the pinned application dependencies.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

To try the software without equipment or credentials, see [Virtual bench tests](#virtual-bench-tests).

### Configure a controller

1. Copy `esphome/secrets.example.yaml` to `esphome/secrets.yaml` on a fresh checkout. Keep an existing secrets file if you already have one. Use `chmod 600 esphome/secrets.yaml`.
2. Replace the placeholders with the Wi-Fi credentials, a unique web password and the controller's API key. Use the key already provisioned on an existing node. For a new node, generate a key with `openssl rand -base64 32`.
3. Check the names, static addresses and key references in [nodes.json](portal/nodes.json). Set `bench_outputs` to an empty array for monitoring only. For additional nodes, use distinct names, IP addresses and keys. Numeric sensors and binary inputs are discovered automatically.
4. Connect the computer to the same network as the ESP32. The reference installation uses a USB Wi-Fi hotspot named Envirolab with a static host address of `10.42.77.1/24` and node address `10.42.77.11`. If that NetworkManager profile exists, start it with `nmcli connection up Envirolab`. A checkout does not create a hotspot.

The [example firmware](esphome/envirolab-01.yaml) targets an ESP32-C5-WROOM-1 with one active-high Gravity V4.0 relay on GPIO2. ESPHome warns about GPIO2 at startup. Verify the actual board and unloaded reset behaviour before use. Validate and compile without flashing using the [contributor commands](AGENTS.md). Never publish compiled firmware, which contains credentials.

### Start the portal

```sh
.venv/bin/uvicorn portal.app:app --host 127.0.0.1 --port 8765
```

Open the [dashboard](http://127.0.0.1:8765/), [Sequences](http://127.0.0.1:8765/sequences) or [Experiments](http://127.0.0.1:8765/experiments). The [device page](http://10.42.77.11/) uses the web credentials from the secrets file. Run one portal instance on a trusted computer. Other local users can access it.

For a checkout at `~/Development/envirolab`, the [systemd user service](portal/envirolab.service) can run the portal instead of the foreground command.

```sh
systemctl --user link "$PWD/portal/envirolab.service"
systemctl --user start envirolab
systemctl --user status envirolab
```

### Add a relay or sensor

Add a relay by including [the relay package](esphome/packages/relay.yaml) again under the existing `packages:` block in the controller YAML. Give it a distinct name, ID and unused output. For example, a second active-high relay could use the following entry.

```yaml
  relay_2: !include
    file: packages/relay.yaml
    vars:
      relay_id: relay_2
      relay_name: Relay 2
      relay_pin: GPIO4
      active_low: "false"
```

Add the switch object ID to that controller's `bench_outputs` list in [nodes.json](portal/nodes.json), for example `["relay_1", "relay_2"]`. Restart the idle portal after changing this list. Create a new sequence to include the new relay. Existing versions keep their original outputs.

For a sensor, add its ESPHome component and bus settings at the top level of the node YAML. This example uses an SHT31 on I²C. The portal discovers numeric sensors and binary inputs on reconnect without a `nodes.json` change.

```yaml
i2c:
  sda: GPIO5
  scl: GPIO6

sensor:
  - platform: sht3xd
    address: 0x44
    update_interval: 1s
    temperature:
      name: Air temperature
      force_update: true
    humidity:
      name: Relative humidity
      force_update: true
```

The example pins, address and polarity are illustrative. Check the board pinout, supply requirements and wiring first. Merge existing YAML sections instead of duplicating keys. Run the following commands from the project root. The final command replaces the device firmware. Verify the USB port, keep all outputs unloaded and finish active runs first.

```sh
.venv/bin/esphome config esphome/envirolab-01.yaml
.venv/bin/esphome compile esphome/envirolab-01.yaml
.venv/bin/esphome upload esphome/envirolab-01.yaml --device /dev/ttyACM0
```

## Sequences and experiments

A **sequence** is a reusable timing plan. Each **run** records one execution, the saved sequence version, start and end times, commands, device reports, sensor readings and outages.

1. In **Sequences**, choose **New sequence**, enter a name and choose **Minutes** (default) or **Seconds**. New drafts in minutes start with two one-minute steps. Switching units preserves timing. Enter a **Run length** and select **Apply length** to resize all holds proportionally. The editor rounds to whole seconds and reserves at least one second per step. Up to 100 holds may total 24 hours. Switching delays add to elapsed time.
2. Click a relay block to toggle it. Drag a divider to adjust neighbouring steps or move the cursor on the ruler and choose **Split step**. Use **Step settings** for exact durations. Sensor rows are read-only. Editing never sends relay commands.
3. Select **Save sequence** to store a version. **Download JSON** exports the sequence without credentials or measurements. Use **Open file** to reload it. Matching plans reuse a local version. Save new or edited plans before running. Missing original relays prevent execution.
4. In **Experiments**, choose a saved sequence and enter an optional run name. Check the read-only preview. With all loads physically disconnected and participating outputs reporting OFF, select **Start unloaded run**. This starts the run immediately. The playhead pauses during switching and follows confirmed holds. The server requests OFF before ON at each transition and requests OFF on completion or Stop. Closing the page leaves the sequence running. Verify outputs independently after an interruption.
5. Use **Recorded timeline** to select a run, inspect reports at the cursor, choose **Use for new run** or **Export CSV**. The unfiltered chart shows the last 15 minutes. The event table and CSV cover the full selection. Recording starts and ends automatically with each sequence run.

### Numeric sensor conditions

In **Step settings**, change **Timed** to one of two actions. Select a numeric sensor, **above** or **below**, and a limit in the displayed unit. Equality is false.

- **Relays on while** applies to all checked relays in the step. They follow the condition until the step ends. The preview marks these blocks **IF**. There is no deadband, so noisy readings near the limit can cause repeated switching.
- **End step when** advances as soon as the condition is true, including at entry. Otherwise the step runs for its configured duration and advances. The preview shows the maximum planned hold. The recorded timeline shows actual timing.

The portal checks the latest reading roughly every 200 ms between commands. Configure one report per second. Missing readings, a unit mismatch or readings over three seconds old block startup. During the affected step they abort the run and trigger OFF requests. Review condition changes and advances in the event table or CSV. Conditional sequences use version 2 JSON. Timed sequences retain version 1.

## Local files

Saving a sequence creates an importable JSON file in `data/sequences/`. Each run has a folder named with its ID and Auckland start date and time. For example,

```text
data/
  sequences/bench-pulse-1-second-v001.json
  experiments/2026-12-14/run-001-2026-12-14_10-02-29/
    metadata.json
    sequence.json
    readings.csv
```

The portal writes metadata and a copy of the sequence at the start. While the run is active, events go to SQLite. On completion, Stop or recovery after an interruption, the portal updates the metadata and writes the CSV in chronological order. Each row includes UTC `time` and Auckland `time_local` with milliseconds and offset. These are portal receipt times. The browser CSV download uses the same fields in newest-first order.

The files are generated copies. Use **Open file** to import an edited sequence. Missing files are rebuilt from SQLite at startup. Git ignores the entire `data/` directory.

The database lives at `portal/history.sqlite3`. Keep it backed up separately from Git. See [operations](docs/operations.md) for manual archiving, one-second sensor sampling and endurance checks.

## Virtual bench tests

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=. .venv/bin/python tests/day_history.py
PYTHONPATH=. .venv/bin/python tests/virtual_bench.py
```

The last command needs Google Chrome at `/usr/bin/google-chrome`, a C++ compiler and network access for the first native ESPHome build. It runs two virtual controllers and an isolated browser test with temporary data. The [CI workflow](.github/workflows/checks.yml) runs offline checks after installing dependencies.

## Optional Home Assistant

Run `sudo docker compose -f homeassistant/compose.yaml up -d`. Open [Home Assistant](http://127.0.0.1:8123/) locally. Under **Settings → Devices & services → Add integration**, choose **ESPHome**. Supply the node address, port 6053 and its API encryption key.

## Contributing

Read [AGENTS.md](AGENTS.md) for project structure, testing and pull requests. Keep secrets, private experiment exports, database files and raw bench records out of commits.
