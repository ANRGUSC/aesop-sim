# SPDX-License-Identifier: BSD-3-Clause
import csv
import io
import unittest

from test_radio import scenario
from run import run


class PlacementTests(unittest.TestCase):
    def test_controlled_attenuation_and_replay(self):
        config = scenario("placement")
        config["scenario"]["config"]["rf"].update(
            tx_power_dBm=0, reference_loss_db=65, shadow_fading_sigma=0)
        counts = []
        for distance in (4, 10, 12, 15):
            config["scenario"]["network"]["nodes"][1]["position"]["x"] = distance
            trace = run(config)
            self.assertEqual(run(config), trace)
            counts.append(sum(row["event"] == "rx" for row in csv.DictReader(io.StringIO(trace))))
        self.assertEqual(counts[0], 190)
        self.assertGreater(counts[0], counts[1])
        self.assertGreater(counts[1], counts[2])
        self.assertGreater(counts[2], counts[3])
        self.assertEqual(counts[3], 0)

    def test_mismatched_firmware_nodes(self):
        config = scenario("placement")
        config["nodes"] = ["B", "C"]
        with self.assertRaisesRegex(ValueError, "node ids"):
            run(config)
