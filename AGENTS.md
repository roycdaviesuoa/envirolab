# Repository Guidelines

## Project Structure

Each ESP32 has a file under `esphome/`, starting with `envirolab-01.yaml`. Keep board type, IP address and pin assignments there. Share network and web settings through `packages/common.yaml`. Include `packages/relay.yaml` once per output with a unique ID. Keep future sensor definitions separate from relay logic.

`homeassistant/compose.yaml` defines the Home Assistant service. Git ignores its runtime data, the Python environment, ESPHome build products and local credentials. Use `esphome/secrets.example.yaml` as the key list for `esphome/secrets.yaml`. Never commit real credentials.

## Development Commands

Run commands from the project root.

- `source .venv/bin/activate` selects the project’s ESPHome installation.
- `esphome config esphome/envirolab-01.yaml` validates the merged configuration.
- `esphome compile esphome/envirolab-01.yaml` builds firmware without flashing.
- `docker compose -f homeassistant/compose.yaml up -d` starts Home Assistant in the background.

## Coding Style

Indent YAML with two spaces. Use numbered node names such as `envirolab-02`, lowercase IDs such as `relay_1`, and explicit GPIO names. Document trigger polarity beside each pin assignment. Give each node a distinct address and API key.

## Testing and Hardware Safety

Validate and compile each affected node. With all loads disconnected, check cold boot, reset, Wi-Fi reconnection and switching from both interfaces. Verify physical contact operation separately from the reported switch state.

Keep gas valves disconnected during bench testing. A command timestamp cannot confirm valve position. Record independent feedback and sensor readings separately when adding history.

## Commits and Pull Requests

This repository has no commit history yet. Use short imperative subjects such as `Add second relay to Envirolab 01`. Describe affected nodes, link related issues and report compilation and bench results separately. Flag any untested wiring changes.
