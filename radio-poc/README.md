# ESP-NOW packet-level radio proof of concept

This standalone host prototype drives ns-3.44 Wi-Fi without IP, association or a running guest. A small ad hoc MAC subclass submits unencrypted vendor-specific management action MPDUs, including the Espressif OUI, a deterministic four-byte nonce, and one version-1 vendor element. Synthetic application bytes include the sequence number. RX events are accepted at the modeled receiving MAC. The CLI takes a YAML scenario and writes a CSV trace.

For firmware runs, see the [C3 reference experiment](c3/reference/README.md) and the [wall-clock comparison](c3/README.md).

The radio accepts **2–256 nodes**. Standalone YAML scenarios use the order
of the `nodes` list for CSV indices 0 through 255. The
[workbench](../workbench/README.md#run-a-256-node-broadcast) generates the
labels A through Z, then AA through IV. For example, IV has index 255.

## Upgrade an existing installation

If your executable still enforces the 26-node limit, stop the workbench
with Ctrl+C. From the repository root on updated `main`, run the following
commands with the SDK location from your original build.

```sh
(cd radio-poc && NS3_ROOT=/tmp/radio-sdk/ns3 sh build.sh)
cd workbench
python3 aesop.py gui
```

Reload [the workbench](http://127.0.0.1:8787/) to pick up the new browser
controls. Only `radio-poc/radio` needs rebuilding for broadcast experiments.
If the unpacked SDK is missing, follow the full build below.

## Reproduce

Run these commands from `radio-poc/` on x86-64 Linux with Python 3.12 and a C++20 compiler. The build links the C++ libraries in the upstream ns-3 wheel.
```sh
python3 -m pip install 'PyYAML>=6,<7'
python3 -m pip download --no-deps ns3==3.44.post0 -d /tmp/radio-wheels
python3 -m zipfile -e "$(find /tmp/radio-wheels -name 'ns3-3.44.post0-*.whl' | head -1)" /tmp/radio-sdk
NS3_ROOT=/tmp/radio-sdk/ns3 sh build.sh
python3 -m unittest -v test_radio test_placement
python3 run.py visible.yaml > visible.csv
python3 run.py hidden.yaml > hidden.csv
```
The SDK directory must remain at the same location while running the compiled executable. The [archived traces](traces/) include raw CSV outputs and the earlier five-test baseline. Node numbers follow YAML node order (A=0, B=1, C=2). Each request has an experiment-wide ID. Events record simulated microseconds. Broadcast completion uses PHY transmission end; acked/failed use MAC acknowledgment/final-drop callbacks. Application-level delivery or ESP-IDF callback success would require the guest adapter.

## Controlled comparison

A and C each originate 200 160-byte broadcasts at 6 ms intervals. C starts 600 microseconds after A. Each reaches B over a fixed 65 dB path; the A–C path is 65 dB in the visible case and 200 dB in the hidden case. Both use the same seed, traffic, tx power (16 dBm), matrix-based attenuation, and legacy DSSS configuration. The B links are symmetric and unchanged. Visible: 400/400 delivered at B. Hidden: 200/400. These exact counts are specific to the offered load, phase, loss matrix and ns-3 version. They are deterministic regression fixtures, not performance predictions for physical boards.

For the one-way unicast fixture the forward path stays good and the reverse path is unusable. This forces loss of all ACKs without changing sender behavior in the harness. The trace shows one MAC delivery, seven physical attempts, then one terminal sender failure. Separate tests cover successful unicast, no-listener broadcast and deterministic replay.

## Model scope

The host-only scenarios use co-located nodes and a directed loss matrix to control attenuation. Their YAML schema defines traffic streams and link loss. The counts above characterize the simulation fixtures and have yet to be calibrated against physical boards. The [C3 reference experiment](c3/reference/README.md) adds guest DMA, descriptor completion, send callbacks, and synchronized virtual time.

For coordinate-based C3 experiments, see the [placement example and RF parameter sources](RF-PROFILE.md).
