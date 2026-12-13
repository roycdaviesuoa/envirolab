[Envirolab](../README.md) · [All guides](../README.md#guides)

# Build a reusable sequence

A sequence describes timing, input conditions and relay states. Editing it sends no commands. This example uses two simulated stations. With one controller, leave the second station’s step clear or shorten the plan.

## Create the plan

Open **Sequences → New sequence**. Name it **Alternating stations**. The editor starts with two one-minute steps. Choose **+ Add step** twice to make four.

![Sequence editor showing alternating relay blocks, four sensor rows and four timed steps](images/sequence.png)

Set the duration and relay selections in **Step settings**. Use **Minutes** and leave **Condition** set to **Timed**. In the screenshot each step records a mean every 10 seconds.

| Step | Duration | Station A | Station B | Purpose |
| --- | ---: | --- | --- | --- |
| 1 | 1 min | OFF | OFF | Establish a baseline |
| 2 | 1.5 min | ON | OFF | Observe the first station |
| 3 | 1.5 min | OFF | ON | Observe the second station |
| 4 | 1 min | OFF | OFF | Record the final minute |

The planned total should read **5m**. For a measurement-only run, leave all relay boxes unchecked. Keep relay loads disconnected for all bench tests.

## Edit directly on the timeline

- Click a relay block to change its planned state. Sensor rows show which readings will be recorded.
- Drag a divider to change adjacent durations. To create a boundary inside a step, click the ruler there and choose **Split step**. Both pieces inherit the original settings.
- Switch between **Seconds** and **Minutes** without changing the plan. For an exact 15-second interval, enter 15 on the seconds scale.
- To change the total duration, enter **Run length** and choose **Apply length**. The editor redistributes time proportionally and rounds to whole seconds.

Each step lasts at least one second. A sequence can contain up to 100 steps and 24 hours of programmed holds. Switching and network delays add elapsed time. A [sensor condition](conditions.md) can also end a step early.

## Save a version

Select **Save sequence**. Editing and saving again creates another version. An existing experiment keeps the version it was created with. Use **Download JSON** to share the selected saved version, or **Open file** to load one from a folder or USB drive. Check the original relay references before using it on another bench.

Next, [create an experiment](runs.md).
