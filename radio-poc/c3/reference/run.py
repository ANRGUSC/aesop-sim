# SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
# SPDX-License-Identifier: BSD-3-Clause

"""Bounded-quantum reference scheduler for the pinned C3 firmware and host ABI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
from contextlib import ExitStack

import hello
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from placement import placement_header

QEMU = "1c80b80943931aa9b30708a3a8b0c8404fc3002bc7d0c1bac07dd15ee9fef7b2"
FLASH = "616f891d05fa53a0d5eaa290083e7df313d81e81dbed360e80f2711491b93dbe"


def experiment(args):
    digest = FLASH
    args.profile = "esp-idf-sample"
    args.revision = None
    nodes = hello.NODES
    if args.firmware_manifest:
        manifest = json.loads(args.firmware_manifest.read_text())
        profiles = {f"rust-{slug}-v1": table for slug,table in hello.PROTOCOL_NODES.items()}
        nodes = profiles.get(manifest["profile"])
        if not nodes or manifest["revision"] != hello.REVISION or manifest["nodes"] != nodes:
            raise ValueError("unsupported firmware profile")
        args.profile, args.revision, digest = manifest["profile"], manifest["revision"], manifest["sha256"]
    addresses = [bytes.fromhex(mac.replace(":", "")) for mac in nodes.values()]
    count = len(nodes)
    coap = args.profile == "rust-coap-confirmable-v1"
    if args.disable_b_to_c and count != 3: raise ValueError("B-C link requires three nodes")
    if args.drop_first_coap_ack and not coap: raise ValueError("CoAP ACK fault requires CoAP")
    offsets = [(count-1-i if coap else i)*args.stagger_us for i in range(count)]
    args.boot_offsets_us = offsets
    args.flash_sha256 = digest
    for path, digest in [(args.lib,QEMU),(args.flash,digest)]:
        if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError(f"unsupported image: {path}")
    if args.tick_us<=0 or args.seconds<=0:
        raise ValueError("positive time required")
    if args.stagger_us<0 or args.stagger_us%args.tick_us:
        raise ValueError("boot stagger must be a nonnegative multiple of the quantum")
    args.out.mkdir(parents=True,exist_ok=False)
    with ExitStack() as stack:
        (args.out/"config.json").write_text(json.dumps({k:v for k,v in vars(args).items() if not isinstance(v,Path)}))
        def launch(cmd, **kw):
            p=subprocess.Popen(cmd,**kw)
            def stop():
                if p.poll() is None: p.kill()
                p.wait()
            stack.callback(stop)
            return p
        opts={"good":[],"first":["--lose-first-ack"],"all":["--lose-ack"]}[args.fault]
        if args.placement:
            import yaml
            if args.disable_a_to_b or args.disable_b_to_c:
                raise ValueError("directed cut flags require matrix mode")
            scenario = yaml.safe_load(args.placement.read_text())["scenario"]
            header = placement_header(scenario, list(nodes), 0)
            (args.out / "radio-input.txt").write_text(header)
            (args.out / "placement.yaml").write_text(args.placement.read_text())
            opts.insert(0, "--placement")
        else:
            matrix = [[0 if i==j else 65 if abs(i-j)==1 else 200 for j in range(count)] for i in range(count)]
            if args.disable_a_to_b: matrix[0][1] = 200
            if args.disable_b_to_c: matrix[1][2] = 200
            header = f"41 {count} 0\n" + "".join(" ".join(map(str,row))+"\n" for row in matrix)
        radio=launch([args.radio,"--live",*opts,"--one-attempt"],stdin=-1,stdout=-1,text=True)
        radio.stdin.write(header)
        radio.stdin.flush()
        if not radio.stdout.readline().startswith("time_us") or radio.stdout.readline()!="READY\n":
            raise RuntimeError("radio handshake")
        guests=[]; pipes=[]
        for node in range(count):
            parent,child=socket.socketpair()
            stack.callback(parent.close)
            efuse=bytearray(1024)
            efuse[38]=12
            efuse[24:30]=addresses[node][::-1]
            ef=args.out/f"{node}.efuse"
            ef.write_bytes(efuse)
            log=stack.enter_context((args.out/f"node{node}.log").open("wb"))
            with child:
                guests.append(launch([args.boot,args.lib,"-M","esp32c3-picsimlab","-L",args.rom,
                    "-display","none","-monitor","none","-serial","null","-nic","user,model=esp32c3_wifi",
                    "-rtc","base=2020-01-01T00:00:00,clock=vm","-seed",str(node+41),
                    "-icount","shift=3,sleep=off","-drive",f"file={args.flash},if=mtd,format=raw,snapshot=on",
                    "-drive",f"file={ef},if=none,format=raw,id=efuse","-global","driver=nvram.esp32c3.efuse,property=drive,value=efuse",
                    *(["-d","in_asm,cpu,nochain","-dfilter","0x4200834e+2","-D",str(args.out/f"node{node}.cpu")] if args.profile=="esp-idf-sample" else [])],
                    env=dict(os.environ,C3_FD=str(child.fileno()),C3_SEED=str(node+41),C3_TICK_NS=str(1000*args.tick_us)),
                    pass_fds=[child.fileno()],stdout=log,stderr=log))
            pipes.append(stack.enter_context(parent.makefile("r",encoding="ascii")))
        # Writes go through independent unbuffered sockets. Keep both guests paused
        # while recording the complete batch at a boundary.
        trace=stack.enter_context((args.out/"events.jsonl").open("w", buffering=1))
        def event(**fields):
            print(json.dumps(fields),file=trace)
        writes=[]
        # Duplicate each file descriptor for commands on the same full-duplex socket.
        for p in pipes:
            writes.append(stack.enter_context(os.fdopen(os.dup(p.fileno()),"w",buffering=1)))
        serial=0; requests={}; failed=[None]*count; last_admit=[None]*count; delivered={}
        dropped_ack = False
        for t in range(0,args.seconds*1000000+1,args.tick_us):
            batch=[]
            for node,pipe in enumerate(pipes):
                offset=offsets[node]
                if t<offset: continue
                for line in pipe:
                    fields=line.split()
                    if fields[0]=="B":
                        if int(fields[1])!=1000*(t-offset) or not 0<=int(fields[2])-1000*(t-offset)<=min(10000,100*args.tick_us):
                            raise RuntimeError(f"clock mismatch {node} {t} {line}")
                        if int(fields[2])!=int(fields[1]):
                            event(kind="timer_slip",node=node,us=t,ns=int(fields[2])-int(fields[1]))
                        break
                    if fields[0]=="IRQ":
                        event(kind="irq",node=node,descriptor_id=int(fields[1]),ok=int(fields[2]),ns=int(fields[3])+1000*offset)
                    elif fields[0]=="TX":
                        local,ns=int(fields[1]),int(fields[2])+1000*offset
                        frame=bytes.fromhex(fields[6]); dest=frame[4:10]
                        if dest!=b"\xff"*6 and dest not in addresses: raise ValueError(dest)
                        # This IDF profile puts a four-byte FCS slot in TX DMA.
                        # ns-3 and adapter.c each supply the FCS at their own boundary.
                        air_frame = hello.without_fcs_slot(frame) if args.firmware_manifest else frame
                        batch.append((ns,node,local,air_frame,dest))
                        event(kind="descriptor",node=node,descriptor_id=local,ns=ns,desc=fields[3],buf=fields[4],
                              channel=int(fields[5]),mpdu=frame.hex())
                    else: raise ValueError(line)
                else: raise RuntimeError(f"guest {node} exited at {t}; inspect UART")
            # Advance medium through t using only requests committed previously.
            # Newly discovered guest transmissions enter ns-3 at rounded-up boundary t.
            if t:
                radio.stdin.write(f"until {t}\n")
                radio.stdin.flush()
                for line in radio.stdout:
                    if line=="DONE\n": break
                    stamp,node,kind,key=line.strip().split(",")
                    node=int(node); key=int(key)
                    src,local,frame,original,retry=requests[key]
                    event(kind=kind,radio_us=int(stamp),boundary_us=t,node=node,key=key,descriptor_id=local,src=src)
                    if kind=="rx":
                        if delivered.get((src,node))==original:
                            event(kind="duplicate_filtered",node=node,key=key,src=src)
                        else:
                            delivered[src,node]=original
                            if (args.drop_first_coap_ack and not dropped_ack and src==1 and node==0
                                    and frame[39:] == bytes.fromhex("d1020700")):
                                event(kind="coap_ack_withheld",node=node,src=src,key=key)
                                dropped_ack = True
                                continue
                            raw=bytearray(frame)
                            if retry: raw[1]|=8
                            writes[node].write(f"RX {raw.hex()}\n")
                    if kind=="failed": failed[src]=frame
                    if kind in ("acked","broadcast_done"): failed[src]=None
                    if kind in ("failed","acked","broadcast_done"):
                        writes[src].write(f"ENDTX {local} {int(kind!='failed')}\n")
                else: raise RuntimeError("radio stopped")
            for ns,node,local,frame,dest in sorted(batch):
                serial+=1
                peer=-1 if dest==b"\xff"*6 else addresses.index(dest)
                if frame[0]!=0xd0 or dest==addresses[node]: raise RuntimeError("unsupported descriptor")
                if ns>1000*t: raise RuntimeError("guest submitted beyond current boundary")
                retry=failed[node]==frame
                original=last_admit[node] if retry else serial
                last_admit[node]=original
                requests[serial]=(node,local,frame,original,retry)
                verb="retry" if retry else "frame"
                radio.stdin.write(f"{verb} {node} {peer} {serial} {frame[24:].hex()}\n")
                event(kind="admit",key=serial,node=node,descriptor_id=local,us=t,retry=retry)
            radio.stdin.flush()
            last=t+args.tick_us>args.seconds*1000000
            for node,w in enumerate(writes):
                if last or t>=offsets[node]: w.write("END\n" if last else "GO\n")
        if any(p.wait(timeout=10) for p in guests): raise RuntimeError("guest failed")
        radio.stdin.close()
        if radio.wait(timeout=10): raise RuntimeError("radio failed")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ["boot","lib","rom","flash","radio","out"]:
        p.add_argument("--"+arg,type=lambda s:Path(s).resolve(),required=True)
    p.add_argument("--placement", type=Path)
    p.add_argument("--firmware-manifest", type=Path)
    p.add_argument("--drop-first-coap-ack", action="store_true")
    p.add_argument("--disable-b-to-c", action="store_true")
    p.add_argument("--disable-a-to-b", action="store_true")
    p.add_argument("--fault",choices=["good","first","all"],default="good")
    p.add_argument("--stagger-us",type=int,default=20000)
    p.add_argument("--tick-us",type=int,default=200)
    p.add_argument("--seconds",type=int,default=12)
    experiment(p.parse_args())
