[Envirolab](../README.md) · [All guides](../README.md#guides)

# Read measurements and take your work home

## Inspect the recorded timeline

Open **Experiments**, choose the experiment and select a run under **Run history**. Compare the recorded relay states and numeric traces on the same time axis. Select **Seconds** or **Minutes**, zoom in, then drag the cursor to read all channels at one instant.

![Recorded run showing two relay tracks and four sensor traces with the cursor at three minutes](images/timeline.png)

In this simulated example, the cursor is at three minutes. Station A reports OFF and Station B reports ON. The two lower pairs of traces show air temperature and humidity. The traces are synthetic and do not demonstrate a physical effect of either relay.

The event table lists the newest events first. A **Request** is a command. A **Relay** event is a device report. **Gap** and **Resume** show missing intervals. A blank interval is not evidence of an OFF state. Compare the timestamps if a command appears to have been delayed.

## Choose an averaging interval

In **Step settings**, set **Average every** separately for each hold. One second is the default. For a one-minute interval, the portal stores one arithmetic mean of the numeric reports received during that minute. Individual readings inside the interval stay in memory only. Relay and binary changes keep their own timestamps. Conditions use live values.

Windows start when switching completes. A step ending early or Stop closes the current window. CSV fields include the number of valid readings (`samples`), duration (`window_s`) and `quality`. Partial means a short window. Missing flags invalid or fewer than expected reports at one per second. Empty windows show Unknown. A crash can lose the unfinished interval. Averages are timestamped when saved.

For example, a complete 60-second hold with one valid reading per second and **Average every** set to 10 seconds produces six means. A short spike can trigger a live condition even if it barely changes the mean. Select one second when you need that detail.

## Choose the right file

| Goal | Use | Contents |
| --- | --- | --- |
| Analyse one run in a spreadsheet | **Export CSV** after selecting the run | Events and measurements with UTC and Auckland timestamps |
| Share a sequence with a classmate | **Sequences → Download JSON** | Saved timing plan, output references and conditions |
| Move to another workstation | **Back up my work…** | Personal sequences, experiments, completed runs and their events |
| Preserve the complete machine | [Operator archive](operations.md) | SQLite backup plus separately secured hardware files |

## Back up and restore your workspace

Saved work lives on this computer. After the last run, save any drafts and select **Back up my work…**. Choose a USB drive or a folder outside the application. Browsers without a save picker use Downloads. Check the file before selecting **Log out** and removing the drive.

Use **Restore backup…** on Login to open an `.envirolab` file. It contains the profile, sequence versions, experiment descriptions and finished runs with timestamped events. Restore checks the file and adds missing records without starting a run. Repeated restores skip existing items. Distinct profiles with matching names get separate entries. Restore a removed profile through Admin first.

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

The database lives at `portal/history.sqlite3`. Keep it backed up separately from Git. See [operations](operations.md) for manual archiving, one-second sensor sampling and endurance checks.

Return to [Your first session](first-session.md).
