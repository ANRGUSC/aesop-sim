# SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
# SPDX-License-Identifier: BSD-3-Clause

import csv
import io
import unittest
from collections import Counter

import yaml
from run import ROOT, run


def scenario(name):
    return yaml.safe_load((ROOT / (name + ".yaml")).read_text())


def events(config):
    return list(csv.DictReader(io.StringIO(run(config))))


def one_request(dest):
    config = scenario("visible")
    stream = config["streams"][0]
    stream.update(to=dest, count=1)
    config["streams"] = [stream]
    return config


class RadioTests(unittest.TestCase):
    def test_hidden_terminal(self):
        visible = scenario("visible")
        hidden = scenario("hidden")
        self.assertEqual(visible["streams"], hidden["streams"])
        for config, received in ((visible, 400), (hidden, 200)):
            trace = events(config)
            counts = Counter(row["event"] for row in trace)
            self.assertEqual(counts["request"], 400)
            self.assertEqual(counts["attempt"], 400)
            self.assertEqual(counts["broadcast_done"], 400)
            self.assertEqual(sum(r["node"] == "1" and r["event"] == "rx" for r in trace), received)

    def test_broadcast_without_listener(self):
        config = one_request("broadcast")
        config["loss_db"][0][1:] = [200, 200]
        self.assertEqual([r["event"] for r in events(config)], ["request", "attempt", "broadcast_done"])

    def test_broadcast_one_reachable_listener(self):
        config = one_request("broadcast")
        config["loss_db"][0][2] = 200
        rows = events(config)
        self.assertEqual([r["node"] for r in rows if r["event"]=="rx"], ["1"])
        self.assertEqual([r["node"] for r in rows if r["event"]=="broadcast_done"], ["0"])

    def test_unicast(self):
        self.assertEqual([r["event"] for r in events(one_request("B"))], ["request", "attempt", "rx", "acked"])

    def test_lost_ack(self):
        config = one_request("B")
        config["loss_db"][1][0] = 200
        rows = events(config)
        kinds = [r["event"] for r in rows]
        self.assertEqual(kinds.count("rx"), 1)
        self.assertEqual(kinds[-1], "failed")
        self.assertNotIn("acked", kinds)
        self.assertGreater(kinds.count("attempt"), 1)
        self.assertEqual({r["request_id"] for r in rows}, {"1"})

    def test_deterministic(self):
        config = scenario("hidden")
        self.assertEqual(run(config), run(config))


if __name__ == "__main__":
    unittest.main()
