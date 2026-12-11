# SPDX-License-Identifier: BSD-3-Clause
import tempfile, unittest, zipfile
import aesop as a


class Workbench(unittest.TestCase):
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
