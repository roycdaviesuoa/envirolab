[Envirolab](../README.md) · [All guides](../README.md#guides)

# Connect a FireBeetle controller

Open [Admin → Devices](http://127.0.0.1:8765/admin#devices). All managed controllers use the [FireBeetle 2 ESP32-C5 IO expansion board](https://wiki.dfrobot.com/dfr1236). The [catalog](../esphome/catalog/) contains one JSON file per board or module. Each module uses an approved ESPHome package. Administrator access is a separate page on the trusted local machine and has no password.

![Controller settings showing Relay 1 on IO2, an indicator on IO6 and gesture input on IO9 and IO10](images/devices.png)

## Choose the wiring

The screenshot shows the original gesture bench. The student walkthrough uses a different example with two stations and SHT31 sensors. Connect only the modules selected for the particular controller.

| Module | Connector | What the portal receives |
| --- | --- | --- |
| Gravity Relay V4.0 | One available IO header | A reported switch state and manual bench controls |
| Gravity DFR0605 RGB LED | One available IO header | A local indication of portal activity |
| Gravity Gesture & Touch | Serial on 9/D and 10/C, or 11/T and 12/R | Named events, a short binary pulse and an event rate |
| SHT31 | I²C on 9/D and 10/C | Temperature and relative humidity at address `0x44` |

IO9 and IO10 cannot carry both modules at once. To use the SHT31 and gesture input together, wire the serial module to the separate UART connector and update its selection. This combination has passed compilation. Physical validation is still needed.

## Name controllers and channels

Under **Display names**, enter a controller name and names for its discovered sensors, binary inputs and relays. Select **Save names**. Clear a field to restore its default. These local labels appear for all experimenters without flashing the ESP32. The native ESPHome page and sequence identifiers stay unchanged. New runs include display name events in their history, CSV and backup so earlier recordings retain their original labels.

![Display names for Station A, its test relay and two gesture channels](images/names.png)

## Prepare and register a board

1. Select an existing controller or **Add ESP32**. New controllers 02–09 use addresses 10.42.77.2–9 outside this hotspot’s current DHCP pool. Check for other static assignments first. Controller 01 retains 10.42.77.11. Reserve this existing address if adding DHCP clients.
2. Add modules from the list and choose the matching printed IO labels. Separate the gesture module on UART 11/12 from I²C 9/10 when both are needed. The three I²C sockets share one bus. Check voltage, pin assignments and boot behaviour on the actual hardware. Verify the relay number against the wiring after changes before reusing sequences.
3. **Validate and save settings** runs ESPHome configuration validation. It creates local `esphome/managed-NN.json` and `.yaml` files. A new board receives a unique `.key`. Back up these files securely with the original secrets. Student backups exclude hardware settings and keys.
4. With the bench idle and loads disconnected, connect the correct USB board. Refresh the port list, verify its serial number and run the displayed command from the repository root. This compiles and replaces the firmware. The USB port number can change after unplugging a board.
5. Choose **Verify and connect** after the board joins the hotspot. The portal checks its encrypted identity, configuration revision and relay list before activating the saved settings. The `.active.json` file preserves the verified choice across restarts. Verify live sensor reports and unplugged outputs independently. Use **Refresh LED** to restore an idle status pixel after reseating a board.

## Bench indicator

The [Gravity DFR0605](https://wiki.dfrobot.com/dfr0605/) on GPIO6 uses a single internal WS2812 pixel. The portal sends an [ESPHome user-defined action](https://esphome.io/components/api/) over the encrypted connection. Status changes never command the relay.

| Colour | Meaning |
| --- | --- |
| Green | Idle, relay reports OFF |
| Blue | Experiment running, including steps with all relays OFF |
| Violet | Relay reports ON while idle |
| Amber | Starting, missing relay state or no portal update for four seconds |

The light is an activity indicator. It cannot confirm physical contact position.

## Manual configuration for unmanaged boards

Add a relay by including [the relay package](../esphome/packages/relay.yaml) again under the existing `packages:` block in the controller YAML. Give it a distinct name, ID and unused output. For example, a second active-high relay could use the following entry.

```yaml
  relay_2: !include
    file: packages/relay.yaml
    vars:
      relay_id: relay_2
      relay_name: Relay 2
      relay_pin: GPIO4
      active_low: "false"
```

Add the switch object ID to that controller's `bench_outputs` list in [nodes.json](../portal/nodes.json), for example `["relay_1", "relay_2"]`. Restart the idle portal after changing this list. Create a new sequence to include the new relay. Existing versions keep their original outputs.

For a sensor, add its ESPHome component and bus settings at the top level of the node YAML. This example uses an SHT31 on I²C. The portal discovers numeric sensors and binary inputs on reconnect without a `nodes.json` change.

```yaml
i2c:
  sda: GPIO9
  scl: GPIO10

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

Remove the serial gesture package and its wiring from IO9/10 before using this I²C example. The example pins, address and polarity are illustrative. Check the board pinout, supply requirements and wiring first. Merge existing YAML sections instead of duplicating keys. Run the following commands from the project root. The final command replaces the device firmware. Verify the USB port, keep all outputs unloaded and finish active runs first.

```sh
.venv/bin/esphome config esphome/envirolab-01.yaml
.venv/bin/esphome compile esphome/envirolab-01.yaml
.venv/bin/esphome upload esphome/envirolab-01.yaml --device /dev/ttyACM0
```

See also [Installation](installation.md) and [Bench limits](../PLAN.md).
