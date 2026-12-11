# Two real C3 firmware guests on a packet-level radio

Two independent RISC-V guests boot the same upstream flash image, each with its own station MAC and copy-on-write flash. Their ESP-IDF/FreeRTOS example discovers peers by broadcast and sends unicasts. The headless loader supplies PICSimLab host callbacks and captures UART0. Loopback sockets transport the fork's pseudo-Ethernet frames; the sockets themselves supply no wireless behavior.

In radio mode the bridge passes the guest-produced action body (opaque, including any protection material and fork padding) to the running ns-3 MAC, with a host-only request tag. ns-3 uses mapped simulated MAC addresses and an ordinary management-action header. On ns-3 RX it delivers the original pseudo-frame to the other guest. On ns-3 ACK success it injects a fork-format ACK; native peer-generated ACKs are filtered. Failure is expressed by silence and the fork's own timeout. Model and guest status are observed separately. Protected payloads are passed through; this experiment does not model cryptography, all over-the-air header bits, accurate frame lengths, or radio security.

## Reproduce on x86-64 Linux

Build the radio as described in the parent README. You need GCC, Python 3, dpkg-deb, and libfdt.so.1 on the dynamic loader path (e.g., Debian libfdt1). The Ubuntu 24.04 PICSimLab build below ran on Debian 13. The bootstrap below downloads components privately to your local machine.
```sh
# Starting in radio-poc/
ROOT="$PWD"
mkdir -p /tmp/c3-demo
cd /tmp/c3-demo
curl -fL -o picsim.deb https://github.com/lcgamboa/picsimlab/releases/download/latestbuild/PICSimLab_0.9.3_261206_Ubuntu_24.04.5_LTS_amd64.deb
echo 'b0521fd9b9df1e66cec7c9783887926dbe0fca634ad532e8c28212a57ce5280d  picsim.deb' | sha256sum -c -
dpkg-deb -x picsim.deb app
q="$PWD/app/usr/lib/picsimlab/qemu"
curl -fL -o guest.bin https://raw.githubusercontent.com/lcgamboa/picsimlab_examples/f0001ba453335e3474a26ca931221cc2ad608481/examples/unpacked/board_ESP32_C3_DevKitC_02/ESP32-C3/ESP-NOW/mdump_ESP32_C3_DevKitC_02_ESP32-C3.bin
echo '616f891d05fa53a0d5eaa290083e7df313d81e81dbed360e80f2711491b93dbe  guest.bin' | sha256sum -c -
gcc "$ROOT/c3/boot.c" -ldl -o boot
for mode in good loss; do
  flag=""
  if [ "$mode" = loss ]; then flag="--drop-ack"; fi
  python3 "$ROOT/c3/guests.py" --boot ./boot --lib "$q/libqemu-riscv32.so" \
    --rom "$q/fw" --flash guest.bin --radio "$ROOT/radio" --out "$mode" \
    --trace-pc 0x4200834e+2 $flag
done
python3 "$ROOT/c3/report.py" good --expect ack
python3 "$ROOT/c3/report.py" loss --expect loss
```
The mutable latestbuild location may drop older assets. Verify the hash, use an authorized archived copy or requalify a newer build. Output folders must be new. To isolate emulator integration from the packet model, omit --radio for loopback transport. The original upstream example uses a multicast socket; loopback TCP avoids requiring a multicast-capable network interface.

## What the observations mean

At the identified flash-image hash, the example's send callback starts at guest PC 0x4200834e. Its first basic blocks check the destination pointer, copy six destination bytes, and store the second argument as the send status before enqueueing the event. The two error branches reference this function's distinct 'Send cb arg error' and 'Send send queue fail' literals. This agrees with the source in ESP-IDF revision 8fc8f3f479 at examples/wifi/espnow/main/espnow_example_main.c. The callback-entry a1 register therefore gives the actual status (0 success, 1 failure). The report counts entry PC only, never later registers after reuse. This was observed through QEMU instruction tracing without patching the firmware. UART contains the receive notifications. Included evidence uses reduced CPU logs recording just PC and a1; raw runtime traces can be regenerated with the commands above.

In the loss fixture the post-reception ns-3 error model discards zero-body MPDUs; for the small two-node non-QoS, no-RTS action-only fixture these are ACKs. This is a controlled fault, not calibrated reverse-direction RF loss. Gate checks require application-level unicast reception on the peer of a node with an observed failed send callback, plus final ns-3 drops and no ns-3 ACK successes. Status counts are per run; aggregate traces do not uniquely pair every firmware callback with a single application publication.

Host pacing and virtual time are separate. Guests run independently and ns-3 is advanced in wall-paced quanta. The stock NIC retains both its ACK deadline and guest-side retry behavior; ns-3 can also retry. Repeated application receives are present even in the good-link sample. Do not use these counts to estimate physical delivery rate, energy, retry limits, deadlines or BCP performance. A robust backend should separate descriptor admission/completion, move radio retry ownership to one side, return terminal status tied to the guest descriptor, and synchronize guest clocks. Requests still outstanding when the capture ends are censored. This test exercised an ESP-IDF C image. The ANRG Rust image, three-board calibration and S3 remain separate work.

## Known timing regression

A parallel-loaded control capture produced 80 ns-3 ACK successes, zero modeled terminal drops and one actual guest failure callback. This is retained under evidence/loaded-good. A separate healthy control passed. The loaded control also reset the socket during shutdown; the runner now handles that shutdown path. We do not attribute the callback discrepancy solely to the 10 ms timeout without descriptor-level evidence. A guest can perform lower-layer retransmissions while the backend separately retries, and the fork's ACK representation carries no host request ID. The strict control test is intentionally preserved so regressions remain visible. Do not infer exactly-once delivery or a one-to-one mapping between host frames and application send calls.

When libfdt1 is unavailable, this run used an isolated locally built libfdt:
```sh
git clone https://github.com/dgibson/dtc dtc
git -C dtc checkout d6c37926ff8e4d15c1aaaf2b6f1147e78cedc7c3
(cd dtc && cc -fPIC -shared -Ilibfdt libfdt/*.c -Wl,-soname,libfdt.so.1 -o ../libfdt.so.1)
export LD_LIBRARY_PATH="$PWD${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
```
