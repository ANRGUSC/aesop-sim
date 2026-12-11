# SPDX-License-Identifier: BSD-3-Clause
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from hello import check


class HelloReplayTests(unittest.TestCase):
    def test_duplicate_replaces_missing_reception(self):
        source = Path(__file__).parent / "evidence" / "hello-healthy"
        with tempfile.TemporaryDirectory() as tmp:
            capture = Path(tmp) / "capture"
            shutil.copytree(source, capture)
            events = capture / "events.jsonl"
            rows = [json.loads(line) for line in events.read_text().splitlines()]
            rx = [i for i, row in enumerate(rows) if row["kind"] == "rx"]
            self.assertNotEqual(rows[rx[0]]["descriptor_id"], rows[rx[1]]["descriptor_id"])
            rows[rx[1]] = rows[rx[0]].copy()
            events.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with self.assertRaisesRegex(ValueError, "reception IDs"):
                check(capture)
