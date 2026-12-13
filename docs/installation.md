[Envirolab](../README.md) · [All guides](../README.md#guides)

# Install Envirolab on a local computer

Use Python 3.12 on Linux. Clone the project, create a virtual environment and install the pinned application dependencies.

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
4. Connect the computer to the same network as the ESP32. The reference installation uses a USB Wi-Fi hotspot named Envirolab with a static host address of `10.42.77.1/24` and node address `10.42.77.11`. If that NetworkManager profile exists, start it with `nmcli connection up Envirolab`. A checkout does not create a hotspot.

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
