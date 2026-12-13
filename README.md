# Envirolab

[![Bench checks](https://github.com/roycdaviesuoa/envirolab/actions/workflows/checks.yml/badge.svg)](https://github.com/roycdaviesuoa/envirolab/actions/workflows/checks.yml) · [MIT licence](LICENSE) · [Contributing](CONTRIBUTING.md)

Envirolab lets students and technicians run repeatable, unloaded bench experiments with ESPHome controllers. Arrange relay states on a timeline, set a sampling interval for each step and compare sensor readings with the reported relay changes. Each student can save their own work and take it away on a USB drive.

![Envirolab recorded timeline with two relay tracks, temperature and humidity traces, and a shared time cursor](docs/images/timeline.png)

*Example from a simulated five-minute run. At the three-minute cursor, Station A reports OFF and Station B reports ON.*

> **Unloaded bench use only.** Keep all loads, including gas valves, physically disconnected. A relay report cannot confirm contact or valve position. Stop requests OFF, but a connection failure can prevent that request from reaching a controller. See [bench limits and outstanding checks](PLAN.md).

## Start here

- **Using a lab computer?** Open [the local login page](http://127.0.0.1:8765/login) on that computer and follow [Your first session](docs/first-session.md).
- **Setting up a new bench?** Follow [Installation](docs/installation.md) for the Python environment, local network and credentials. Then [connect a controller](docs/devices.md).
- **Exploring without hardware?** Run the [virtual bench tests](docs/installation.md#virtual-bench-tests). The browser test uses two simulated ESPHome controllers and a temporary database.

## Prerequisites for a physical bench

![An ESP32 on an expansion board between two sensors on the left and two unloaded relays on the right](docs/images/firebeetle-bench-overhead.png)

*AI-generated illustration based on DFRobot photos of the [FireBeetle 2 ESP32-C5](https://www.dfrobot.com/product-2976.html), [IO expansion kit](https://www.dfrobot.com/product-2977.html) and [Gravity relay](https://www.dfrobot.com/product-64.html). Pin labels, wire colours and connections are illustrative only. For actual connections, follow the [wiring guide](docs/devices.md#choose-the-wiring).*

- A Linux computer with Python 3.12, `venv`, Git and a modern browser. Allow internet access for installation and the first firmware build.
- A FireBeetle 2 ESP32-C5 on the IO Expansion Board V1.0, a USB-C data cable, and the [modules](docs/devices.md#choose-the-wiring) for your experiment. The current sequence editor requires at least one configured bench relay. Keep its outputs disconnected.
- A Wi-Fi hotspot for the ESP32s. **For simultaneous Wi-Fi internet access on the reference setup, add a USB Wi-Fi adapter that supports Linux access point (AP) mode.** The built-in Wi-Fi stays on the internet connection. With wired internet, one AP-capable Wi-Fi adapter is sufficient.

The portal runs locally without internet once configured. Home Assistant and Docker are optional. See the [setup checklist](docs/installation.md#prerequisites) for network checks, software and simulation requirements.

## How the pieces fit

| You create | Example | What is saved |
| --- | --- | --- |
| **Sequence** | Alternating stations | A versioned plan with steps, relay choices, conditions and averaging intervals |
| **Experiment** | Two-station comparison | A description and a link to one saved sequence version |
| **Run** | Morning trial | One execution with timestamps, commands, reports, measurements and gaps |

A single experiment can have many runs. Changing the sequence creates a new version, so you can still repeat the original experiment.

![The local dashboard displaying simulated readings from two stations](docs/images/dashboard.png)

## Guides

The screenshots use fictional names and simulated data. The student walkthrough follows the same two stations from setup to CSV export.

| Guide | What you’ll learn |
| --- | --- |
| [Your first session](docs/first-session.md) | Choose a workspace, check the live dashboard and hand over the bench |
| [Build a sequence](docs/sequences.md) | Edit relay blocks, set durations and save a reusable plan |
| [Sensor and gesture conditions](docs/conditions.md) | Use thresholds, advance early or choose separate ON and OFF gestures |
| [Run an experiment](docs/runs.md) | Describe the setup, follow progress, stop and repeat a run |
| [Measurements and backups](docs/data.md) | Read the timeline, interpret averages, export CSV and restore a workspace |
| [Installation](docs/installation.md) | Install locally, run the simulation and optionally connect Home Assistant |
| [Controllers and modules](docs/devices.md) | Use the C5 expansion board, name channels and verify firmware |
| [Bench operations](docs/operations.md) | Archive the database and check sampling over longer periods |

## How it runs

A local FastAPI server on the bench computer serves the browser interface at `127.0.0.1:8765`, runs the sequence clock and stores records in SQLite. It communicates directly with each ESP32 over the encrypted ESPHome API. Each controller retains its own device page. Home Assistant is optional.

The reference hardware is a FireBeetle 2 ESP32-C5 with its IO expansion board. The [module catalogue](esphome/catalog/) includes a Gravity relay, RGB indicator, gesture and touch sensor, and an SHT31 profile. The SHT31 configuration has been compiled. Physical testing is pending.

The computer must stay awake and connected during a run. Times are stored in UTC and displayed in Auckland time. Workspace names organise records on a trusted machine. Anyone with access to the portal can select another person's name or open Admin.

## Contributing

See [Contributing](CONTRIBUTING.md) for tests and pull requests, [Security and privacy](SECURITY.md) for reporting concerns and [the implementation plan](PLAN.md) for validation limits. Keep credentials, generated firmware and student records out of public issues and commits.
