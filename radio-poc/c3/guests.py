# SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
# SPDX-License-Identifier: GPL-2.0-only

"""Run two C3 firmware instances over loopback, saving guest UARTs and netdev frames."""
import argparse
import hashlib
import asyncio
import json
from medium import Medium
import struct
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
async def experiment(args):
    if args.trace_pc and hashlib.sha256(args.flash.read_bytes()).hexdigest() != "616f891d05fa53a0d5eaa290083e7df313d81e81dbed360e80f2711491b93dbe":
        raise ValueError("Callback PC instrumentation is specific to the documented image")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    stopping = False
    clients = {}
    servers = []
    procs = []
    logs = []
    tasks = []
    origin = time.monotonic()
    trace = (out / "frames.jsonl").open("w")
    medium = Medium(args.radio, clients, out, args.drop_ack) if args.radio else None
    if medium: await medium.start()
    async def connection(i, reader, writer):
        clients[i] = writer
        try:
            while True:
                length, = struct.unpack(">I", await reader.readexactly(4))
                if not 14 <= length <= 2048:
                    raise ValueError(f"bad netdev length {length}")
                frame = await reader.readexactly(length)
                record = {"host_ms": round((time.monotonic()-origin)*1000, 3), "src": i,
                          "frame": frame.hex(), "forwarded": False}
                if medium:
                    record["submitted_to_radio"] = medium.submit(i,frame)
                elif 1-i in clients and not (args.drop_ack and frame[13] == 0x1d):
                    clients[1-i].write(struct.pack(">I", length)+frame)
                    await clients[1-i].drain()
                    record["forwarded"] = True
                trace.write(json.dumps(record)+"\n")
                trace.flush()
        except (asyncio.IncompleteReadError, ConnectionResetError):
            if not stopping:
                raise
        finally:
            clients.pop(i,None)
            writer.close()
    def handler(i):
        def start(r,w):
            tasks.append(asyncio.create_task(connection(i,r,w)))
        return start
    try:
        for i in range(2):
            server = await asyncio.start_server(handler(i),"127.0.0.1",0)
            servers.append(server)
            port = server.sockets[0].getsockname()[1]
            efuse = bytearray(1024)
            efuse[38]=12
            efuse[24:30]=bytes([2,0,0,0,0,i+1])[::-1]
            ef = out/f"node{i}.efuse"
            ef.write_bytes(efuse)
            log = (out/f"node{i}.log").open("wb")
            logs.append(log)
            procs.append(await asyncio.create_subprocess_exec(
                str(args.boot.resolve()), str(args.lib.resolve()), "-M","esp32c3-picsimlab","-L",str(args.rom.resolve()),
                "-display","none","-monitor","none","-serial","null","-drive",f"file={args.flash.resolve()},if=mtd,format=raw,snapshot=on",
                "-drive",f"file={ef},if=none,format=raw,id=efuse","-global","driver=nvram.esp32c3.efuse,property=drive,value=efuse",
                *(["-d","in_asm,cpu,nochain","-dfilter",args.trace_pc,"-D",str(out/f"node{i}.cpu")] if args.trace_pc else []),
                "-nic",f"socket,model=esp32c3_wifi,id=u1,connect=127.0.0.1:{port}", stdout=log,stderr=log))
        await asyncio.sleep(args.seconds)
        for p in procs:
            if p.returncode is not None:
                raise RuntimeError(f"guest exited early ({p.returncode})")
    finally:
        stopping = True
        for p in procs:
            if p.returncode is None: p.terminate()
        for p in procs:
            try: await asyncio.wait_for(p.wait(),2)
            except asyncio.TimeoutError:
                p.kill()
                await p.wait()
        for server in servers:
            server.close()
            await server.wait_closed()
        await asyncio.gather(*tasks)
        for log in logs: log.close()
        trace.close()
        if medium: await medium.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for arg in ["boot","lib","rom","flash","out"]: parser.add_argument("--"+arg,type=Path,required=True)
    parser.add_argument("--seconds",type=int,default=18)
    parser.add_argument("--trace-pc",help="QEMU address filter for callback instrumentation")
    parser.add_argument("--radio",type=Path)
    parser.add_argument("--drop-ack",action="store_true")
    asyncio.run(experiment(parser.parse_args()))
