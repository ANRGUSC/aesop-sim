# Licensing and provenance

Copyright (c) 2026 Bhaskar Krishnamachari, ANRG USC.

## Source licenses

[GPL-2.0-only](../LICENSES/GPL-2.0-only.txt) applies to the project contributions in `radio.cc`, `c3/boot.c`, `c3/guests.py`, `c3/medium.py`, and `c3/reference/adapter.c`. The first links directly against the ns-3 Wi-Fi library. The other four reproduce interfaces specific to the pinned PICSimLab/QEMU runtime. Upstream code retains its original terms and copyright notices.

[BSD-3-Clause](../LICENSE) applies to the other original material, including the build and scenario tools, reference coordinator and checker, tests, experiment fixtures, and documentation. Recorded traces contain simulator observations from the pinned sample and identify the upstream components that produced them.

## Dependency provenance

| Item | Origin, role and rights to check |
|---|---|
| radio.cc and ns-3 runtime | Locally written C++ subclass and harness built against ns-3.44. Uses ns-3 classes directly and links its libraries. Upstream wheel ships GPLv2 text; representative wifi-mac.h has SPDX GPL-2.0-only and INRIA copyright. Preserve upstream file notices for copied or adapted code. Source: https://github.com/nsnam/ns-3-dev-git/tree/ns-3.44 ; SDK: ns3==3.44.post0 CPython 3.12 Linux x86-64 wheel SHA256 4d24fd23c9a2bfdb0ee158599c555e10ffdda37c09988c0b4efb577b3445c15b. The development wheel includes bundled third-party libraries beyond those used in the test. It is not redistributed here. |
| c3/boot.c | Locally written headless dynamic loader. Callback signatures, order and data layout deliberately match the interface documented in PICSimLab src/sim_backend/qemu.h. Record PICSimLab provenance for this interface and review comparable upstream code before release; the header carries Luis Claudio Gamboa Lopes copyright and GPL-2.0-or-later. https://github.com/lcgamboa/picsimlab/blob/b287486797dafdca94f7d0af3de86ab69ad9883d/src/sim_backend/qemu.h |
| c3/guests.py and medium.py | Locally written orchestration. C3 eFuse fields and QEMU flags based on PICSimLab bsim_qemu.cc; pseudo-frame layout and ACK encoding based on the Wi-Fi AP model in lcgamboa/qemu. Treat this as interface-derived glue for review. Source reference https://github.com/lcgamboa/qemu/blob/1d913c12dcc73f03b511d803592183382d818fd9/hw/misc/esp32_wifi_ap.c . No Hertzbench implementation files were copied or used in the executable. Its observations and the documented ACK issue informed the experiment. |
| QEMU/PICSimLab binary | Local reference runtime taken from upstream 0.9.3_261206 Ubuntu 24.04.5 .deb, SHA in c3/README.md. libqemu-riscv32.so SHA256 1c80b80943931aa9b30708a3a8b0c8404fc3002bc7d0c1bac07dd15ee9fef7b2. No QEMU source patch applied in this run. The fork's LICENSE identifies the emulator as a whole as GPLv2; individual source files and bundled firmware have separate terms. Inspected QEMU source revision 1d913c12; precise source-to-release mapping not established. Obtain corresponding sources, build scripts, all notices and required delivery mechanism before redistributing any binary/container. https://github.com/lcgamboa/qemu/blob/1d913c12dcc73f03b511d803592183382d818fd9/LICENSE |
| Guest flash, ROM and ESP-IDF | Downloaded external PICSimLab sample image (hash and commit in c3/README.md), guest self-reports IDF v5.2-dev-3318-g8fc8f3f479. C3 ROM SHA256 0de1e65020e803bea0d7443dca149d61895e01fca3bb9c82d073234eebd73f99. No ROM, flash, eFuse image, or Wi-Fi binary blob included. Do not infer permission to redistribute from public hosting. Check each sample, binary Wi-Fi component, FreeRTOS component and ROM independently or require user-supplied assets. IDF licensing overview: https://docs.espressif.com/projects/esp-idf/en/stable/esp32c3/COPYRIGHT.html . |
| libfdt and other tooling | Local libfdt built from dtc the full commit listed below; representative libfdt sources are BSD-2-Clause OR GPL-2.0-or-later. Neither library nor source shipped. Python PyYAML was used to load fixtures, Capstone privately to identify the callback PC, GCC to compile glue. Record actual dependency versions and licenses for any future wheel/image. |
| Fixtures and traces | Local deterministic inputs, scripts and experiment observations. Included CPU evidence is reduced to callback PC and register value, with no firmware disassembly. UART, event, and wire receipts come from this test image. Review before publishing other users' traces, payloads, firmware IDs and device addresses. |

Full dtc revision: d6c37926ff8e4d15c1aaaf2b6f1147e78cedc7c3.

## Descriptor and virtual-time milestone

`c3/reference/adapter.c` targets the pinned QEMU shared-library ABI. Interface details came from `include/exec/memory.h` (MemoryRegionOps), `include/qemu/timer.h`, `hw/misc/esp32c3_wifi.c`, `hw/misc/esp32_wifi_ap.c`, and `include/hw/misc/esp32_phya.h` in the fork identified above. The packaged library differs from the inspected source in at least its peripheral RNG path. The reference runner checks both the library and flash hashes. The checked-in evidence consists of simulation measurements and reduced UART, CPU, and descriptor traces for the pinned sample. An incidental address from the sample's stored PHY calibration data is redacted in the UART logs. The source release obtains executables, ROM, flash, and dependency libraries separately and generates its own eFuse files.
