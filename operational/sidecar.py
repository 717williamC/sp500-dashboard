"""Dependency-free opt-in writer for a private producer copy."""

import json
import os


def write_full(path, payload, watch, risk, sugg):
    """Only for the proposed opt-in producer hook. Never infer or append qualifiers."""
    doc = dict(
        schema="watchlist.full.v1",
        asof=payload["asof"],
        fund_asof=payload["fund_asof"],
        rules=payload["rules"],
    )
    for name, items in (("watch", watch), ("risk", risk), ("sugg", sugg)):
        if not (
            len(items) == payload[name + "_total"]
            and items[: len(payload[name])] == payload[name]
        ):
            raise ValueError("Producer slice")
        doc[name] = items
    raw = json.dumps(doc, allow_nan=False, separators=(",", ":")).encode()
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
    ) as stream:
        stream.write(raw)
