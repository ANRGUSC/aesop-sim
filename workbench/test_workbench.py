# SPDX-License-Identifier: BSD-3-Clause
import tempfile, unittest, zipfile
import json
import time
from unittest.mock import patch
import aesop as a


@unittest.skipUnless(a.PLACED.is_file() and (a.RADIO / "radio").is_file(),
                     "Build both the Rust adapter and the ns-3 radio")
class RustWifi(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = a.Path(tmp.name)

    def trial(self, c, name):
        path = self.root / name
        metrics = a.execute(c, path)
        self.assertIn("rust_sha256", metrics)
        return [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]

    def test_all_protocols(self):
        for protocol in a.CATALOG:
            with self.subTest(protocol=protocol):
                c = a.sample("ns3", protocol)
                c["seconds"] = 2
                events = self.trial(c, protocol)
                kinds = a.Counter(row["event"] for row in events)
                self.assertGreater(kinds["attempt"], 0)
                self.assertEqual(kinds["request"], kinds["broadcast"] + kinds["unicast"])
                self.assertEqual(events, sorted(events, key=lambda row: row["ms"]))

    def test_periodic_startup(self):
        for protocol in ("g-counter", "stabilizing-ring"):
            c = a.sample("ns3", protocol)
            c["seconds"] = 3
            offsets = a.startup_offsets(c)
            self.assertEqual(len(set(offsets.values())), len(c["positions"]))
            for seed in (1, 2, 41):
                c["seed"] = seed
                self.assertEqual(a.startup_offsets(c), offsets)
                rows = self.trial(c, f"{protocol}-{seed}")
                self.assertTrue(any(r["event"] == "rx" for r in rows))
            c.pop("startup_ms")
            c.pop("startup_seed")
            rows = self.trial(c, protocol + "-legacy")
            self.assertFalse(any(r["event"] == "rx" for r in rows))

    def test_inclusive_horizon(self):
        for protocol, end, kind, count in [
            ("hello", 1, "broadcast", 1),
            ("leader-election", 10, "report", 5),
            ("consensus", 15, "report", 5),
        ]:
            for engine in ("placed", "ns3"):
                c = a.sample(engine, protocol)
                c["seconds"] = end
                out = self.root / (protocol + engine)
                a.execute(c, out)
                rows = [json.loads(line) for line in (out / "events.jsonl").read_text().splitlines()]
                self.assertTrue(all(r["ms"] <= end * 1000 for r in rows))
                self.assertEqual(sum(r["ms"] == end * 1000 and r["event"] == kind
                                     for r in rows), count)
                if engine == "ns3" and protocol == "hello":
                    self.assertEqual([r["event"] for r in rows], ["timer", "broadcast", "report", "request"])

    def test_final_receive(self):
        c = a.sample("ns3", "hello")
        c.update(seconds=2, startup_ms=999, startup_seed=1)
        self.assertEqual(a.startup_offsets(c)["A"], 999)
        rows = self.trial(c, "boundary")
        self.assertTrue(any(r["ms"] == 2000 and "got 'hi'" in r["detail"] for r in rows))

    def test_collision_and_retry(self):
        c = a.sample("ns3", "push-sum")
        c["seconds"] = 1
        c["startup_ms"] = 0
        c["rf"].update(shadow_fading_sigma=0, temporal_sigma_db=0)
        events = self.trial(c, "contention")
        self.assertEqual(events, self.trial(c, "repeat"))
        attempts = [r for r in events if r["event"] == "attempt"]
        # A, B and C all transmit at the same instant. No receiver accepts
        # a frame until a retry, even on these short, non-fading links.
        self.assertEqual({r["node"] for r in attempts[:3]}, set("ABC"))
        self.assertEqual(len({r["ms"] for r in attempts[:3]}), 1)
        self.assertGreater(attempts[3]["ms"], attempts[0]["ms"])
        received = [r for r in events if r["event"] == "rx"]
        self.assertEqual(len(received), 3)
        self.assertGreater(received[0]["ms"], attempts[3]["ms"])
        self.assertEqual(sum(r["event"] == "acked" for r in events), 3)
        self.assertGreater(next(r["ms"] for r in events if r["event"] == "report"),
                           received[0]["ms"])

    def test_simultaneous_relays_interfere_at_idle_receiver(self):
        # Hold A and B fixed and move only C. The B-to-A path is reliable
        # alone, but A cannot decode the overlapping equal-power forwards.
        c = a.sample("ns3", "flooding")
        c["seconds"] = 2
        c["startup_ms"] = 0
        c["rf"].update(shadow_fading_sigma=0, temporal_sigma_db=0)
        c["positions"] = dict(A=[0, 0], B=[-10, 0], C=[10, 0],
                              D=[-5000, 0], E=[0, 5000])
        both = self.trial(c, "both")
        relays = {r["node"]: r["ms"] for r in both if r["event"] == "attempt"}
        self.assertEqual(relays["B"], relays["C"])
        self.assertFalse(any(r["node"] == "A" and r["event"] == "rx" for r in both))
        c["positions"]["C"] = [5000, 0]
        alone = self.trial(c, "alone")
        self.assertTrue(any(r["node"] == "A" and r["detail"].startswith("rx from B")
                            for r in alone))

    def test_mac_loss_changes_protocol(self):
        c = a.sample("ns3", "coap-confirmable")
        c["seconds"] = 1
        c["startup_ms"] = 0
        c["rf"].update(shadow_fading_sigma=0, temporal_sigma_db=0)
        nearby = self.trial(c, "near")
        self.assertTrue(any("exchange 7 complete" in r["detail"] for r in nearby))
        c["positions"]["B"] = [-5000, 0]
        far = self.trial(c, "far")
        kinds = a.Counter(row["event"] for row in far)
        self.assertEqual(kinds["rx"], 0)
        self.assertEqual(kinds["report"], 0)
        self.assertEqual(kinds["unicast"], 1)
        self.assertEqual(kinds["failed"], 1)
        self.assertGreater(kinds["attempt"], 1)


class Workbench(unittest.TestCase):
    def test_placed_links(self):
        for protocol in a.CATALOG:
            self.assertTrue(a.validate(a.sample("placed", protocol)))
        c = a.sample("placed", "hello")
        c["positions"] = {"B": [5, -1], "A": [-10, -1]}
        self.assertEqual(a.validate(c), ["AB:500"])
        c["positions"]["A"][0] = -13
        self.assertEqual(a.validate(c), [])
        c["cutoff_m"] = c["reliable_m"]
        with self.assertRaises(ValueError):
            a.validate(c)
        c = a.sample("placed", "two-phase-commit")
        c["inputs"]["P"] = 2
        with self.assertRaises(ValueError):
            a.validate(c)

    @unittest.skipUnless(a.PLACED.is_file(), "Build the Rust adapter first")
    def test_connectivity_changes_all_demos(self):
        with tempfile.TemporaryDirectory() as folder:
            for protocol in a.CATALOG:
                with self.subTest(protocol=protocol):
                    c = a.sample("placed", protocol)
                    out = a.Path(folder) / protocol
                    summary = a.execute(c, out)
                    self.assertGreater(summary["counts"]["rx"], 0)
                    self.assertGreater(sum(summary["chart"]["values"].values()), 0)
                    with zipfile.ZipFile(out.with_suffix(".bundle.zip")) as z:
                        a.check_bundle(z)
                    c["positions"] = {k: [100*i, 0] for i, k in enumerate(c["positions"])}
                    isolated = a.execute(c, out.with_suffix(".isolated"))
                    self.assertEqual(isolated["counts"]["rx"], 0)

    @unittest.skipUnless(a.PLACED.is_file(), "Build the Rust adapter first")
    def test_commit_votes(self):
        with tempfile.TemporaryDirectory() as folder:
            c = a.sample("placed", "two-phase-commit")
            for vote, outcome in enumerate(["ABORT", "COMMIT"]):
                c["inputs"]["R"] = vote
                out = a.Path(folder) / outcome
                a.execute(c, out)
                self.assertIn("outcome = " + outcome, (out / "stdout.log").read_text())

    def test_signed_positions(self):
        for engine, protocol in [("radio", "broadcast"), ("c3", "hello")]:
            config = a.sample(engine, protocol)
            config["positions"]["A"] = [-10000, -2.5]
            scene = a.validate(config)
            self.assertEqual(scene["network"]["nodes"][0]["position"], {"x": -10000, "y": -2.5})
            config["positions"]["A"] = [0, -10001]
            with self.assertRaises(ValueError):
                a.validate(config)

    def test_idle_c3_bundle(self):
        def idle_runner(args, out):
            raw = out / "raw"
            raw.mkdir()
            (raw / "events.jsonl").write_text("")
            for node in range(2):
                (raw / f"node{node}.log").write_text("guest initialized\n")

        with tempfile.TemporaryDirectory() as folder, patch.object(a, "launch", idle_runner):
            out = a.Path(folder) / "idle"
            config = a.sample("c3", "hello")
            config["seconds"] = 1
            self.assertEqual(a.execute(config, out)["counts"], {})
            with zipfile.ZipFile(out.with_suffix(".bundle.zip")) as bundle:
                self.assertEqual(bundle.read("events.jsonl"), b"")
                self.assertEqual(bundle.read("events.csv").strip(), b"ms,node,event,detail")
                self.assertIn("raw/node0.log", bundle.namelist())

    def test_timeout_releases_worker_and_stops_children(self):
        with tempfile.TemporaryDirectory() as folder:
            root = a.Path(folder)
            engine = root / "engine"
            engine.write_text("#!/bin/sh\nsleep 60 &\necho $!\nwait\n")
            engine.chmod(0o755)
            with patch.object(a, "HOST", engine), patch.object(a, "ENGINE_TIMEOUT", 1):
                self.assertTrue(a.LOCK.acquire(False))
                a.job(a.sample("host", "hello"), root / "slow")
                self.assertFalse(a.LOCK.locked())
                status = json.loads((root / "slow.json").read_text())
                self.assertEqual(status["status"], "failed")
                self.assertIn("timed out", status["error"])
                pid = int((root / "slow/stdout.log").read_text())
                state = a.Path(f"/proc/{pid}/stat")
                for _ in range(50):
                    try:
                        if state.read_text().split()[2] == "Z":
                            break
                    except FileNotFoundError:
                        break
                    time.sleep(0.01)
                else:
                    self.fail("Timed-out engine left a running child")

    @unittest.skipUnless(a.PLACED.is_file(), "Build the Rust adapter first")
    def test_push_sum_uses_all_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            for value, expected in [(6, 4), (96, 34)]:
                c = a.sample("placed", "push-sum")
                c["inputs"]["C"] = value
                out = a.Path(folder) / str(value)
                a.execute(c, out)
                latest = {}
                for line in (out / "events.jsonl").read_text().splitlines():
                    row = json.loads(line)
                    if row["event"] == "report":
                        mass, weight = row["detail"].split(", ")
                        latest[row["node"]] = int(mass.split()[1]) / int(weight.split()[1])
                self.assertEqual(latest, dict.fromkeys("ABC", expected))

    def test_bundle_integrity(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(a, "RUNS", a.Path(folder) / "runs"):
            out = a.Path(folder) / "radio"
            a.execute(a.sample("radio", "broadcast"), out)
            source = out.with_suffix(".bundle.zip")
            a.import_bundle(source)
            with zipfile.ZipFile(source) as archive:
                files = {k: archive.read(k) for k in archive.namelist()}
            copy = out.with_suffix(".copy.zip")

            def write(entries):
                with zipfile.ZipFile(copy, "w") as archive:
                    for name, data in entries.items():
                        archive.writestr(name, data)

            write({**files, "radio.csv": b"changed"})
            with self.assertRaisesRegex(ValueError, "Checksum"):
                a.import_bundle(copy)
            metrics = json.loads(files["metrics.json"])
            metrics["chart"]["values"]["A"] = 999
            changed = json.dumps(metrics).encode()
            manifest = json.loads(files["manifest.json"])
            manifest["sha256"]["metrics.json"] = a.hashlib.sha256(changed).hexdigest()
            write({**files, "metrics.json": changed, "manifest.json": json.dumps(manifest)})
            with self.assertRaisesRegex(ValueError, "Chart"):
                a.import_bundle(copy)
            del files["manifest.json"]
            metrics.pop("chart")
            files["metrics.json"] = json.dumps(metrics).encode()
            write(files)
            a.import_bundle(copy)
            before = set(a.RUNS.iterdir())
            for key, data in [("events.jsonl", b""), ("events.csv", b""),
                              ("metrics.json", b'{"counts": {}}')]:
                write({**files, key: data})
                with self.assertRaises(ValueError):
                    a.import_bundle(copy)
                self.assertEqual(set(a.RUNS.iterdir()), before)

    def test_shapes(self):
        for p in a.CATALOG:
            a.validate(a.sample("host", p))
        for p in a.PILOTS:
            a.validate(a.sample("c3", p))
        c = a.sample("c3", "hello")
        c["positions"]["C"] = [0, 0]
        with self.assertRaises(ValueError):
            a.validate(c)

    def test_radio(self):
        with tempfile.TemporaryDirectory() as folder:
            c = a.sample("radio", "broadcast")
            c["seconds"] = 1
            first, second = [a.Path(folder) / key for key in ("first", "second")]
            metrics = a.execute(c, first)
            self.assertEqual(metrics["counts"]["request"], 20)
            with zipfile.ZipFile(str(first) + ".bundle.zip") as z:
                a.execute(a.yaml.safe_load(z.read("scenario.yaml")), second)
                self.assertEqual(
                    z.read("events.jsonl"), (second / "events.jsonl").read_bytes()
                )

    def test_large_radio(self):
        self.assertEqual(a.NODE_IDS[25:28], ["Z", "AA", "AB"])
        self.assertEqual(a.NODE_IDS[255], "IV")
        c = a.sample("radio", "broadcast")
        c.update(positions={k: [0, 0] for k in sorted(a.NODE_IDS)},
                 senders=["IV"], seconds=1, period_ms=1000)
        with tempfile.TemporaryDirectory() as folder:
            out = a.Path(folder) / "large"
            metrics = a.execute(c, out)
            self.assertEqual(list(c["positions"]), a.NODE_IDS)
            self.assertEqual(metrics["counts"]["rx"], 255)
            with zipfile.ZipFile(str(out) + ".bundle.zip") as z:
                a.check_bundle(z)
                rows = [json.loads(line) for line in z.read("events.jsonl").splitlines()]
                self.assertEqual(rows[0]["node"], "IV")
                self.assertEqual({r["node"] for r in rows if r["event"] == "rx"},
                                 set(a.NODE_IDS[:-1]))
        c["positions"]["IW"] = [0, 0]
        with self.assertRaises(ValueError):
            a.validate(c)

    def test_bad_settings(self):
        for extra in [
            dict(seed=0),
            dict(senders=["Z"]),
            dict(rf={"wrong": 3}),
            dict(size=300),
        ]:
            with self.assertRaises(ValueError):
                a.validate({**a.sample("radio", "broadcast"), **extra})
