# SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
# SPDX-License-Identifier: BSD-3-Clause

"""Compile a topology and application streams to radio inputs; return its event trace."""
import csv
import io
import subprocess
import sys
from pathlib import Path

import yaml
from placement import placement_header

ROOT = Path(__file__).resolve().parent


def run(config, *, timeout=None):
    nodes = config["nodes"]
    args = [ROOT / "radio"]
    if "scenario" in config:
        if "loss_db" in config or "seed" in config:
            raise ValueError("placement uses scenario.config.seed and replaces loss_db")
        header = placement_header(config["scenario"], nodes, config["stop_us"])
        args.append("--placement")
    else:
        matrix = config["loss_db"]
        if len(set(nodes)) != len(nodes) or len(matrix) != len(nodes) or any(len(row) != len(nodes) for row in matrix):
            raise ValueError("Expected unique node names and a square loss_db matrix")
        header = f"{config['seed']} {len(nodes)} {config['stop_us']}\n"
        header += "".join(" ".join(map(str, row)) + "\n" for row in matrix)
    schedule = []
    for stream in config["streams"]:
        for i in range(stream["count"]):
            schedule.append((stream["start_us"] + i * stream["period_us"],
                             nodes.index(stream["from"]),
                             -1 if stream["to"] == "broadcast" else nodes.index(stream["to"]),
                             len(schedule) + 1, stream["bytes"]))
    lines = sorted(schedule)
    inputs = header + "".join(" ".join(map(str, line)) + "\n" for line in lines)
    result = subprocess.run(args, input=inputs, text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr or f"radio exited {result.returncode}")
    return result.stdout


if __name__ == "__main__":
    print(run(yaml.safe_load(Path(sys.argv[1]).read_text())), end="")
