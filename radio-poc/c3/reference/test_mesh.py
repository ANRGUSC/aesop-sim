# SPDX-License-Identifier: BSD-3-Clause
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from check_mesh import check


class MeshReplayTests(unittest.TestCase):
    def reject(self, fixture, mutate):
        source = Path(__file__).parent / "evidence" / fixture
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "capture"
            shutil.copytree(source, folder)
            check(folder)
            path = folder / "events.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            mutate(rows)
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            with self.assertRaises(ValueError):
                check(folder)

    def test_orphan_flood_rx(self):
        self.reject("flood-line", lambda rows: next(r for r in rows if r["kind"]=="rx").update(descriptor_id=99))

    def test_absent_withheld_rx(self):
        def mutate(rows):
            key = next(r["key"] for r in rows if r["kind"]=="coap_ack_withheld")
            rows.remove(next(r for r in rows if r["kind"]=="rx" and r["key"]==key))
        self.reject("coap-app", mutate)

    def test_substituted_irq(self):
        def mutate(rows):
            irqs = [r for r in rows if r["kind"]=="irq"]
            irqs[-1].update(irqs[0])
        self.reject("coap-good", mutate)

    def test_terminal_on_wrong_key(self):
        self.reject("coap-good", lambda rows: next(r for r in rows if r["kind"]=="acked").update(key=2))

    def test_withhold_con_instead_of_ack(self):
        self.reject("coap-app", lambda rows: next(r for r in rows if r["kind"]=="coap_ack_withheld").update(key=1,src=0,node=1))
