"""Regenerate the frozen versus descriptive comparison from the reviewed Pages bytes."""

import json
from pathlib import Path
import sys

from .export import BASE, c, ui, exports, frozen_pins, require
from .refresh import compute


def compare(folder):
    pins = frozen_pins()
    data, docs = exports(folder, pins, BASE.parent / "track_record.json")
    raw = (ui.HERE / "experimental.json").read_bytes()
    require(
        c.digest(raw)
        == "e56ba77222b75227f83b06eaa68530f2dd468c169204e3f7076eec2a607c4b1a",
        "Baseline changed",
    )
    baseline = c.decode(raw)
    report = compute(data, docs)
    same = [key for key in baseline if baseline[key] == report.get(key)]
    require(
        set(baseline) - set(same) == {"version", "inputs"}, "Unexpected model drift"
    )
    return dict(
        scope=report["scope"],
        asof=report["date"],
        inputs=pins,
        exports=report["inputs"],
        version=report["version"],
        engine=report["code"],
        baseline=c.digest(raw),
        matched=same,
        watch_status="Partial · reconstructed tail unconfirmed",
        watch=[
            {k: r[k] for k in ("t", "score", "origin")} for r in data["reconstructed"]
        ],
        coverage=report["coverage"],
        eligible=report["eligible"],
        top=report["top"],
    )


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1])), indent=2, ensure_ascii=False))
