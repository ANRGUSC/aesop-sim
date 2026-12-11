# SPDX-License-Identifier: BSD-3-Clause
import tempfile, unittest, zipfile
import json
import time
from unittest.mock import patch
import aesop as a


class Workbench(unittest.TestCase):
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

    def test_bad_settings(self):
        for extra in [
            dict(seed=0),
            dict(senders=["Z"]),
            dict(rf={"wrong": 3}),
            dict(size=300),
        ]:
            with self.assertRaises(ValueError):
                a.validate({**a.sample("radio", "broadcast"), **extra})
