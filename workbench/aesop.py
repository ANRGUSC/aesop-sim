# SPDX-License-Identifier: BSD-3-Clause
"""Local AESOP experiment worker and CLI."""

import argparse, csv, hashlib, json, os, re, shutil, subprocess, sys, time, uuid
import tempfile
import signal
import math
from itertools import combinations
from collections import Counter
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
import yaml
import zipfile

HERE = Path(__file__).resolve().parent
RADIO = HERE.parent / "radio-poc"
sys.path.insert(0, str(RADIO))
from placement import DEFAULTS, placement_header
from run import run as radio_run

# Spreadsheet-style labels keep the original A–Z node indices stable.
MAX_NODES = 256
NODE_IDS = [
    (chr(64 + i // 26) if i >= 26 else "") + chr(65 + i % 26)
    for i in range(MAX_NODES)
]

CATALOG = "hello flooding coap-confirmable aodv bcp-collection beacon-etx consensus ctp-collection distributed-snapshot echo ftsp-sync g-counter leader-election orw-forwarding paged-dissemination push-sum sixp-schedule spray-and-wait stabilizing-ring tag-aggregation trickle two-phase-commit".split()
PILOTS = {"hello": 2, "flooding": 3, "coap-confirmable": 2}
HOST = Path(os.getenv("AESOP_HOST", "espnow-sim")).resolve()
PLACED = HERE / "host-target/release/aesop-host"
# Role IDs follow espnow-protocols-rust 32c61ca sim/src/main.rs. Include E
# for spray-and-wait, the final recipient in protocols/spray-and-wait.
ROLES = {
    "hello": "AB", "coap-confirmable": "AB", "paged-dissemination": "AB",
    "sixp-schedule": "AB", "distributed-snapshot": "ABC", "stabilizing-ring": "ABC",
    "push-sum": "ABC", "tag-aggregation": "ABCD", "ctp-collection": "ABCD",
    "orw-forwarding": "ABCD", "beacon-etx": "ABCD", "bcp-collection": "ABCD",
    "two-phase-commit": "PCQR",
}
# Defaults and input bounds for the corresponding protocol constructors in host.rs.
INPUTS = {
    "consensus": ("ABCDE", [1, 0, 1, 0, 1], 0, 1),
    "two-phase-commit": ("PQR", [1, 1, 0], 0, 1),
    "leader-election": ("ABCDE", [1, 2, 3, 4, 5], 1, 100),
    "push-sum": ("ABC", [2, 4, 6], 0, 1000000),
}
BOOT = Path(os.getenv("AESOP_BOOT", "boot")).resolve()
QEMU = Path(os.getenv("AESOP_QEMU", "qemu")).resolve()
IMAGES = Path(os.getenv("AESOP_IMAGES", "images")).resolve()
RUNS = Path(os.getenv("AESOP_RUNS", "runs")).resolve()
LOCK = Lock()
ENGINE_TIMEOUT = int(os.getenv("AESOP_TIMEOUT_S", "600"))
if ENGINE_TIMEOUT <= 0:
    raise ValueError("AESOP_TIMEOUT_S must be a positive integer")


def launch(args, out):
    # The C3 coordinator starts the radio and guests in its own process group.
    with (out / "stdout.log").open("w") as stdout, (out / "stderr.log").open("w") as stderr:
        with subprocess.Popen(args, stdout=stdout, stderr=stderr, start_new_session=True) as process:
            try:
                status = process.wait(timeout=ENGINE_TIMEOUT)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise
            if status:
                raise subprocess.CalledProcessError(status, args)


def ns3_ready():
    """Exclude old simplified-only adapters after upgrading the workbench."""
    if not (RADIO / "radio").is_file() or not PLACED.is_file():
        return False
    try:
        probe = subprocess.run([PLACED, "--version"], capture_output=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0 and probe.stdout.strip() == b"aesop-host ns3-v2"


def sample(engine, protocol):
    config = dict(schema=1, engine=engine, protocol=protocol)
    if engine == "host":
        return config
    if engine in ("placed", "ns3"):
        ids = ROLES.get(protocol, "ABCDE")
        points = [[5 + i * 10, 15] for i in range(len(ids))]
        if len(ids) <= 4 or protocol == "spray-and-wait":
            points = [[15, 8], [23, 16], [15, 16], [23, 8], [32, 8]]
        if protocol == "two-phase-commit":
            points = [[12, 15], [22, 15], [32, 15], [22, 25]]
        config.update(seconds=16, seed=41, positions=dict(zip(ids, points)))
        if engine == "ns3":
            # Only the periodic, synchronized broadcasters require staggering.
            window = 20 if protocol in ("g-counter", "stabilizing-ring") else 0
            config.update(rf=DEFAULTS.copy(), startup_ms=window, startup_seed=41)
        else:
            config.update(delay_ms=10, reliable_m=12, cutoff_m=18)
        if protocol in INPUTS:
            names, values, _, _ = INPUTS[protocol]
            config["inputs"] = dict(zip(names, values))
        return config
    n = PILOTS[protocol] if engine == "c3" else 6
    config.update(
        seconds=9 if protocol == "hello" else 5,
        seed=41,
        rf=DEFAULTS.copy(),
        positions={
            NODE_IDS[i]: [5 + 10 * (i % 3), 8 + 10 * (i // 3)] for i in range(n)
        },
    )
    if engine == "radio":
        config.update(period_ms=50, size=120, senders=["A"])
    if protocol == "coap-confirmable":
        config["fault"] = "good"
    return config


def validate(c):
    if not isinstance(c, dict) or c.get("schema") != 1:
        raise ValueError("Expected schema 1")
    e, p = c["engine"], c["protocol"]
    if not (
        (e == "radio" and p == "broadcast")
        or (e in ("host", "placed", "ns3") and p in CATALOG)
        or (e == "c3" and p in PILOTS)
    ):
        raise ValueError("Unsupported engine or protocol")
    template = sample(e, p)
    if e == "ns3":
        # Preserve the synchronized start of pre-offset YAML and bundles.
        c.setdefault("startup_ms", 0)
        c.setdefault("startup_seed", 41)
    if "inputs" in template:
        values = c.setdefault("inputs", template["inputs"])
        names, _, low, high = INPUTS[p]
        if (not isinstance(values, dict) or set(values) != set(names)
                or any(type(n) is not int or not low <= n <= high for n in values.values())):
            raise ValueError(f"Set integer inputs for {names} between {low} and {high}")
    if c.keys() != template.keys():
        raise ValueError("Check fields against the engine template")
    if e == "host":
        return
    pos = c["positions"]
    if e in ("placed", "ns3"):
        expected = ROLES.get(p, "ABCDE")
        if not isinstance(pos, dict) or set(pos) != set(expected):
            raise ValueError("Required node IDs: " + expected)
        c["positions"] = pos = {k: pos[k] for k in expected}
    elif (
        not isinstance(pos, dict)
        or not 2 <= len(pos) <= MAX_NODES
        or set(pos) != set(NODE_IDS[:len(pos)])
        or len(pos) != PILOTS.get(p, len(pos))
    ):
        raise ValueError("Use consecutive node IDs from A and a supported count")
    else:
        # YAML mappings may be sorted lexically, putting AA before B.
        c["positions"] = pos = {k: pos[k] for k in NODE_IDS[:len(pos)]}
    for xy in pos.values():
        if (
            not isinstance(xy, list)
            or len(xy) != 2
            or any(type(v) not in (int, float) or not -10000 <= v <= 10000 for v in xy)
        ):
            raise ValueError("Use X and Y between -10000 and 10000 m")
    for k, lo, hi in [
        ("seconds", 1, 120),
        ("delay_ms", 1, 60000),
        ("startup_ms", 0, 999),
        ("startup_seed", 1, 4294944442),
        ("seed", 1, 4294944442),
        ("period_ms", 5, 60000),
        ("size", 4, 250),
    ]:
        if k in c and (type(c[k]) != int or not lo <= c[k] <= hi):
            raise ValueError(f"{k} must be an integer in {lo}–{hi}")
    if e == "placed":
        lo, hi = c["reliable_m"], c["cutoff_m"]
        if (any(type(v) not in (int, float) for v in (lo, hi))
                or not 0 <= lo < hi <= 30000):
            raise ValueError("Use 0 ≤ reliable distance < cutoff ≤ 30000 m")
        # Linear packet loss, quantized to the per-mille units of espnow_sim::Link.
        links = []
        for a, b in combinations(pos, 2):
            d = math.dist(pos[a], pos[b])
            loss = round(1000 * max(0, min(1, (d - lo) / (hi - lo))))
            if loss < 1000:
                links.append(f"{a}{b}:{loss}")
        return links
    if e == "radio":
        senders = c["senders"]
        if (
            not isinstance(senders, list)
            or not senders
            or len(set(senders)) != len(senders)
            or set(senders) - pos.keys()
        ):
            raise ValueError("Select unique existing transmitters")
        if len(senders) * len(pos) * c["seconds"] * 1000 / c["period_ms"] > 150000:
            raise ValueError("Reduce duration or increase period for this node count")
    if c.get("fault", "good") not in ("good", "first", "application"):
        raise ValueError("Unknown ACK fault")
    if any(
        type(v) not in (float, int) or not -1000 <= v <= 10000 for v in c["rf"].values()
    ):
        raise ValueError("RF values must be finite numbers in [-1000,10000]")
    c["rf"] = {**DEFAULTS, **c["rf"]}
    if c["rf"]["update_ms"] < 1:
        raise ValueError("Use an update interval of at least 1 ms")
    scene = dict(
        network=dict(
            nodes=[dict(id=k, position=dict(x=x, y=y)) for k, (x, y) in pos.items()]
        ),
        config=dict(seed=c["seed"], rf=c["rf"]),
    )
    placement_header(scene, list(pos), 0)
    return scene


def c3_events(path):
    stamp = 0
    with path.open() as trace:
        for line in trace:
            if not line.endswith("\n"):
                break  # A running guest may still be writing the final record.
            event = json.loads(line)
            stamp = event.get("radio_us", event.get("us", event.get("ns", stamp * 1000) / 1000))
            yield dict(ms=stamp / 1000, node=chr(65 + event["node"]),
                       event=event["kind"], detail=line.rstrip("\n"))


# Decode application reports once at the adapter boundary. Transport counts
# always come from the event kind, never from arbitrary packet text.
REPORTS = {
    "hello": ("Greetings received", r"got 'hi' from [A-Z]"),
    "flooding": ("Version adoptions", r"accepted version \d+ from [A-Z]"),
    "coap-confirmable": ("Exchange reports", r"exchange \d+ (?:effect=\d+|complete, attempts=\d+)"),
    "aodv": ("Route reports", r"route to .+"),
    "consensus": ("Decisions", r"decided=.+"),
    "echo": ("Completions", r"echo complete"),
    "bcp-collection": ("Sink deliveries", r"deliver .+"),
    "ctp-collection": ("Sink deliveries", r"deliver .+"),
    "leader-election": ("Leader reports", r"leader=.+"),
    "two-phase-commit": ("Decision reports", r"outcome = (?:ABORT|COMMIT)"),
    "paged-dissemination": ("Staged versions", r"staged version .+"),
    "orw-forwarding": ("Deliveries", r"ORW delivered .+"),
    "distributed-snapshot": ("Snapshot completions", r"snapshot \d+ complete"),
    "ftsp-sync": ("Clock samples", r"sample local .+"),
    "g-counter": ("Counter reports", r"counter value=\d+"),
    "push-sum": ("Sum reports", r"sum \d+, weight \d+"),
    "sixp-schedule": ("Slot reports", r"6P-style (?:TX|RX) slot .+"),
    "tag-aggregation": ("Aggregate reports", r"epoch .+"),
}
TRANSPORT = {
    "broadcast": ("Radio receptions", "rx"),
    "trickle": ("Broadcasts", "broadcast"),
    "beacon-etx": ("Beacons", "broadcast"),
    "stabilizing-ring": ("Broadcasts", "broadcast"),
    "spray-and-wait": ("Unicast requests", "unicast"),
}


def chart(config, rows):
    protocol = config["protocol"]
    title, rule = (TRANSPORT | REPORTS)[protocol]
    values = dict.fromkeys(config.get("positions", {}), 0)
    for row in rows:
        node = row["node"]
        values.setdefault(node, 0)
        if protocol in TRANSPORT:
            matched = row["event"] == rule
        elif row["event"] in ("report", "UART"):
            message = row["detail"].strip()
            if row["event"] == "UART":
                message = message.split(f"[{node}] ", 1)[-1]
            elif message.startswith("Report {"):
                message = message.partition('message: "')[2].partition('"')[0]
            matched = re.fullmatch(rule, message)
        else:
            continue
        if matched:
            values[node] += 1
    return {"version": 1, "title": title, "values": values}


def event_counts(engine, rows):
    counts = Counter(r["event"] for r in rows)
    if engine == "c3":
        for name, pattern in {
            "Adoptions": "accepted version",
            "Greetings": "got 'hi'",
            "Effects": "effect=",
            "Completed": "exchange 7 complete",
        }.items():
            n = sum(r["event"] == "UART" and pattern in r["detail"] for r in rows)
            if n:
                counts[name] = n
    return counts


def startup_offsets(c):
    """Shuffle evenly spaced slots so the radio seed cannot change boot order."""
    import random
    ids = list(c["positions"])
    slots = [i * c["startup_ms"] // (len(ids) - 1) for i in range(len(ids))]
    random.Random(c["startup_seed"]).shuffle(slots)
    return dict(zip(ids, slots))


def execute(c, out):
    scene = validate(c)
    out.mkdir(parents=True, exist_ok=False)
    (out / "scenario.yaml").write_text(yaml.safe_dump(c, sort_keys=False))
    start = time.monotonic()
    e, p = c["engine"], c["protocol"]
    rows = []

    def emit(ms, node, kind, detail):
        rows.append(dict(ms=ms, node=node, event=kind, detail=detail))

    if e in ("placed", "ns3"):
        values = ",".join(str(c.get("inputs", {}).get(k, 0)) for k in c["positions"])
    if e == "ns3":
        if not ns3_ready():
            raise ValueError("Build radio-poc/radio and rebuild the adapter with build_host.py")
        header = out / "placement.txt"
        header.write_text(placement_header(scene, list(c["positions"]), c["seconds"] * 1000000))
        offsets = startup_offsets(c)
        (out / "startup.json").write_text(json.dumps(offsets))
        launch([PLACED, "--ns3", p, "".join(c["positions"]), values,
                str(c["seconds"] * 1000), RADIO / "radio", header,
                ",".join(map(str, offsets.values()))], out)
        with (out / "stdout.log").open() as trace:
            for line in trace:
                us, node, kind, detail = line.rstrip("\n").split("\t", 3)
                emit(int(us) / 1000, node, kind, detail)
    elif e in ("host", "placed"):
        if e == "placed":
            launch([PLACED, p, "".join(c["positions"]), str(c["seed"]),
                    str(c["seconds"] * 1000), str(c["delay_ms"]), values, *scene], out)
        else:
            launch([HOST, p], out)
        for line in (out / "stdout.log").read_text().splitlines():
            m = re.match(r"\s*(\d+) ms (\S+) (.*)", line)
            if m:
                ms, node, msg = m.groups()
                emit(
                    int(ms),
                    node,
                    (
                        "unicast"
                        if msg.startswith("->")
                        else "broadcast" if msg.startswith("broadcast [")
                        else "rx" if msg.startswith("rx from ")
                        else "timer" if msg.startswith("timer ")
                        else "report"
                    ),
                    msg,
                )
            else:
                debug = re.match(
                    r"(\w+) \{ at_ms: (\d+), (?:from|node): NodeId\((\d+)\)", line
                )
                if not debug:
                    raise ValueError("Unrecognized host trace: " + line)
                kind, ms, node = debug.groups()
                emit(int(ms), chr(int(node)), kind.lower(), line)
    elif e == "radio":
        stop = c["seconds"] * 1000000
        period = c["period_ms"] * 1000
        streams = [
            {
                "from": node,
                "to": "broadcast",
                "bytes": c["size"],
                "period_us": period,
                "count": 1 + (stop - 10001) // period,
                "start_us": 10000,
            }
            for node in c["senders"]
        ]
        raw = radio_run(
            dict(
                nodes=list(c["positions"]),
                scenario=scene,
                streams=streams,
                stop_us=stop,
            ),
            timeout=ENGINE_TIMEOUT,
        )
        (out / "radio.csv").write_text(raw)
        for r in csv.DictReader(raw.splitlines()):
            emit(
                int(r["time_us"]) / 1000,
                NODE_IDS[int(r["node"])],
                r["event"],
                "Request " + r["request_id"],
            )
    else:
        placement = out / "placement.yaml"
        placement.write_text(yaml.safe_dump(dict(scenario=scene)))
        raw = out / "raw"
        args = [
            sys.executable,
            RADIO / "c3/reference/run.py",
            "--boot",
            BOOT,
            "--lib",
            QEMU / "libqemu-riscv32.so",
            "--rom",
            QEMU / "fw",
            "--flash",
            IMAGES / (p + ".bin"),
            "--firmware-manifest",
            IMAGES / (p + ".json"),
            "--out",
            raw,
            "--radio",
            RADIO / "radio",
            "--placement",
            placement,
            "--seconds",
            str(c["seconds"]),
        ]
        if c.get("fault") == "application":
            args.append("--drop-first-coap-ack")
        if c.get("fault") == "first":
            args.extend(["--fault", "first"])
        launch(args, out)
        rows.extend(c3_events(raw / "events.jsonl"))
        for i, node in enumerate(c["positions"]):
            for line in (raw / f"node{i}.log").read_text(errors="replace").splitlines():
                if "[t=" in line:
                    emit(None, node, "UART", line)
    if not rows and e in ("host", "radio"):
        raise ValueError("No recognizable events, inspect raw output")
    counts = event_counts(e, rows)
    (out / "events.csv").write_bytes(render_csv(rows))
    with (out / "events.jsonl").open("w") as file:
        for row in rows:
            file.write(json.dumps(row) + "\n")
    binary = {"host": HOST, "placed": PLACED}.get(e, RADIO / "radio")
    summary = dict(
        counts=counts,
        chart=chart(c, rows),
        wall_s=round(time.monotonic() - start, 3),
        binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
    )
    if e == "ns3":
        summary["rust_sha256"] = hashlib.sha256(PLACED.read_bytes()).hexdigest()
    (out / "metrics.json").write_text(json.dumps(summary, indent=2))
    archive = Path(str(out) + ".bundle.zip")
    files = {f.relative_to(out).as_posix(): f for f in out.rglob("*") if f.is_file()}
    manifest = {"version": 1, "sha256": {}}
    with tempfile.NamedTemporaryFile(dir=out.parent) as temp:
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for name, file in files.items():
                with file.open("rb") as stream:
                    manifest["sha256"][name] = hashlib.file_digest(stream, "sha256").hexdigest()
                bundle.write(file, name)
            bundle.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
        os.link(temp.name, archive)
    return summary


def job(c, path):
    try:
        execute(c, path)
        result = {"status": "done"}
    except Exception as exc:
        result = {"status": "failed", "error": str(exc)}
    finally:
        LOCK.release()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result))
    tmp.replace(path.with_suffix(".json"))


class Handler(BaseHTTPRequestHandler):
    def send(self, body, mime="application/json", code=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/app.js", "/topology.js", "/style.css"):
            name = self.path[1:] or "index.html"
            return self.send(
                (HERE / name).read_bytes(),
                {
                    "index.html": "text/html; charset=utf-8",
                    "app.js": "text/javascript",
                    "topology.js": "text/javascript",
                    "style.css": "text/css",
                }[name],
            )
        if self.path == "/catalog":
            firmware = [
                protocol for protocol in PILOTS
                if all(path.is_file() for path in (
                    BOOT, QEMU / "libqemu-riscv32.so", IMAGES / (protocol + ".bin"),
                    IMAGES / (protocol + ".json"), RADIO / "radio",
                )) and (QEMU / "fw").is_dir()
            ]
            return self.send(dict(host=CATALOG, ns3=CATALOG, c3=list(PILOTS), radio=["broadcast"],
                                  firmware=firmware, host_ready=HOST.is_file(),
                                  ns3_ready=ns3_ready(),
                                  placed_ready=PLACED.is_file(), radio_ready=(RADIO / 'radio').is_file()))
        if self.path == "/history":
            return self.send(
                [
                    f.stem
                    for f in sorted(
                        RUNS.glob("*.json"),
                        key=lambda x: x.stat().st_mtime,
                        reverse=True,
                    )
                    if re.fullmatch("[a-f0-9]{32}", f.stem)
                ]
            )
        m = re.fullmatch(
            r"/([a-f0-9]{32})/(status|preview|events.csv|events.jsonl|metrics.json|bundle.zip|scenario.yaml)",
            self.path,
        )
        if not m:
            return self.send_error(404)
        key, file = m.groups()
        path = RUNS / key
        if file == "preview":
            trace = path / "raw/events.jsonl"
            return self.send(list(c3_events(trace)) if trace.is_file() else [])
        if file == "status":
            status = path.with_suffix(".json")
            return self.send(
                status.read_bytes() if status.exists() else {"status": "running"}
            )
        target = (
            path.with_suffix(".bundle.zip") if file == "bundle.zip" else path / file
        )
        if not target.is_file():
            return self.send_error(404)
        with target.open("rb") as stream:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
            self.end_headers()
            shutil.copyfileobj(stream, self.wfile)

    def do_POST(self):
        if (
            self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
            or self.headers.get("Content-Type") != "application/json"
            or self.headers.get("Origin") != "http://" + self.headers["Host"]
        ):
            return self.send_error(403)
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 65536:
                raise ValueError("Invalid input size")
            data = json.loads(self.rfile.read(length))
            if self.path == "/sample":
                return self.send(sample(data["engine"], data["protocol"]))
            c = yaml.safe_load(data) if isinstance(data, str) else data
            validate(c)
            if self.path == "/load":
                return self.send(c)
            if self.path == "/yaml":
                return self.send(yaml.safe_dump(c, sort_keys=False))
            if self.path != "/run":
                return self.send_error(404)
            if not LOCK.acquire(False):
                raise ValueError("Worker busy")
            key = uuid.uuid4().hex
            Thread(target=job, args=(c, RUNS / key)).start()
            self.send(key)
        except Exception as exc:
            self.send({"error": str(exc)}, code=400)


def check_bundle(z):
    names = z.namelist()
    if len(set(names)) != len(names):
        raise ValueError("Duplicate bundle entry")
    if sum(entry.file_size for entry in z.infolist()) > 200_000_000:
        raise ValueError("Bundle exceeds local replay size limit")
    if "manifest.json" in names:
        manifest = json.loads(z.read("manifest.json"))
        hashes = manifest["sha256"]
        if manifest["version"] != 1 or set(hashes) != set(names) - {"manifest.json"}:
            raise ValueError("Unexpected bundle version or inventory")
        for name, expected in hashes.items():
            with z.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"Checksum mismatch for {name}")
    scenario = yaml.safe_load(z.read("scenario.yaml"))
    validate(scenario)
    summary = json.loads(z.read("metrics.json"))
    rows = [json.loads(line) for line in z.read("events.jsonl").splitlines()]
    if not rows and scenario["engine"] in ("radio", "host"):
        raise ValueError("Missing engine events")
    for row in rows:
        ms = row["ms"]
        if (set(row) != {"ms", "node", "event", "detail"}
                or not all(isinstance(row[k], str) for k in ("node", "event", "detail"))
                or ("positions" not in scenario and not re.fullmatch("[A-Z]", row["node"]))
                or ("positions" in scenario and row["node"] not in scenario["positions"])
                or (ms is None and row["event"] != "UART")
                or (ms is not None and (type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0))):
            raise ValueError("Invalid event record")
    if dict(event_counts(scenario["engine"], rows)) != summary["counts"]:
        raise ValueError("Event counts disagree with metrics")
    if "chart" in summary and chart(scenario, rows) != summary["chart"]:
        raise ValueError("Chart disagrees with events")
    if render_csv(rows) != z.read("events.csv"):
        raise ValueError("CSV and JSONL events disagree")


def render_csv(rows):
    import io
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=["ms", "node", "event", "detail"])
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()


def import_bundle(source):
    """Check the exact copy that will be published before indexing the run."""
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / uuid.uuid4().hex
    archive = path.with_suffix(".bundle.zip")
    with tempfile.TemporaryDirectory(dir=RUNS) as folder:
        staged = Path(folder) / "run.zip"
        shutil.copyfile(source, staged)
        with zipfile.ZipFile(staged) as z:
            check_bundle(z)
            for name in ("scenario.yaml", "metrics.json", "events.jsonl", "events.csv"):
                (Path(folder) / name).write_bytes(z.read(name))
        staged.rename(archive)
        try:
            Path(folder).rename(path)
            status = path / "status.tmp"
            status.write_text(json.dumps({"status": "done"}))
            status.rename(path.with_suffix(".json"))
        except Exception:
            archive.unlink(missing_ok=True)
            shutil.rmtree(path, ignore_errors=True)
            raise
    return path.name


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["gui", "run", "validate", "catalog", "sample", "import"]
    )
    parser.add_argument("input", nargs="?")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    if args.action == "gui":
        RUNS.mkdir(parents=True, exist_ok=True)
        print(f"http://127.0.0.1:{args.port}", flush=True)
        ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
    elif args.action == "import":
        print(import_bundle(args.input))
    elif args.action == "catalog":
        print(json.dumps(dict(host=CATALOG, placed=CATALOG, ns3=CATALOG, c3=list(PILOTS), radio=["broadcast"])))
    elif args.action == "sample":
        print(yaml.safe_dump(sample(*args.input.split("/")), sort_keys=False))
    else:
        config = yaml.safe_load(Path(args.input).read_text())
        validate(config)
        if args.action == "run":
            path = args.out or RUNS / uuid.uuid4().hex
            summary = execute(config, path)
            if not args.out:
                path.with_suffix(".json").write_text(json.dumps({"status": "done"}))
            print(json.dumps(dict(output=str(path), **summary)))
        else:
            print("OK")
