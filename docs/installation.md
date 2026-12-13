[Envirolab](../README.md) · [All guides](../README.md#guides)

# Install Envirolab on a local computer

## Prerequisites

For a student using an already configured bench, start with [Your first session](first-session.md). The following checklist is for the person setting up a computer.

| Purpose | What to have ready |
| --- | --- |
| Run the portal | Linux, Python 3.12 with `venv`, `pip` and SQLite support, a modern browser, and local storage for recordings. Keep the computer awake during experiments. |
| Install the software | Git for cloning, internet access to download packages and the first ESPHome build tools, and OpenSSL if using the key generation command below. The project installs ESPHome, FastAPI, Uvicorn and the ESPHome API client in the virtual environment. |
| Connect a controller | FireBeetle 2 ESP32-C5 with IO Expansion Board V1.0, USB-C **data** cable, a free USB port and permission to access the serial device. |
| Run a sequence | At least one configured bench relay reporting OFF. Keep its load terminals disconnected. The reference relay is the Gravity V4.0. Sensors and the RGB indicator are optional. |
| Host the reference network | NetworkManager with `nmcli` and a Wi-Fi adapter whose Linux driver supports access point (AP) mode. See the connection options below. |
| Optional software | Docker Compose for Home Assistant, systemd for automatic portal startup, or a USB drive for portable backups. No separate database server is required. |
| Simulate without hardware | Use the [virtual bench tests](#virtual-bench-tests) with development dependencies, Google Chrome and a C++ compiler. No controller, hotspot or lab credentials are needed. |

## Choose the network connections

The ESP32s and the computer need to reach each other locally. Internet access is optional during normal runs. On the reference computer the built-in adapter connects to the internet while a second USB Wi-Fi adapter hosts the Envirolab network.

| Internet connection | Adapter hosting the ESP32 hotspot |
| --- | --- |
| Built-in Wi-Fi | Add a separate USB Wi-Fi adapter with Linux AP support. Allow a USB port for the adapter as well as one for programming a controller. |
| Ethernet | Use the built-in Wi-Fi adapter if it supports AP mode. |
| Offline after setup | One AP-capable Wi-Fi adapter is enough. |

Check Linux support before relying on a particular dongle. List the adapters, then replace `wlan1` with the intended hotspot interface in the second command.

```sh
nmcli device status
nmcli -f WIFI-PROPERTIES.AP device show wlan1
```

Look for `WIFI-PROPERTIES.AP: yes`. Create the hotspot profile on that adapter in NetworkManager, with the SSID and password you will enter in `esphome/secrets.yaml`. The reference configuration expects the hotspot host at `10.42.77.1/24`. Keep the board addresses outside the DHCP pool or reserve them. Controller 01 uses `10.42.77.11` and managed controllers 02–09 use `10.42.77.2` through `10.42.77.9`. Check for overlapping networks before adopting these settings. Cloning this repository does not configure the computer’s network.

## Install the software

Clone the project, create a virtual environment and install the pinned application dependencies.

```sh
git clone https://github.com/roycdaviesuoa/envirolab.git
cd envirolab
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

To try the software without equipment or credentials, see [Virtual bench tests](#virtual-bench-tests).

## Configure a controller

1. Copy `esphome/secrets.example.yaml` to `esphome/secrets.yaml` on a fresh checkout. Keep an existing secrets file if you already have one. Use `chmod 600 esphome/secrets.yaml`.
2. Replace the placeholders with the Wi-Fi credentials, a unique web password and the controller's API key. Use the key already provisioned on an existing node. For a new node, generate a key with `openssl rand -base64 32`.
3. Check the names, static addresses and key references in [nodes.json](../portal/nodes.json). Set `bench_outputs` to an empty array for monitoring only. For additional nodes, use distinct names, IP addresses and keys. Numeric sensors and binary inputs are discovered automatically.
4. Start the hotspot. If you named the NetworkManager profile `Envirolab`, use `nmcli connection up Envirolab`. Check that the intended adapter hosts the hotspot and that your normal internet connection still works if needed.

If you are setting up the first board, start the portal after creating the secrets file. It can show an offline controller until firmware is installed. Follow [Admin device setup](devices.md) to select the modules actually wired to this board, generate firmware and verify it over the hotspot.

The [example firmware](../esphome/envirolab-01.yaml) targets an ESP32-C5-WROOM-1 with one active-high Gravity V4.0 relay on GPIO2. ESPHome warns about GPIO2 at startup. Verify the actual board and unloaded reset behaviour before use. Validate and compile without flashing using the [contributor commands](../AGENTS.md). Never publish compiled firmware, which contains credentials.

## Start the portal

```sh
.venv/bin/uvicorn portal.app:app --host 127.0.0.1 --port 8765
```

Open the [dashboard](http://127.0.0.1:8765/), [Sequences](http://127.0.0.1:8765/sequences) or [Experiments](http://127.0.0.1:8765/experiments). The [device page](http://10.42.77.11/) uses the web credentials from the secrets file. Run one portal instance on a trusted computer. Other local users can access it.

If the dashboard is empty, first check that the portal is running and the controller is on the same network. A useful read-only check is `curl -fsS http://127.0.0.1:8765/activity`. An idle portal returns `{"progress":null}`. Controller reachability and matching API keys are separate checks.

For a checkout at `~/Development/envirolab`, the [systemd user service](../portal/envirolab.service) can run the portal instead of the foreground command.

```sh
systemctl --user link "$PWD/portal/envirolab.service"
systemctl --user start envirolab
systemctl --user status envirolab
```

## Virtual bench tests

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=. .venv/bin/python tests/day_history.py
PYTHONPATH=. .venv/bin/python tests/virtual_bench.py
```

The last command launches an automated test, then closes the browser and temporary portal. It needs Google Chrome at `/usr/bin/google-chrome`, a C++ compiler and network access for the first native ESPHome build. It runs two virtual controllers and an isolated browser test with temporary data. The [CI workflow](../.github/workflows/checks.yml) runs offline checks after installing dependencies.

## Optional Home Assistant

Run `sudo docker compose -f homeassistant/compose.yaml up -d`. Open [Home Assistant](http://127.0.0.1:8123/) locally. Under **Settings → Devices & services → Add integration**, choose **ESPHome**. Supply the node address, port 6053 and its API encryption key.

Continue to [Connect a controller](devices.md) or [Your first session](first-session.md).
