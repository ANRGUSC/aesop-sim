# Two-node Rust Hello pilot

From the repository root, with Python 3.12, ESP-IDF v5.4.2 activated and Rust 1.90.0 with target riscv32imc-unknown-none-elf installed:

```sh
git clone https://github.com/ANRGUSC/espnow-protocols-rust /tmp/espnow-protocols-rust
ref=radio-poc/c3/reference
python3 "$ref/hello.py" build /tmp/espnow-protocols-rust /tmp/hello-build
```

The build takes a private copy of the pinned Git revision, generates the two-node station MAC table, and instruments timer arming and dispatch in the C adapter. Both guests boot the same merged flash. The profile records its SHA-256. The upstream checkout and Rust protocol source stay intact. The Rust firmware has its own [upstream license](https://github.com/ANRGUSC/espnow-protocols-rust/blob/32c61caae0e26ff68bd759b799bef35152098d2f/LICENSE). This repository contains the recipe and observations. Users build the firmware locally.

Build the reference adapter and ns-3 radio and obtain the specified PICSimLab library/ROM as described in [the reference setup](README.md). Set LIB and ROM to those paths. From the repository root:

```sh
for condition in healthy isolated; do
  flag=""
  if [ "$condition" = isolated ]; then flag=--disable-a-to-b; fi
  python3 "$ref/run.py" --boot radio-poc/c3-reference --lib "$LIB" --rom "$ROM" \
    --radio radio-poc/radio --firmware-manifest /tmp/hello-build/hello.json \
    --flash /tmp/hello-build/hello.bin --out "/tmp/hello-$condition" --seconds 9 $flag
  python3 "$ref/hello.py" check "/tmp/hello-$condition"
done
```

The healthy link uses 65 dB attenuation in each direction. The isolated case raises only A→B to 200 dB. The checker compares the node identity, Rust reports, broadcast descriptors, modeled receptions, and the receiver's report of the decoded payload. It requires at least three send periods. Timer measurements use the guest microsecond clock. The deadline is the timestamp immediately before the timer-arm trace plus the requested delay; service is measured just before the dispatcher invokes the protocol timer callback. Instrumentation and dispatch overhead contribute to this interval. The experiment exercises the firmware and its modeled environment; formal theorem checking remains in the Rust repository.

The ESP-IDF 5.4.2 Hello TX descriptor includes a four-byte trailer after the length-declared vendor element. The radio backend and the RX adapter each add an FCS for their own representation. When the original descriptor trailer was retained as payload, the healthy control showed four ns-3 receptions and zero Rust receive reports. Stripping that slot once at the descriptor boundary restored guest delivery. The layout check is scoped to this single-element firmware profile.

Replay the [healthy](evidence/hello-healthy) and [isolated](evidence/hello-isolated) receipts with `python3 radio-poc/c3/reference/hello.py check radio-poc/c3/reference/evidence/hello-healthy` or substitute hello-isolated. Over nine simulated seconds A broadcast four times in both runs. B decoded four messages on the healthy link and zero on the isolated link.
