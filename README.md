# **A**NRG **ES**P-N**O**W **P**rotocol Simulator

AESOP simulates ESP-NOW action frames with an ns-3 Wi-Fi radio model. This initial research prototype supports packet-level scenarios and a reference experiment that runs two ESP32-C3 firmware guests in PICSimLab's QEMU fork.

## Try a 256-node broadcast

The packet radio and browser workbench support **2–256 simulated nodes**.
[Build the ns-3.44 radio](radio-poc/README.md#reproduce) on Linux, then
[run the grid example](workbench/README.md#run-a-256-node-broadcast).
If you already have the SDK, [rebuild the radio and restart the workbench](radio-poc/README.md#upgrade-an-existing-installation).

In the example, one sender transmitted 100 broadcasts. Each of the other
255 nodes received all 100, for **25,500 simulated MAC receptions**.
This result applies to the specified grid, radio profile and seed.
Rust protocols and ESP32-C3 firmware demos retain their own node counts.

## Run the simulator

| Experiment | What it covers |
| --- | --- |
| [AESOP workbench](workbench/README.md) | Design and replay radio broadcasts with 2–256 nodes. Rust and C3 demos use protocol-specific node counts. |
| [Packet-level radio](radio-poc/README.md) | Start here for the Linux build, unit tests, and YAML scenarios for hidden terminals, broadcasts, and lost ACKs. Runs without guest firmware. |
| [Rust Hello firmware](radio-poc/c3/reference/HELLO.md) | Build the Rust Hello demo and check its timer, broadcast, and application reception on connected and isolated guests. |
| [ESP32-C3 reference experiment](radio-poc/c3/reference/README.md) | Runs two guests on a shared simulated clock and checks descriptor retries, ACK loss, duplicate delivery, and firmware send callbacks. |
| [Wall-clock ESP32-C3 experiment](radio-poc/c3/README.md) | Earlier two-guest bridge retained for comparison. Includes instructions for obtaining the pinned emulator and sample firmware. |

The reference experiment includes [recorded traces](radio-poc/c3/reference/evidence) for healthy links, first-ACK loss, continuous ACK loss, and simultaneous startup. To check a recorded first-loss run with Python 3, run this from the repository root:

```sh
python3 radio-poc/c3/reference/check.py radio-poc/c3/reference/evidence/first-idle first
```

The live experiments target x86-64 Linux. The reference run uses a pinned emulator and ESP-IDF sample image, a fixed-rate single-channel radio model, and two guests. The results describe these fixtures. Physical timing, radio performance, and energy use require hardware validation.

See the [project TODO list](TODO.md) for planned investigations.

## License

Copyright (c) 2026 Bhaskar Krishnamachari, ANRG USC.

[BSD-3-Clause](LICENSE) covers the independently authored tools, documentation, and fixtures. [GPL-2.0-only](LICENSES/GPL-2.0-only.txt) covers the ns-3 backend and the QEMU/PICSimLab integration files identified in [the provenance notes](radio-poc/LICENSE-NOTES.md). The emulator, firmware, and ns-3 SDK are obtained separately under their upstream terms.

Launch the [AESOP Workbench](workbench/README.md) for interactive placement, headless YAML experiments and log export.
