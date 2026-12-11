# SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
# SPDX-License-Identifier: BSD-3-Clause

"""Validate a closed-loop capture and emit a machine-readable, compact receipt."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import re


def inspect(folder, case):
    config=json.loads((folder/"config.json").read_text())
    rows=[json.loads(s) for s in (folder/"events.jsonl").read_text().splitlines()]
    counts=Counter(r["kind"] for r in rows)
    desc={}; ids={}; radio=defaultdict(list); irq={}; callbacks=[]; app_rx=[]
    for r in rows:
        k=r["kind"]
        if k=="descriptor":
            key=(r["node"],r["descriptor_id"])
            assert key not in desc
            desc[key]=r
        elif k=="admit":
            key=(r["node"],r["descriptor_id"])
            assert r["key"] not in ids and key in desc
            ids[r["key"]]=key
        elif k=="irq":
            key=(r["node"],r["descriptor_id"])
            assert key not in irq
            irq[key]=r
        elif "radio_us" in r:
            assert ids[r["key"]]==(r["src"],r["descriptor_id"])
            radio[ids[r["key"]]].append(r)
    for key,sequence in radio.items():
        kinds=[r["kind"] for r in sequence]
        assert kinds.count("attempt")==1
        terminals=[r for r in sequence if r["kind"] in {"acked","failed","broadcast_done"}]
        assert len(terminals)<=1
        if terminals:
            t=terminals[0]
            assert irq[key]["ok"]==(t["kind"]!="failed") and irq[key]["ns"]>=1000*t["radio_us"]
    for n in (0,1):
        uart=(folder/f"node{n}.log").read_text(errors="replace")
        assert "ESPNOW: espnow" in uart
        app_rx.append(re.findall(r"Receive (\d+)th unicast data",uart))
        cpu=(folder/f"node{n}.cpu").read_text()
        for b in re.split(r"(?m)^ pc +",cpu):
            if not b.startswith("4200834e\n"): continue
            match=re.search(r"C3_TRACE descriptor=(\d+) ns=(\d+)",b)
            assert match, "missing callback correlation"
            local,ns=map(int,match.groups())
            status=int(re.search(r"x11/a1 +([0-9a-f]+)",b)[1],16)
            # The driver can stage the next descriptor before dispatching a previous
            # application callback. Match its destination pointer and completed IRQ.
            arg=int(re.search(r"x10/a0 +([0-9a-f]+)",b)[1],16)
            ns+=1000*n*config["stagger_us"]
            candidates=[(r["ns"],key[1]) for key,r in irq.items() if key[0]==n
                        and key[1]<=local and r["ns"]<=ns and int(desc[key]["buf"],16)+4==arg]
            stamp,matched=max(candidates)
            assert (status==0)==bool(irq[n,matched]["ok"])
            assert not any(c[:2]==(n,matched) for c in callbacks)
            callbacks.append((n,matched,ns,status))
    assert ids and len(irq)==sum(counts[k] for k in ("acked","failed","broadcast_done"))
    if case=="sync":
        assert not counts["rx"] and counts["broadcast_done"]>=4
        stamps=Counter(r["radio_us"] for r in rows if r["kind"]=="attempt")
        assert all(n==2 for n in stamps.values())
    else:
        assert any(app_rx) and callbacks
        if case=="good": assert counts["acked"]>0 and counts["failed"]==0
        if case=="first":
            assert counts["failed"] and counts["acked"] and counts["duplicate_filtered"]
            for k,seq in radio.items():
                if not any(r["kind"]=="failed" for r in seq): continue
                following=(k[0],k[1]+1)
                assert desc[k]["desc"]==desc[following]["desc"] and desc[k]["mpdu"]==desc[following]["mpdu"]
                assert any(r["kind"]=="acked" for r in radio[following])
                assert any((n,id)==following and s==0 for n,id,_,s in callbacks)
        if case=="all": assert counts["failed"] and counts["acked"]==0 and any(c[3]==1 for c in callbacks)
    # Exclude incidental timer-boundary diagnostic rows; compare them separately.
    payload=json.dumps([r for r in rows if r["kind"]!="timer_slip"]+[callbacks,app_rx],sort_keys=True)
    return dict(case=case,events=dict(counts),callbacks=callbacks,application_receives=app_rx,
                open_descriptors=len(desc)-len(irq),max_timer_slip_ns=max([0]+[r["ns"] for r in rows if r["kind"]=="timer_slip"]),
                replay_sha256=hashlib.sha256(payload.encode()).hexdigest())


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("case",choices=["good","first","all","sync"])
    args=p.parse_args()
    print(json.dumps(inspect(args.folder,args.case),indent=2))
