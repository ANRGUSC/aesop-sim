# AESOP Workbench

The CLI and browser allow 600 seconds of wall time per engine run. Set
`AESOP_TIMEOUT_S` to a positive integer before starting either to change the limit.
On timeout the worker stops the engine and its guests and reports a failed run.
A C3 run can finish before the first transmission. It still exports the logs,
an empty JSONL file and a CSV with column headings.

Run on Linux with Python 3.12 and PyYAML. All commands below start in this directory. The browser uses local files and a loopback service. Install the engines you intend to use.

## Run a 256-node broadcast

[Build the radio](../radio-poc/README.md#reproduce) or
[upgrade an existing installation](../radio-poc/README.md#upgrade-an-existing-installation).
Start `python3 aesop.py gui` from `workbench/` if the service is stopped.

1. Open [the workbench](http://127.0.0.1:8787/) and select **Radio broadcast**.
2. Enter **256** under **Nodes** and click **Grid**. This creates 20 columns and 13 rows with a partially filled final row.
3. Set **Senders** to **IV** (node 256). Use radio seed **41**, duration **5 s**, period **50 ms**, payload **120 bytes** and the default [office radio profile](../radio-poc/RF-PROFILE.md).
4. Click **Run experiment**. Check the reception chart and select a node to inspect its events.

The ns-3.44 run produced 100 requests, 100 transmission attempts and 100 completed broadcasts. Each of the 255 listeners recorded 100 receptions, giving 25,500 total. The chart counts MAC receptions. It does not measure application delivery or predict physical board performance.

**Scaling traffic.** All senders start together at 10 ms. The workbench limits
`senders × nodes × duration in seconds × 1000 / period in ms` to 150,000.
At the settings above, five senders fit within the limit. For more senders,
increase the period or shorten the run.

**Editing the layout.** Grid and Random each replace the current layout.
Drag boards or edit coordinates between −10,000 and 10,000 m. X increases to
the right and Y downward from the dashed axes. IDs run from A through Z, then
AA through IV. Above 64 nodes the map draws links for the selected node only.
The totals still include all links. Save YAML to preserve explicit coordinates.

## Other engines and CLI commands

The 256-node setting applies to radio broadcasts. The following demos use fixed protocol roles.

* **Rust + ns-3 Wi-Fi** runs all 22 demos over one shared radio channel. This is the default for Rust protocols when both components are installed.
* **Rust · simplified links** runs the same 22 demos with independent distance-based deliveries. Existing `placed` scenarios keep their original model.
* **Rust · fixed demo** requires a local espnow-protocols-rust checkout. Run `cargo build --locked -p espnow-sim` in that repo and set AESOP_HOST to the absolute path of target/debug/espnow-sim. Tested with revision 32c61caae0e26ff68bd759b799bef35152098d2f. This legacy mode preserves the compiled topology and schedule. Use Execution to switch engines.
* **C3 firmware** needs the radio, [reference loader, PICSimLab library and ROM](../radio-poc/c3/reference/README.md) and [Rust image builds](../radio-poc/c3/reference/HELLO.md). Set AESOP_BOOT to the reference boot executable, AESOP_QEMU to the directory containing libqemu-riscv32.so and fw/, and AESOP_IMAGES to one directory containing each protocol's .bin and .json files named by slug. Set LD_LIBRARY_PATH for libfdt if needed. Use the reference runner's pinned revision. C3 identities and timers are compiled in. Configure position, radio, seed, duration and CoAP faults here.

```sh
python aesop.py gui
# Visit http://127.0.0.1:8787
python aesop.py catalog
python aesop.py sample radio/broadcast > trial.yaml
python aesop.py validate trial.yaml
python aesop.py run trial.yaml --out trial
python aesop.py import trial.bundle.zip
python aesop.py sample ns3/bcp-collection
python aesop.py sample placed/bcp-collection
python aesop.py sample host/bcp-collection
python aesop.py sample c3/coap-confirmable
python -m unittest
```

Open Run history to inspect imported bundles, browser runs and CLI runs without --out. AESOP_RUNS selects the storage directory. Use a fresh output name for each experiment. Only import trusted local bundles. The ZIP includes scenario, metrics, events in CSV and JSONL and original engine output including C3 UART logs when present. A failed worker leaves files in its directory. Run one browser job at a time. The browser remembers each engine and protocol draft until you reload. Save YAML to keep a setup across sessions.

## Build and run all 22 editable demos

Use a separate [espnow-protocols-rust checkout](https://github.com/ANRGUSC/espnow-protocols-rust/tree/32c61caae0e26ff68bd759b799bef35152098d2f)
at revision `32c61caae0e26ff68bd759b799bef35152098d2f`. Those crates carry
their own PolyForm Noncommercial license. The build uses local Cargo path
dependencies and leaves the checkout unchanged. Run from `workbench/`.

```sh
python3 build_host.py /path/to/espnow-protocols-rust
python3 aesop.py sample placed/flooding > flood.yaml
python3 aesop.py run flood.yaml
python3 aesop.py gui
```

### Shared Wi-Fi channel (`engine: ns3`)

Build [radio-poc/radio against ns-3.44](../radio-poc/README.md) and run
`build_host.py` above, including when upgrading from the simplified adapter.
Use **Execution** to switch models on a selected protocol. Positions, seed,
duration and protocol inputs carry across. Each model retains its own channel
settings. The seed controls different random processes in the two engines.

```sh
python3 aesop.py sample ns3/push-sum > shared.yaml
python3 aesop.py run shared.yaml
```

[ns3.rs](ns3.rs) keeps one instance of each Rust node and one live
[ns-3 radio](../radio-poc/radio.cc) per run. It wraps the original application
bytes in ESP-NOW v1 action bodies. The radio models carrier sensing, backoff,
interference, half-duplex reception, and unicast ACKs and retries. All nodes
use one 1 Mbps DSSS channel with the [office profile](../radio-poc/RF-PROFILE.md).
No map threshold filters deliveries. Echo treats the other participants as
configured peers, so unreachable participants may prevent completion.

The radio records microsecond timestamps. The Rust API takes milliseconds.
The adapter passes MAC receptions into Rust in radio order at the next
1 ms boundary, before timers due then. It queues all resulting sends before
advancing the radio again. Sends at the same boundary can overlap. Both editable engines process Rust timers through the stop time, inclusive.
At the final boundary Rust can enqueue a send and the MAC records the
request. The radio never advances beyond that boundary. A pending send
therefore has no observed transmission or delivery yet. Millisecond
dispatch can synchronize relays. A radio reception can precede the
corresponding protocol report by up to one tick plus any application delay.

The **Startup window** (YAML `startup_ms`, 0–999 ms) spreads application
starts across evenly spaced slots. The separate `startup_seed` shuffles
the assignments. A zero window synchronizes starts. New G-Counter and
Stabilizing Ring Wi-Fi presets use 20 ms to avoid persistent collisions.
Other protocols and older YAML default to zero. TAG, for example, opens
its aggregation epoch at startup and needs its parents ready before leaves
send. The MAC is active before application start and can ACK a packet
the application misses. See startup.json for exact offsets. Changing the
radio seed preserves them. Rebuild the adapter for ns3-v2.

Try **Push-Sum** and select a unicast to see attempts, delivery and ACK
grouped by request. In **G-counter** all nodes can broadcast simultaneously
and miss one another even on strong links. The tests include a separate
Flooding experiment with an idle receiver and two equal-power relays.
A broadcast completion records the end of transmission and does not certify
reception. The simulator runs host Rust code, with no C3 firmware execution
or calibrated CPU timing. Bundles include placement input, the combined trace
and SHA-256 hashes of both executables.

### Simplified links (`engine: placed`)

Choose **Flooding**, run the default line, then move C away from its neighbors
and rerun. Compare version adoptions on D and E. The Rust adapter creates
two directed links per pair. Delivery probability is 1 through `reliable_m`,
decreases linearly to 0 at `cutoff_m`, and stays 0 beyond it. The upstream
simulator samples each transmission independently using integer per-mille
loss, a seed and a fixed link delay. Links below 10% are hidden on the map
but remain eligible until their probability rounds to zero. The 12 m and
18 m defaults are illustrative. This model omits interference, MAC retries
and contention. Use the ns-3 modes for radio experiments.

The protocol constructors and roles follow the pinned Rust demos. Each
demo keeps its application timers, intended peers and node IDs. Moving a
node changes reachability, but does not rewrite a fixed application tree
or select a new destination. Spray-and-wait includes E so its final recipient
can receive data. Two-phase commit uses coordinator C and voters P, Q, R.
Try setting R's vote to 1 to allow a commit. Consensus votes, leader
priorities and Push-Sum initial values are also editable. The adapter
observes actual timer firings, receptions, outgoing actions and reports.

### Browser regression check

With the editable runner built, start a separate server for test data with
`AESOP_RUNS=$(mktemp -d) python3 aesop.py gui --port 8788`. Install Python
Playwright and its Chromium browser in the testing environment. From a second
terminal run `AESOP_URL=http://127.0.0.1:8788 python3 check_browser.py`.
Set `AESOP_BROWSER=msedge` to use installed Edge. This creates three saved runs, plus one when ns-3 is available.

## Compare random realizations

**Re-run experiment · new seed** uses the displayed result’s saved scenario
and changes only its link or radio seed. Each run gets its own history entry.
**Previous result** opens the source run. **Save YAML** on the results page
includes the displayed seed. **Play** replays the existing trace.

For a quick example, choose Hello with simplified links and put A at (0, 0)
and B at (15, 0). At the default 12 m reliable distance and 18 m cutoff,
each greeting has a 50% delivery probability. Compare the received greetings
across several runs. Different seeds can produce the same outcome. If every
link has 0% or 100% delivery, changing the seed alone cannot affect reception
in this model. The fixed Rust demo has no configurable seed.

## Placement and replay

Use the wheel to zoom around the pointer or the + and − buttons to zoom
around the center. Drag empty space to pan. **Fit nodes** resets the view
around the topology. Choose a node in the list to refocus when zoomed out.

Solid lines estimate at least 90% delivery. Dashed lines estimate 10% to below 90%.
Fit range centers the selected node's 90% circle. For more than eight nodes only
the selected circle is drawn. In ns-3 modes the weak-link example applies artificial attenuation
so the transition fits on the map. Reset RF restores the office settings.

The ns-3 preview uses the [office model](../radio-poc/RF-PROFILE.md), combines independent
static and temporal Gaussian variation, and approximates decoding with a threshold
of −89.5 dBm or the configured preamble gate, whichever is higher. This is an
isolated-link estimate across seeds. The simulation also accounts for contention
and interference. The same-floor office data cover 4–30 m.

Replay opens paused on the first activity. Drag across the timeline or
enter **From** and **To** in simulated milliseconds. **Active time** fits the
recorded events. **Full run** restores the complete duration. Use the
slider, event steps, speed selector (0.001× to 16×) and loop control to
study the selected interval. Hover over marks or active nodes and click to
inspect. Purple diamonds include timer firings and node reports. These
timestamps describe observations, not CPU execution durations. The
animation stretches motion for visibility. Orange paths indicate sends,
green paths indicate recorded receptions. The fixed host demo lacks a
general reception trace and uses a circular layout.

The inspector shows raw event details, available frame bytes and decoded
fields for Push-Sum, two-phase commit, consensus and leader election.
Radio requests, Rust + ns-3 messages and C3 frames have associated event histories.
Other Rust events show nearby activity at the same node. Charts and logs cover the whole run.
Click a bar to filter the log or a timed row to jump to its event.

C3 time uses radio time, runner microseconds or descriptor/IRQ nanoseconds
converted to ms. An unclocked radio annotation inherits the prior timestamp.
UART lines retain the guest timestamp in text. Inspect raw/events.jsonl for
exact causality and retry keys. Host reports depend on the CLI text format.

### Push-Sum and run integrity

Rebuild the editable adapter with `python build_host.py /path/to/espnow-protocols-rust` after upgrading. Editable Push-Sum uses A → B → C → A. Each node accepts its predecessor and sends one split to its successor. The pinned crate handles splitting, receipts, timers and duplicate detection. With default reliable links and 10 ms delay the final estimates for inputs 2, 4, 6 are 4. Packet loss, integer rounding and the finite horizon can affect estimates. The separate fixed upstream demo retains its original peer schedule and can exclude C's contributions.

New bundles include manifest.json with SHA-256 digests of every other entry. Import checks the inventory, event schema, CSV agreement, summary counts and versioned per-node chart values before adding a history entry. Older bundles without digests receive consistency checks only. Older results without a chart display total trace records per node. These checks detect accidental inconsistency. Authenticity still depends on the source of the archive. Charts use event kinds and protocol-specific report decoders in aesop.py. Keep the pinned report format or update the decoders and tests together.
