# SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
# SPDX-License-Identifier: GPL-2.0-only

"""Wall-paced bridge for the PICSimLab C3 pseudo-Ethernet action frame format."""
import asyncio
import json
import struct
import time


class Medium:
    def __init__(self, path, clients, out, lose_ack):
        self.path, self.clients, self.out, self.lose_ack = path, clients, out, lose_ack
        self.pending = {}
        self.serial = 0
        self.mac = [bytes([2,0,0,0,0,i+1]) for i in range(2)]

    async def start(self):
        flags = ["--lose-ack"] if self.lose_ack else []
        self.proc = await asyncio.create_subprocess_exec(str(self.path.resolve()), "--live", *flags,
                      stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        self.proc.stdin.write(b"41 2 0\n0 65\n65 0\n")
        await self.proc.stdin.drain()
        await self.proc.stdout.readline()  # CSV header
        if await self.proc.stdout.readline() != b"READY\n":
            raise RuntimeError("radio initialization failed")
        self.trace = (self.out/"ns3.jsonl").open("w")
        self.origin = time.monotonic_ns()
        self.runner = asyncio.create_task(self.pump())

    def submit(self, i, frame):
        # The fork's peer ACKs are ignored; only the ns-3 ACK outcome goes back.
        if frame[13] != 0x0d or frame[12]&0xe0 != 0xa0:
            return False
        if frame[:6]==b'\xff'*6:
            dst=-1
        elif frame[:6]==self.mac[1-i]:
            dst=1-i
        else:
            return False
        self.serial += 1
        self.pending[self.serial]=(i,frame)
        self.proc.stdin.write(f"frame {i} {dst} {self.serial} {frame[14:].hex()}\n".encode())
        return True

    def emit(self,node,frame):
        if node in self.clients:
            self.clients[node].write(struct.pack(">I",len(frame))+frame)

    async def pump(self):
        while True:
            await asyncio.sleep(.0005)
            until = (time.monotonic_ns()-self.origin)//1000
            self.proc.stdin.write(f"until {until}\n".encode())
            await self.proc.stdin.drain()
            finished = []
            while True:
                line = await self.proc.stdout.readline()
                if line==b"DONE\n": break
                if not line: raise RuntimeError("ns-3 radio exited")
                us,node,kind,seq=line.decode().strip().split(",")
                node,seq=int(node),int(seq)
                src,frame=self.pending[seq]
                event={"sim_us":int(us),"node":node,"kind":kind,"id":seq,"src":src}
                self.trace.write(json.dumps(event)+"\n")
                if kind=="rx":
                    self.emit(node,frame)
                elif kind=="acked":
                    self.emit(src,frame[6:12]+frame[:6]+bytes([0xa0|(frame[12]&15),0x1d]))
                if kind in {"acked", "failed"}:
                    finished.append(seq)
                # Broadcast RX can follow TX-end: retain broadcasts until the run ends.
            self.trace.flush()
            for seq in finished:
                self.pending.pop(seq, None)

    async def close(self):
        self.runner.cancel()
        try: await self.runner
        except asyncio.CancelledError: pass
        finally:
            self.proc.stdin.close()
            await self.proc.wait()
            self.trace.close()
