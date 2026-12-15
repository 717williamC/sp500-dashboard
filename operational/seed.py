"""Bootstrap a fresh isolated state only while the reviewed run is still available."""

from pathlib import Path
import sys
from .export import frozen_pins, require, pack
from .launch import capture
from .refresh import refresh


def seed(root, folder):
    require(not root.exists(), "Refuse to replace history")
    folder.mkdir(exist_ok=False)
    pins, receipt = capture("2026-12-14", folder)
    require(pins == frozen_pins() and receipt["run"] == 49421935751, "Unreviewed seed")
    review = folder.with_suffix(".pins")
    with review.open("xb") as f:
        f.write(pack(pins))
    return refresh(root, folder, review, receipt=receipt)


if __name__ == "__main__":
    print(seed(*map(Path, sys.argv[1:])))
