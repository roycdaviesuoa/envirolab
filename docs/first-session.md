[Envirolab](../README.md) · [All guides](../README.md#guides)

# Your first session

Use this guide on a computer where Envirolab is already running. For a new workstation, start with [Installation](installation.md). The screenshots use fictional names and simulated controllers.

## Choose your workspace

Open [Login](http://127.0.0.1:8765/login) on the bench computer. Choose your name and select **Log in**. If you brought a backup, use **Restore backup…** first. You can open a saved workspace without running anything.

![Login page with a named workspace selected and an option to restore a backup](images/login.png)

If your name is missing, ask the technician to open **Admin → People**. They can add, rename, remove or restore people. Removing a person hides their name and keeps their work on disk. **Shared bench** holds the original records and supports quick runs.

Names organise the work on this machine. Anyone at the bench can open a listed workspace, so avoid sensitive personal information.

## Check the bench

![Dashboard showing two online stations with both relays OFF and live temperature and humidity values](images/dashboard.png)

- Check the station labels against the physical bench. If a device is offline, its controls are disabled.
- Look for plausible readings with the expected units. Hover over a value to see its last report time. **No data** means the portal has no current reading.
- Keep every relay output physically disconnected. If your session includes manual checks, return each tested relay to OFF before starting a run. The device page is a separate ESPHome interface.
- On a gesture bench, swipe or touch a pad and check **Gestures and touches**. A zero event rate alone cannot confirm the sensor is connected.

The dashboard reflects the hardware shared by all users. Changing profiles does not create a second independent bench.

## Follow the worked example

1. [Build the five-minute sequence](sequences.md).
2. [Save an experiment and start a run](runs.md).
3. [Review the data and export your work](data.md).

For a first test without an ON command, leave every relay box clear. You can still measure and review sensor readings.

## Finish the session

Wait for the run to finish or select **Stop run**. Check the reported states and verify the unloaded outputs. Save any drafts, select **Back up my work…** and check that the file exists before you **Log out**. Leave the next student at the login page.
