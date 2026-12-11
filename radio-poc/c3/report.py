# SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
# SPDX-License-Identifier: BSD-3-Clause

"""Summarize the instrumented ESP-IDF 8fc8f3f479 example image only."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path


def summarize(folder):
    events = [json.loads(l) for l in (folder/"ns3.jsonl").read_text().splitlines()]
    result = {"ns3_events": dict(Counter(row["kind"] for row in events)), "guests":[]}
    for i in range(2):
        log = (folder/f"node{i}.log").read_text(errors="replace")
        blocks = re.split(r"(?m)^ pc +",(folder/f"node{i}.cpu").read_text())
        status = [int(m[1],16) for b in blocks if b.startswith("4200834e\n")
                  and (m:=re.search(r"x11/a1 +([0-9a-f]+)",b))]
        sends = [e for e in events if e["src"]==i and e["kind"]=="request"]
        result["guests"].append({"node":i,"espnow_init":"ESPNOW: espnow" in log,
             "unicast_application_receives": len(re.findall(r"Receive \d+th unicast data",log)),
             "callback_statuses_in_order":status,"netdev_action_requests":len(sends)})
    return result


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--expect",choices=["ack","loss"],required=True)
    args=parser.parse_args()
    r=summarize(args.folder)
    print(json.dumps(r,indent=2))
    assert all(g["espnow_init"] for g in r["guests"])
    assert any(g["unicast_application_receives"] for g in r["guests"])
    kinds=r["ns3_events"]
    # The stock sample elects one or both unicast senders after broadcast discovery.
    # Demand an actual receiving peer for the node with the relevant callback evidence.
    if args.expect=="loss":
        assert kinds.get("acked",0)==0 and kinds.get("failed",0)>0
        assert any(1 in g["callback_statuses_in_order"] and r["guests"][1-g["node"]]["unicast_application_receives"]
                   for g in r["guests"])
    else:
        assert kinds.get("acked",0)>0 and kinds.get("failed",0)==0
        assert all(1 not in g["callback_statuses_in_order"] for g in r["guests"])
        assert all(0 in g["callback_statuses_in_order"] for g in r["guests"])
