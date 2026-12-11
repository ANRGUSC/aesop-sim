# SPDX-License-Identifier: BSD-3-Clause
"""Check the finite firmware traces for the flooding and CoAP fixtures."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from hello import PROTOCOL_NODES, REVISION


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(folder):
    config = json.loads((folder / "config.json").read_text())
    protocol = config["profile"].removeprefix("rust-").removesuffix("-v1")
    require(protocol in ("flooding", "coap-confirmable") and config["revision"] == REVISION, "wrong firmware")
    logs = []
    for i, (name, mac) in enumerate(PROTOCOL_NODES[protocol].items()):
        log = (folder / f"node{i}.log").read_text(errors="replace")
        require(f"this board is NID '{name}' (MAC {mac})" in log, f"missing node {name}")
        require(not re.search(r"Guru Meditation|abort\(\)|wisim rejected|initialization failed|stack overflow|Rebooting", log), "guest error")
        logs.append(log)
    rows = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    events = Counter(r["kind"] for r in rows)
    tx = [r for r in rows if r["kind"] == "descriptor"]
    require(len(tx) == events["attempt"] == events["irq"], "outstanding or multiply attempted descriptors")
    if protocol == "flooding":
        expected = [1, 1, int(not config["disable_b_to_c"])]
        broadcasts = [log.count("AESOP broadcast len=12") for log in logs]
        accepts = [log.count("accepted version 1 from A") for log in logs]
        require(broadcasts == accepts == expected, "unexpected flood reports or logical broadcasts")
        require([r["node"] for r in tx] == list(range(sum(expected))), "unexpected forwarders")
        require(all(bytes.fromhex(r["mpdu"])[39:-4] == b"\x02A\x01\0\0\0hello!" for r in tx), "wrong version or value")
        hops = [(r["src"], r["node"]) for r in rows if r["kind"] == "rx"]
        expected_hops = [(0,1),(1,0)] + ([(1,2),(2,1)] if expected[2] else [])
        require(Counter(hops) == Counter(expected_hops), "wrong delivery topology")
        return dict(logical_broadcasts=broadcasts, adoptions=accepts, rx_hops=hops)
    app_loss = config["drop_first_coap_ack"]
    # A reports the application attempt count directly. At the radio boundary
    # separate new submissions from byte-identical retries following a MAC failure.
    logical = [sum(r["kind"]=="admit" and r["node"]==node and not r["retry"] for r in rows)
               for node in range(2)]
    attempts = 1 + int(app_loss)
    require(logical == [attempts, attempts], "unexpected logical request or ACK count")
    require(logs[1].count("exchange 7 effect=23") == 1, "missing or repeated effect")
    require(logs[0].count(f"exchange 7 complete, attempts={attempts}") == 1, "wrong sender completion")
    require(events["coap_ack_withheld"] == int(app_loss), "wrong application fault")
    if config["fault"] == "first":
        require(events["failed"] > 0 and events["retry_backoff"] > 0, "missing MAC retry")
    else:
        require(events["failed"] == 0, "unexpected MAC failure")
    require(all(bytes.fromhex(r["mpdu"])[39:-4] == (bytes.fromhex("d10107001700") if r["node"]==0
                else bytes.fromhex("d1020700")) for r in tx), "wrong exchange bytes")
    return dict(logical_con=logical[0], logical_ack=logical[1], receiver_effects=1,
                completion_attempts=attempts, mac_attempts=events["attempt"],
                mac_failed=events["failed"], application_ack_withheld=events["coap_ack_withheld"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    print(json.dumps(check(parser.parse_args().folder), indent=2))
