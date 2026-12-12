// SPDX-License-Identifier: BSD-3-Clause
//! Closed-loop adapter for radio-poc/radio.cc (--live --placement).
//! The Rust protocol API has a millisecond clock. The ns-3 Wi-Fi PHY and
//! MAC run continuously between boundaries, retaining their own event times.
use protocol_api::{Action, Event, NodeId, Protocol, TimerId, MAX_PACKET_LEN};
use std::collections::BTreeMap;
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::process::{Command, Stdio};

struct Frame {
    from: NodeId,
    to: Option<NodeId>,
    bytes: Vec<u8>,
}

impl Frame {
    // ESP-IDF v5.2 ESP-NOW v1 vendor-specific action body, as in RadioMac::SendAction.
    // https://docs.espressif.com/projects/esp-idf/en/v5.2/esp32c3/api-reference/network/esp_now.html#frame-format
    // The request ID occupies the nonce. Application bytes are unchanged.
    fn body(&self, key: usize) -> String {
        assert!((1..=MAX_PACKET_LEN).contains(&self.bytes.len()));
        let len = self.bytes.len() + 5;
        let mut hex = format!("7f18fe34{key:08x}dd{len:02x}18fe340401");
        for b in &self.bytes {
            use std::fmt::Write;
            write!(hex, "{b:02x}").unwrap();
        }
        hex
    }
}

struct Network {
    ids: Vec<NodeId>,
    starts: Vec<u64>,
    nodes: Vec<Box<dyn Protocol>>,
    timers: BTreeMap<u64, Vec<(usize, TimerId)>>,
    frames: Vec<Frame>,
}

impl Network {
    fn dispatch(&mut self, ms: u64, index: usize, event: Event<'_>) {
        let from = self.ids[index];
        let us = ms * 1000;
        if let Event::Timer(token) = event {
            println!("{us}\t{from}\ttimer\ttimer {token} fired");
        }
        self.nodes[index].on_timed_event(ms, event, &mut |action| match action {
            Action::SetTimer { after_ms, id } => {
                self.timers
                    .entry(ms + u64::from(after_ms.max(1)))
                    .or_default()
                    .push((index, id));
            }
            Action::Report(message) => println!("{us}\t{from}\treport\t{message}"),
            Action::Broadcast(bytes) | Action::Unicast { bytes, .. } => {
                let key = self.frames.len() + 1;
                let to = if let Action::Unicast { to, .. } = action {
                    println!("{us}\t{from}\tunicast\t-> {to} {bytes:02x?} · Request {key}");
                    Some(to)
                } else {
                    println!("{us}\t{from}\tbroadcast\tbroadcast {bytes:02x?} · Request {key}");
                    None
                };
                self.frames.push(Frame {
                    from,
                    to,
                    bytes: bytes.to_vec(),
                });
            }
        });
    }

    fn index(&self, id: NodeId) -> usize {
        self.ids
            .iter()
            .position(|&n| n == id)
            .expect("unknown demo endpoint")
    }

    fn simulate(
        &mut self,
        until: u64,
        mut tx: impl Write,
        mut rx: impl Iterator<Item = std::io::Result<String>>,
    ) {
        let read = |lines: &mut dyn Iterator<Item = std::io::Result<String>>| {
            lines
                .next()
                .expect("ns-3 exited before completing a step")
                .unwrap()
        };
        assert_eq!(read(&mut rx), "time_us,node,event,request_id");
        assert_eq!(read(&mut rx), "READY");
        let mut sent = 0;
        for ms in 0..=until {
            for i in 0..self.ids.len() {
                if self.starts[i] == ms {
                    self.dispatch(ms, i, Event::Start);
                }
            }
            // Prior interval's MAC receives have already been dispatched.
            // Submit simultaneous sends at the same clock, before advancing Wi-Fi.
            for (i, token) in self.timers.remove(&ms).unwrap_or_default() {
                self.dispatch(ms, i, Event::Timer(token));
            }
            for frame in &self.frames[sent..] {
                sent += 1;
                let src = self.index(frame.from);
                let dest = frame.to.map_or(-1, |to| self.index(to) as i32);
                writeln!(tx, "frame {src} {dest} {sent} {}", frame.body(sent)).unwrap();
            }
            if ms == until {
                // Admit final requests at the horizon without advancing the PHY.
                tx.flush().unwrap();
                drop(tx);
                for line in rx {
                    let line = line.unwrap();
                    let fields: Vec<_> = line.split(',').collect();
                    let node = self.ids[fields[1].parse::<usize>().unwrap()];
                    println!(
                        "{}\t{node}\t{}\tRequest {}",
                        fields[0], fields[2], fields[3]
                    );
                }
                return;
            }
            writeln!(tx, "until {}", (ms + 1) * 1000).unwrap();
            tx.flush().unwrap();
            let mut deliveries = Vec::new();
            loop {
                let line = read(&mut rx);
                if line == "DONE" {
                    break;
                }
                let mut fields = line.split(',');
                let us = fields.next().unwrap();
                let index: usize = fields.next().unwrap().parse().unwrap();
                let node = self.ids[index];
                let kind = fields.next().unwrap();
                let key: usize = fields.next().unwrap().parse().unwrap();
                let frame = &self.frames[key - 1];
                if kind == "rx" {
                    assert!(frame.to.is_none() || frame.to == Some(node));
                    println!(
                        "{us}\t{node}\trx\trx from {} {:02x?} · Request {key}",
                        frame.from, frame.bytes
                    );
                    if ms >= self.starts[index] {
                        deliveries.push((index, key));
                    }
                } else {
                    println!("{us}\t{node}\t{kind}\tRequest {key}");
                }
            }
            // Only an accepted MAC reception can drive the protocol. A PHY
            // attempt, ACK or broadcast completion never implies delivery.
            for (i, key) in deliveries {
                let frame = &self.frames[key - 1];
                let bytes = frame.bytes.clone();
                self.dispatch(
                    ms + 1,
                    i,
                    Event::Receive {
                        from: frame.from,
                        bytes: &bytes,
                    },
                );
            }
        }
    }
}

pub fn run(
    name: &str,
    ids: &str,
    inputs: &str,
    until: u64,
    radio: &str,
    header: &str,
    offsets: &str,
) {
    let ids: Vec<_> = ids.bytes().map(NodeId::letter).collect();
    // Echo needs an explicit participant set. Do not use the map's estimated
    // range to suppress any receiver before the PHY sees a transmission.
    let nodes = ids
        .iter()
        .zip(inputs.split(','))
        .map(|(&id, input)| {
            let peers = ids.iter().copied().filter(|&other| other != id).collect();
            super::instance(name, id, peers, input.parse().unwrap())
        })
        .collect();
    let starts: Vec<u64> = offsets.split(',').map(|v| v.parse().unwrap()).collect();
    assert_eq!(starts.len(), ids.len());
    let mut net = Network {
        starts,
        ids,
        nodes,
        timers: BTreeMap::new(),
        frames: Vec::new(),
    };
    let mut child = Command::new(radio)
        .args(["--live", "--placement"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("start ns-3 radio");
    let mut tx = BufWriter::new(child.stdin.take().unwrap());
    tx.write_all(&std::fs::read(header).unwrap()).unwrap();
    tx.flush().unwrap();
    let rx = BufReader::new(child.stdout.take().unwrap()).lines();
    net.simulate(until, tx, rx);
    assert!(child.wait().unwrap().success(), "ns-3 radio failed");
}
