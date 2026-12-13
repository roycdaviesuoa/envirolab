[Envirolab](../README.md) · [All guides](../README.md#guides)

# Run and repeat an experiment

Use the same saved sequence for several occasions. Each run gets its own identifier, timestamps and data. This walkthrough follows [Alternating stations](sequences.md).

## Describe the experiment once

Open **Experiments → New experiment**. Enter **Two-station comparison** as the experiment name. In the description, record what you want to compare, how the bench is set up and which readings matter. Choose the saved version of **Alternating stations**, then select **Save experiment**.

![New experiment form linking a description to the saved Alternating stations sequence](images/new-experiment.png)

## Review and start

Select the experiment. Give this run a name such as **Morning trial**. If you leave it blank, the experiment name is used. Check the read-only timeline, selected sequence, averaging intervals and any sensor rules.

![Saved experiment with a run name, start button and read-only sequence preview](images/experiment.png)

**Start unloaded run** starts immediately. Before selecting it, physically disconnect all loads, confirm the intended boards are online and make sure every participating relay reports OFF. The portal starts recording automatically.

If Start is unavailable, check for an active run, an unavailable original relay, a missing sensor or a unit mismatch. A changed sequence needs to be saved and attached to a new experiment. Editing a draft does not update an existing experiment.

## Follow progress and stop

The banner shows the current step. The cursor pauses while the portal requests changes and waits for reports. The hold timer begins after confirmation. The portal requests OFF for unselected relays before switching others ON.

Use **Stop run** to end the sequence early. Closing the browser leaves the server running. On Stop or completion the portal requests OFF and records the result. If OFF is unconfirmed or communication is lost, verify the physical outputs independently before continuing.

## Repeat on another day

Select **Two-station comparison** again, name the run **Afternoon trial** and review the setup. You can also select a previous recording and choose **Use for new run**. Loading an old recording does not actuate relays. The earlier run and its data remain available.

Next, [read the recorded timeline and export the results](data.md).
