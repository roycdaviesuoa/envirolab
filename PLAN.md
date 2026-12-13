# Envirolab implementation plan

Run the portal on this computer over the Envirolab hotspot. Preserve independent native ESPHome pages. Home Assistant remains optional.

## Lab requirements

- Use whole seconds for each step. Allow up to 24 hours (86,400 seconds) of programmed holds across up to 100 steps. A hold begins after ESPHome reports the requested states. Switching, acknowledgements and scheduler delays add to wall-clock time.
- Target one numeric reading per second per sensor, including unchanged readings. Save only numeric averages per hold interval, defaulting to one second. Keep binary inputs and relay reports event-driven. Use UTC receipt times and display local time plus elapsed seconds within a run.
- Keep detailed records until manually archived. Never purge automatically. One-second averaging contributes 86,400 rows per day. Monitor available disk space.

## Bench release

1. **Dashboard.** Verify independent device links, encrypted multi-node monitoring, manual control and disabling of controls during disconnects. Compare the unloaded relay's reported state across both interfaces.
2. **Acquisition.** Persist numeric samples, binary inputs, relay reports, requests, connection changes and gaps in SQLite. Provide paged history and CSV. Mark disconnected nodes and flag numeric streams missing reports for more than three seconds. Resume without inventing readings.
3. **Experiment records.** Group data into named intervals, compare channels on one timeline and preserve saved runs across restarts. Start and end each recording automatically with its sequence.
4. **Sequencing.** Save and reload versions at `/sequences`. Select a saved version and name each run at `/experiments`. Verify repeated sequences in simulation, live progress, Stop and OFF requests at completion. Only use unloaded bench outputs.

## Physical validation still to perform

- With a second physical controller, check start, stop and reconnect timing under Wi-Fi load. Measure inter-controller skew and actual contact timing independently of API timestamps.
- With installed sensors, check calibration, units, repeated unchanged readings, acquisition timestamps, dropouts and 24-hour data volume. Run a full-day endurance test on an unloaded bench. The short simulations and duration validation do not establish full-day performance.
- Cold-start and reset each controller with loads disconnected. Verify actual contact states and independent feedback. Keep valves disconnected.

## Gas-system boundary

Automatic valve operation is outside this release. Before considering it, the responsible engineer must review independent protection, physical valve-position feedback, failure modes including power, network and host loss, and commissioning requirements. A reported output or software Stop cannot establish a valve's physical state. Do not use this portal as a protective system.

## Verification record · 14 December 2026

- Envirolab 01 used the USB hotspot at 10.42.77.11. The prior unloaded pulse reported OFF → ON → OFF. The native web endpoint and local dashboard both reported OFF after portal restart. The saved pulse and all 11 events survived unchanged.
- Two native ESPHome host processes with independent encryption keys ran an alternating sequence twice. Browser checks covered loading the saved plan, live step changes, Stop, numeric and binary data, node loss, disabled controls on just the affected node, reconnection and run-filtered CSV.
- Offline tests covered cancellation, rejected starts, gap detection, non-actuating run markers, paging, restart handling and the 86,400-second limit.
- One synthetic day of 86,400 readings survived SQLite reopening, page traversal, CSV verification and an archive integrity check. This fixture used 10,964,992 SQLite bytes and 5,950,536 CSV bytes. Real data sizes depend on labels, values and additional events.

## Ongoing checks

Use the [dashboard](http://127.0.0.1:8765/) to inspect the latest endurance test. Results stay on the bench computer. See [operations](docs/operations.md) for the test procedure. Simulated sampling and observing one ESP32 cannot establish physical measurement accuracy.
