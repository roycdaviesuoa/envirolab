[Envirolab](../README.md) · [All guides](../README.md#guides)

# Use sensor and gesture conditions

A timed step applies its selected relay states for its full duration. To respond to an input, open **Sequences → Step settings** and change **Timed**. Each step has one condition. The checked relays share it. The duration bounds how long the step can run after switching.

![Two steps showing Touch 1 for ON, Touch 2 for OFF and a numeric event-rate condition](images/conditions.png)

| Choose | Example | What happens |
| --- | --- | --- |
| Relays on while | Temperature above 22 °C | Checked relays follow the latest comparison, including turning OFF at equality. |
| End step when | Event rate above 0 | Start the next step immediately on a match, or when time runs out. |
| Gesture ON/OFF | Touch 1 then Touch 2 | The first pad sets ON and the second sets OFF. Repeated touches of the same pad do not toggle. |

The screenshot uses a gesture controller. If no numeric sensor is available, numeric conditions are disabled. Gesture ON/OFF needs the firmware’s native gesture events. Check the dashboard before setting up a run.

## Numeric thresholds

In **Step settings**, change **Timed** to one of two actions. Select a numeric sensor, **above** or **below**, and a limit in the displayed unit. Equality is false.

- **Relays on while** applies to all checked relays in the step. They follow the condition until the step ends. The preview marks these blocks **IF**. There is no deadband, so noisy readings near the limit can cause repeated switching.
- **End step when** advances as soon as the condition is true, including at entry. Otherwise the step runs for its configured duration and advances. The preview shows the maximum planned hold. The recorded timeline shows actual timing.

The portal checks the latest reading roughly every 200 ms between commands. Configure one report per second. Missing readings, a unit mismatch or readings over three seconds old block startup. During the affected step they abort the run and trigger OFF requests. Review condition changes and advances in the event table or CSV. Sequences with explicit intervals use version 3 JSON. Earlier files still load with one-second averaging.

## Temporary gesture input

Envirolab 01 uses the GPIO9 / GPIO10 connector as a receive-only serial input for the [Gravity Gesture & Touch sensor](https://wiki.dfrobot.com/sen0285/). The test build listens at 9600 8N1 on both pins. Valid messages were observed on GPIO9. The [frame decoder](../esphome/packages/gesture.h) checks the header, event code, complement and trailer against the [DFRobot protocol](https://github.com/DFRobot/DFRobot_Gesture_Touch).

- **Gestures and touches** on the dashboard shows the six latest named events, newest first. During a run the portal also includes these in the event table, CSV and backup. Names come from native ESPHome events. Earlier firmware can still report names through its gesture log for display only. Older counts cannot be decoded retrospectively.
- **Gesture or touch** stays ON for half a second after each valid message.
- **Received gesture and touch events** reports the number of valid messages each second. A movement can generate multiple messages. Zero indicates no messages received and cannot distinguish inactivity from a disconnected sensor.
- Choose **Average every** in Step settings to record the mean event rate over longer intervals. A rule can use the live rate, for example above 0 events/s on an unloaded bench.

To try a condition without energising a relay, leave all relay boxes clear in both steps. In **Sequences → Step settings**, change **Timed** on step 1 to **End step when**, choose **Received gesture and touch events**, set **above** and enter **0**. Save the sequence. In **Experiments**, save an experiment using this version and start an unloaded run. Swipe during step 1. The next nonzero one-second report advances to step 2. Without a gesture, the step ends at its normal time. The condition matches any valid gesture or touch, regardless of its name.

## Separate ON and OFF gestures

In **Sequences → Step settings**, check the relays to control and choose **Gesture ON/OFF**. Select a controller and two different events, for example **Right** for ON and **Left** for OFF. Save this sequence version and use it in a new experiment. These sequences use version 4 JSON.

Each step arms after the checked relays report OFF. A matching event sets their state until the opposite event or the step boundary. Other gestures are ignored. If both events arrive before the next check, the latest wins. Earlier events and old recordings cannot activate a new step. The maximum duration is the step length. Stop requests OFF. A missing event message can leave the relay on until timeout. The one-second count verifies that the controller is reporting, but cannot verify that the serial sensor is still connected. Keep all outputs unloaded.

This signal does not measure oxygen. Remove the gesture package and disconnect the serial sensor before reusing these pins for an I²C device. Verify the new device, wiring, units and calibration independently. Existing sensor rules require their original channel and units.

Run the decoder check with `g++ -std=c++17 tests/gesture.cpp -o .venv/test-gesture && .venv/test-gesture`.

Next, [run the experiment and inspect the measurements](runs.md).
