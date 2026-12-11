# SPDX-License-Identifier: BSD-3-Clause
"""Build a pinned Rust Hello firmware and check the two-node AESOP pilot."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

REVISION = "32c61caae0e26ff68bd759b799bef35152098d2f"
NODES = {"A": "02:00:00:00:00:01", "B": "02:00:00:00:00:02"}
PROFILE = "rust-hello-v1"


def without_fcs_slot(frame):
    # Single vendor element from the pinned Hello image. Validate its declared
    # length before stripping the trailing slot; a changed frame format fails closed.
    if (len(frame) < 43 or frame[24:28] != bytes.fromhex("7f18fe34")
            or frame[32] != 221 or len(frame) != 34 + frame[33] + 4):
        raise ValueError("unexpected Hello action frame layout")
    return frame[:-4]


PROTOCOL_NODES = {"hello": NODES, "coap-confirmable": NODES,
                  "flooding": {**NODES, "C": "02:00:00:00:00:03"}}


def build(repo, out, protocol):
    nodes = PROTOCOL_NODES[protocol]
    out.mkdir(parents=True, exist_ok=False)
    archive = out / "source.tar"
    with archive.open("wb") as stream:
        subprocess.run(["git", "-C", repo, "archive", REVISION], stdout=stream, check=True)
    src = out / "source"
    with tarfile.open(archive) as tree:
        tree.extractall(src, filter="data")
    archive.unlink()
    component = src / "espnow/wisim"
    rows = []
    for name, mac in nodes.items():
        octets = ", ".join("0x" + byte for byte in mac.split(":"))
        rows.append(f"    {{'{name}', {{{octets}}}}},")
    (component / "node_table.c").write_text(
        '#include "node_table.h"\nconst wisim_peer_t WISIM_PEERS[] = {\n'
        + "\n".join(rows) + '\n};\nconst size_t WISIM_PEERS_COUNT = sizeof(WISIM_PEERS)/sizeof(*WISIM_PEERS);\n')
    # Capture the deadline immediately before arming, and service at the dispatcher.
    # The null-context callback initializes the Rust runner and has no protocol timer ID.
    source = component / "wisim.c"
    code = source.read_text()
    timer_logs = [
        ("    if (esp_timer_start_once", '    if (arg) printf("AESOP arm %lld %lu\\n", (long long)esp_timer_get_time(), (unsigned long)delay_ms);\n'),
        ("            if (ev.timer.cb)", '            if (ev.timer.arg) printf("AESOP service %lld\\n", (long long)esp_timer_get_time());\n'),
    ]
    for anchor, log in timer_logs if protocol != "coap-confirmable" else []:
        if code.count(anchor) != 1:
            raise ValueError("unexpected timer adapter source")
        code = code.replace(anchor, log + anchor)
    if protocol == "flooding":
        for func in ("broadcast", "unicast"):
            anchor = "    if (len > WISIM_MAX_PAYLOAD) return -1;"
            start = code.index(anchor, code.index("int wisim_" + func + "("))
            code = code[:start] + f'    wisim_log("AESOP {func} len=%u", (unsigned)len);\n' + code[start:]
    source.write_text(code)
    project = src / "examples/firmware"
    subprocess.run(["idf.py", "-D", "IDF_TARGET=esp32c3", "-D", f"PROTOCOL={protocol}", "build"], cwd=project, check=True)
    image = out / f"{protocol}.bin"
    # Merge at the offsets chosen by this build, padding to the configured flash size.
    args = json.loads((project / "build/flasher_args.json").read_text())
    flash = bytearray(b"\xff" * (int(args["flash_settings"]["flash_size"].removesuffix("MB")) << 20))
    end = 0
    for addr, name in sorted(args["flash_files"].items(), key=lambda item: int(item[0], 0)):
        offset = int(addr, 0)
        data = (project / "build" / name).read_bytes()
        if offset < end or offset + len(data) > len(flash):
            raise ValueError("flash image layout")
        end = offset + len(data)
        flash[offset:end] = data
    image.write_bytes(flash)
    (out / f"{protocol}.json").write_text(json.dumps(dict(profile=f"rust-{protocol}-v1", revision=REVISION, nodes=nodes,
        sha256=hashlib.sha256(flash).hexdigest()), indent=2) + "\n")


def check(folder):
    config = json.loads((folder / "config.json").read_text())
    if config.get("profile") != PROFILE:
        raise ValueError("expected Rust Hello capture")
    sends = receives = 0
    deadlines = []
    for node, name in enumerate(NODES):
        uart = (folder / f"node{node}.log").read_text(errors="replace")
        if f"this board is NID '{name}' (MAC {NODES[name]})".lower() not in uart.lower():
            raise ValueError(f"{name}: identity missing")
        if re.search(r"Guru Meditation|abort\(\)|wisim rejected|initialization failed", uart, re.I):
            raise ValueError(f"{name}: firmware error")
        reports = re.findall(r"\[([AB])\] (broadcast hi|got 'hi' from [AB])", uart)
        for who, report in reports:
            if who != name or (name, report) not in {("A","broadcast hi"),("B","got 'hi' from A")}:
                raise ValueError("unexpected Hello report")
            if name == "A": sends += 1
            else: receives += 1
        pending = None
        for kind, timestamp, delay in re.findall(r"AESOP (arm|service) (\d+)(?: (\d+))?", uart):
            t = int(timestamp)
            if name != "A": raise ValueError("B scheduled Hello")
            if kind == "arm":
                if pending is not None or int(delay) != (2000 if deadlines else 1000):
                    raise ValueError("wrong Hello timer")
                pending = t + int(delay)*1000
            else:
                if pending is None or t < pending: raise ValueError("early or unarmed service")
                deadlines.append({"deadline_us":pending,"service_us":t})
                pending = None
    rows = [json.loads(line) for line in (folder/"events.jsonl").read_text().splitlines()]
    tx = [r for r in rows if r["kind"]=="descriptor"]
    rx = [r for r in rows if r["kind"]=="rx"]
    # IDs are per sender and independent of reusable DMA addresses.
    sent = {(r["node"], r["descriptor_id"]) for r in tx}
    if len(sent) != len(tx):
        raise ValueError("repeated Hello transmit descriptor ID")
    wanted = Counter() if config["disable_a_to_b"] else Counter(sent)
    observed = Counter((r["src"], r["descriptor_id"]) for r in rx)
    if observed != wanted:
        raise ValueError(f"Hello reception IDs: missing={dict(wanted - observed)}, "
                         f"extra={dict(observed - wanted)}")
    expected = 0 if config["disable_a_to_b"] else sends
    if (sends < 3 or len(deadlines)!=sends or len(tx)!=sends or len(rx)!=expected or receives!=expected
            or any(r["node"]!=0 or bytes.fromhex(r["mpdu"])[4:10]!=b"\xff"*6 for r in tx)
            or any(r["node"]!=1 or r["src"]!=0 for r in rx)):
        raise ValueError(f"inconsistent Hello evidence: sends={sends}, services={len(deadlines)}, "
                         f"descriptors={len(tx)}, radio_rx={len(rx)}, app_rx={receives}")
    return dict(sends=sends, receives=receives, timers=deadlines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    builder = commands.add_parser("build")
    builder.add_argument("--protocol", choices=PROTOCOL_NODES, default="hello")
    builder.add_argument("repo", type=Path)
    builder.add_argument("out", type=Path)
    commands.add_parser("check").add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "build": build(args.repo.resolve(), args.out.resolve(), args.protocol)
    else: print(json.dumps(check(args.folder), indent=2))
