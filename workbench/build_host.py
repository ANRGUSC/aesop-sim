# SPDX-License-Identifier: BSD-3-Clause
"""Build the placement adapter against an external espnow-protocols-rust checkout."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from aesop import CATALOG, HERE


def build(source):
    crates = {"espnow-sim": "sim", "protocol-api": "protocol-api"}
    crates.update({name: "protocols/" + name for name in CATALOG})
    with tempfile.TemporaryDirectory() as tmp:
        manifest = Path(tmp) / "Cargo.toml"
        manifest.write_text(
            '[workspace]\n[package]\nname="aesop-host"\nversion="0.1.0"\nedition="2021"\n'
            '[[bin]]\nname="aesop-host"\npath=' + json.dumps(str(HERE / "host.rs")) +
            '\n[dependencies]\n' + "".join(
                f"{name} = {{ path = {json.dumps(str(source / path))} }}\n"
                for name, path in crates.items()
            )
        )
        subprocess.run(["cargo", "build", "--offline", "--release", "--target-dir",
                        HERE / "host-target"], cwd=tmp, check=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
