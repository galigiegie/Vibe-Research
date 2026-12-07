from __future__ import annotations

from pathlib import Path


NEEDLES = (
    "api.alpaca.markets",
    "paper-api.alpaca",
    "/v2/orders",
    "place_order",
    "submit_order",
)


def test_library_has_no_broker_order_surface() -> None:
    root = Path(__file__).resolve().parents[1] / "src"
    files = list(root.rglob("*.py"))
    assert files
    blob = "\n".join(path.read_text(encoding="utf-8") for path in files).lower()
    for needle in NEEDLES:
        assert needle not in blob
