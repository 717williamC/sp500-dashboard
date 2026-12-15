"""Read a local evidence directory. Report to stdout only."""

import argparse
import json
from pathlib import Path
from .source import ingest, sec_packet
from .pilot import paired


def audit(files):
    panel = ingest(files)
    m = panel.manifest
    result = dict(
        kind=m["kind"],
        session=m["end"],
        provider=m["provider"],
        license=m["license"],
        method=m["method"],
        published=m["published"],
        retrieved=m["retrieved"],
        coverage=panel.coverage(),
        fundamentals={},
    )
    if m["kind"] == "research":
        for k in ("provider", "license", "method", "published", "retrieved"):
            result.pop(k)
    if m["kind"] == "synthetic" and len(panel.levels) == 126:
        result.update(paired(panel))
    for sid, row in m["universe"].items():
        if row["role"] == "stock":
            try:
                result["fundamentals"][sid] = sec_packet(panel, sid, files)
            except (ValueError, KeyError, IndexError, TypeError) as e:
                result["fundamentals"][sid] = {"excluded": str(e)}
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    folder = cli.parse_args().directory
    files = {
        f.name: f.read_bytes()
        for f in folder.iterdir()
        if f.is_file() and not f.is_symlink()
    }
    print(json.dumps(audit(files), indent=2, allow_nan=False))
