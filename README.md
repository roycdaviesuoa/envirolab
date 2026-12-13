# Envirolab

[![Bench checks](https://github.com/roycdaviesuoa/envirolab/actions/workflows/checks.yml/badge.svg)](https://github.com/roycdaviesuoa/envirolab/actions/workflows/checks.yml) · [MIT licence](LICENSE) · [Contributing](CONTRIBUTING.md)

Envirolab is a local experiment editor and recorder for ESPHome controllers. Build a sequence once, run it on different occasions, and compare relay reports with sensor readings on a shared timeline. The portal uses the encrypted ESPHome API and stores data in SQLite. Each controller retains its own web page. Home Assistant is optional.

> **Unloaded bench use only.** Disconnect all loads, including gas valves. An ESPHome report cannot establish physical contact or valve position. Software Stop requests OFF, but a loss of power, connectivity or service can leave an output energised. Review the [bench limits and outstanding checks](PLAN.md) before using hardware.

## What you can do

- Assign sensors, relays and indicators to FireBeetle 2 ESP32-C5 boards in [Admin](#admin-device-setup).
- Design timed sequences and sensor conditions, then repeat a named experiment across multiple runs.
- Compare live and recorded readings, export timestamped CSV files and take a personal workspace backup to another computer.

## Start here

Use Python 3.12 on Linux. Clone the project, create a virtual environment and install the pinned application dependencies.

```sh
git clone https://github.com/roycdaviesuoa/envirolab.git
cd envirolab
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

### Admin device setup

Open [Admin → Devices](http://127.0.0.1:8765/admin#devices). All managed controllers use the [FireBeetle 2 ESP32-C5 IO expansion board](https://wiki.dfrobot.com/dfr1236). The [catalog](esphome/catalog/) contains one JSON file per board or module. Each module uses an approved ESPHome package. Administrator access is a separate page on the trusted local machine and has no password.

Under **Display names**, enter a controller name and names for its discovered sensors, binary inputs and relays. Select **Save names**. Clear a field to restore its default. These local labels appear for all experimenters without flashing the ESP32. The native ESPHome page and sequence identifiers stay unchanged. New runs include display name events in their history, CSV and backup so earlier recordings retain their original labels.

1. Select an existing controller or **Add ESP32**. New controllers 02–09 use addresses 10.42.77.2–9 outside this hotspot’s current DHCP pool. Check for other static assignments first. Controller 01 retains 10.42.77.11. Reserve this existing address if adding DHCP clients.
2. Add modules from the list and choose the matching printed IO labels. Separate the gesture module on UART 11/12 from I²C 9/10 when both are needed. The three I²C sockets share one bus. Check voltage, pin assignments and boot behaviour on the actual hardware. Verify the relay number against the wiring after changes before reusing sequences.
3. **Validate and save settings** runs ESPHome configuration validation. It creates local `esphome/managed-NN.json` and `.yaml` files. A new board receives a unique `.key`. Back up these files securely with the original secrets. Student backups exclude hardware settings and keys.
4. With the bench idle and loads disconnected, connect the correct USB board. Refresh the port list, verify its serial number and run the displayed command from the repository root. This compiles and replaces the firmware. The USB port number can change after unplugging a board.
5. Choose **Verify and connect** after the board joins the hotspot. The portal checks its encrypted identity, configuration revision and relay list before activating the saved settings. The `.active.json` file preserves the verified choice across restarts. Verify live sensor reports and unplugged outputs independently. Use **Refresh LED** to restore an idle status pixel after reseating a board.

The following manual instructions cover unmanaged controllers. Keep managed names and addresses out of additional entries in `portal/nodes.json`.

### Add a relay or sensor manually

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

## Shared student bench

Open [Login](http://127.0.0.1:8765/login) and choose a name. [Admin](http://127.0.0.1:8765/admin) can add, rename, remove or restore people. Removal hides the name and preserves the data. Names separate work by convention. Anyone at this computer can choose any profile. **Shared bench** contains the original sequences and runs and supports quick runs.

Saved work lives on this computer. After the last run, save any drafts and select **Back up my work…**. Choose a USB drive or a folder outside the application. Browsers without a save picker use Downloads. Check the file before selecting **Log out** and removing the drive.

Use **Restore backup…** on Login to open an `.envirolab` file. It contains the profile, sequence versions, experiment descriptions and finished runs with timestamped events. Restore checks the file and adds missing records without starting a run. Repeated restores skip existing items. Distinct profiles with matching names get separate entries. Restore a removed profile through Admin first.

## Sequences and experiments

A **sequence** is a reusable timing plan. A named **experiment** pairs a description with one saved sequence version. Each **run** records one execution, the saved sequence version, start and end times, commands, device reports, sensor readings and outages.

1. In **Sequences**, choose **New sequence**, enter a name and choose **Minutes** (default) or **Seconds**. New drafts in minutes start with two one-minute steps. Switching units preserves timing. Enter a **Run length** and select **Apply length** to resize all holds proportionally. The editor rounds to whole seconds and reserves at least one second per step. Up to 100 holds may total 24 hours. Switching delays add to elapsed time.
2. Click a relay block to toggle it. Drag a divider to adjust neighbouring steps or move the cursor on the ruler and choose **Split step**. Use **Step settings** for exact durations. Sensor rows are read-only. Editing never sends relay commands.
3. Select **Save sequence** to store a version. **Download JSON** exports the sequence without credentials or measurements. Use **Open file** to reload it. Matching plans reuse a local version. Save new or edited plans before running. Missing original relays prevent execution.
4. In **Experiments**, select **New experiment**, enter a name and description, choose a saved sequence and select **Save experiment**. For repeat runs, select the existing experiment. Enter an optional run name. Check the read-only preview. With all loads physically disconnected and participating outputs reporting OFF, select **Start unloaded run**. This starts the run immediately. The playhead pauses during switching and follows confirmed holds. The server requests OFF before ON at each transition and requests OFF on completion or Stop. Closing the page leaves the sequence running. Verify outputs independently after an interruption.
5. Use **Recorded timeline** to select a run, inspect reports at the cursor, choose **Use for new run** or **Export CSV**. The Shared bench overview shows the last 15 minutes of shared activity. The event table and CSV cover the full selection. Recording starts and ends automatically with each sequence run.

### Recording intervals

In **Step settings**, set **Average every** separately for each hold. One second is the default. For a one-minute interval, the portal stores one arithmetic mean of the numeric reports received during that minute. Individual readings inside the interval stay in memory only. Relay and binary changes keep their own timestamps. Conditions use live values.

Windows start when switching completes. A step ending early or Stop closes the current window. CSV fields include the number of valid readings (`samples`), duration (`window_s`) and `quality`. Partial means a short window. Missing flags invalid or fewer than expected reports at one per second. Empty windows show Unknown. A crash can lose the unfinished interval. Averages are timestamped when saved.

### Numeric sensor conditions

In **Step settings**, change **Timed** to one of two actions. Select a numeric sensor, **above** or **below**, and a limit in the displayed unit. Equality is false.

- **Relays on while** applies to all checked relays in the step. They follow the condition until the step ends. The preview marks these blocks **IF**. There is no deadband, so noisy readings near the limit can cause repeated switching.
- **End step when** advances as soon as the condition is true, including at entry. Otherwise the step runs for its configured duration and advances. The preview shows the maximum planned hold. The recorded timeline shows actual timing.

The portal checks the latest reading roughly every 200 ms between commands. Configure one report per second. Missing readings, a unit mismatch or readings over three seconds old block startup. During the affected step they abort the run and trigger OFF requests. Review condition changes and advances in the event table or CSV. Sequences with explicit intervals use version 3 JSON. Earlier files still load with one-second averaging.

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

The portal writes metadata and a copy of the sequence at the start. While the run is active, events go to SQLite. On completion, Stop or recovery after an interruption, the portal updates the metadata and writes the CSV in chronological order. Each row includes UTC `time` and Auckland `time_local` with milliseconds and offset. Raw events use portal receipt times. The browser CSV download uses the same fields in newest-first order.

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

See [Contributing](CONTRIBUTING.md) for checks and pull requests. Read [Security and privacy](SECURITY.md) before sharing a report. Keep secrets, private experiment exports, database files and raw bench records out of commits.

## Bench indicator

The [Gravity DFR0605](https://wiki.dfrobot.com/dfr0605/) on GPIO6 uses a single internal WS2812 pixel. The portal sends an [ESPHome user-defined action](https://esphome.io/components/api/) over the encrypted connection. Status changes never command the relay.

| Colour | Meaning |
| --- | --- |
| Green | Idle, relay reports OFF |
| Blue | Experiment running, including steps with all relays OFF |
| Violet | Relay reports ON while idle |
| Amber | Starting, missing relay state or no portal update for four seconds |

The light is an activity indicator. It cannot confirm physical contact position.

## Temporary gesture input

Envirolab 01 uses the GPIO9 / GPIO10 connector as a receive-only serial input for the [Gravity Gesture & Touch sensor](https://wiki.dfrobot.com/sen0285/). The test build listens at 9600 8N1 on both pins. Valid messages were observed on GPIO9. The [frame decoder](esphome/packages/gesture.h) checks the header, event code, complement and trailer against the [DFRobot protocol](https://github.com/DFRobot/DFRobot_Gesture_Touch).

- **Gestures and touches** on the dashboard shows the six latest named events, newest first. During a run the portal also includes these in the event table, CSV and backup. Names come from native ESPHome events. Earlier firmware can still report names through its gesture log for display only. Older counts cannot be decoded retrospectively.
- **Gesture or touch** stays ON for half a second after each valid message.
- **Received gesture and touch events** reports the number of valid messages each second. A movement can generate multiple messages. Zero indicates no messages received and cannot distinguish inactivity from a disconnected sensor.
- Choose **Average every** in Step settings to record the mean event rate over longer intervals. A rule can use the live rate, for example above 0 events/s on an unloaded bench.

To try a condition without energising a relay, leave all relay boxes clear in both steps. In **Sequences → Step settings**, change **Timed** on step 1 to **End step when**, choose **Received gesture and touch events**, set **above** and enter **0**. Save the sequence. In **Experiments**, save an experiment using this version and start an unloaded run. Swipe during step 1. The next nonzero one-second report advances to step 2. Without a gesture, the step ends at its normal time. The condition matches any valid gesture or touch, regardless of its name.

### Separate ON and OFF gestures

In **Sequences → Step settings**, check the relays to control and choose **Gesture ON/OFF**. Select a controller and two different events, for example **Right** for ON and **Left** for OFF. Save this sequence version and use it in a new experiment. These sequences use version 4 JSON.

Each step arms after the checked relays report OFF. A matching event sets their state until the opposite event or the step boundary. Other gestures are ignored. If both events arrive before the next check, the latest wins. Earlier events and old recordings cannot activate a new step. The maximum duration is the step length. Stop requests OFF. A missing event message can leave the relay on until timeout. The one-second count verifies that the controller is reporting, but cannot verify that the serial sensor is still connected. Keep all outputs unloaded.

This signal does not measure oxygen. Remove the gesture package and disconnect the serial sensor before reusing these pins for an I²C device. Verify the new device, wiring, units and calibration independently. Existing sensor rules require their original channel and units.

Run the decoder check with `g++ -std=c++17 tests/gesture.cpp -o .venv/test-gesture && .venv/test-gesture`.
