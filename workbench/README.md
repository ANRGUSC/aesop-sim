# AESOP Workbench

The CLI and browser allow 600 seconds of wall time per engine run. Set
`AESOP_TIMEOUT_S` to a positive integer before starting either to change the limit.
On timeout the worker stops the engine and its guests and reports a failed run.
A C3 run can finish before the first transmission. It still exports the logs,
an empty JSONL file and a CSV with column headings.

Run on Linux with Python 3.12 and PyYAML. All commands below start in this directory. The browser uses local files and a loopback service. Install the engines you intend to use.

* **Radio traffic** opens initially. Build [radio-poc/radio](../radio-poc/README.md) against ns-3.44. Drag boards, drag the add button onto the map or choose a node and edit x/y in metres. The origin is the top left. Apply Grid or Random after changing N. Both replace the layout. Explicit coordinates are saved. Senders transmit synchronously, starting at 10 ms. Reception counts include all listeners. See the [office model and fit limits](../radio-poc/RF-PROFILE.md).
* **Rust host demo** requires a local espnow-protocols-rust checkout. Run `cargo build --locked -p espnow-sim` in that repo and set AESOP_HOST to the absolute path of target/debug/espnow-sim. Tested with revision 32c61caae0e26ff68bd759b799bef35152098d2f. All 22 presets use the topology and schedule compiled into the simulator. Choose the Rust source then select the desired engine for Hello, flooding and CoAP.
* **C3 firmware** needs the radio, [reference loader, PICSimLab library and ROM](../radio-poc/c3/reference/README.md) and [Rust image builds](../radio-poc/c3/reference/HELLO.md). Set AESOP_BOOT to the reference boot executable, AESOP_QEMU to the directory containing libqemu-riscv32.so and fw/, and AESOP_IMAGES to one directory containing each protocol's .bin and .json files named by slug. Set LD_LIBRARY_PATH for libfdt if needed. Use the reference runner's pinned revision. C3 identities and timers are compiled in. Configure position, radio, seed, duration and CoAP faults here.

```sh
python aesop.py gui
# Visit http://127.0.0.1:8787
python aesop.py catalog
python aesop.py sample radio/broadcast > trial.yaml
python aesop.py validate trial.yaml
python aesop.py run trial.yaml --out trial
python aesop.py import trial.bundle.zip
python aesop.py sample host/bcp-collection
python aesop.py sample c3/coap-confirmable
python -m unittest
```

Open Run history to inspect imported bundles, browser runs and CLI runs without --out. AESOP_RUNS selects the storage directory. Use a fresh output name for each experiment. Only import trusted local bundles. The ZIP includes scenario, metrics, events in CSV and JSONL and original engine output including C3 UART logs when present. A failed worker leaves files in its directory. Run one browser job at a time. Changing engine or protocol resets the draft. Save YAML before switching.

The timeline counts timestamped records per node. C3 time uses radio time, runner microseconds or descriptor/IRQ nanoseconds converted to ms. An unclocked radio annotation inherits the prior timestamp. UART lines retain the guest timestamp in text. Inspect raw/events.jsonl for exact causality and retry keys. Bars summarize matching trace records. Selecting a bar filters the node log. Results are observations and have no automatic proof or pass/fail interpretation. Current implementation loads completed traces into memory, uses a fixed 50 × 30 m viewport and supports static positions. Host reports depend on the CLI text format. Add slugs and node counts in aesop.py and chart selectors in app.js, then verify against representative traces.
