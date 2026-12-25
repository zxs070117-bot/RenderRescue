"""A 66-second, 24 fps timeline with 533 completed tiny images. No real project files."""

from pathlib import Path
import tempfile
import time
import hashlib
from PIL import Image
from renderrescue.core import scan
from renderrescue.transfer import plan_transfer, transfer

with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    src, dst = base / "original", base / "destination"
    src.mkdir()
    dst.mkdir()
    for n in range(1, 534):
        Image.new("RGB", (64, 36), (n % 256, n * 3 % 256, n * 7 % 256)).save(
            src / f"shot_{n:04}.png"
        )
    (src / "shot_0534.png").write_bytes(b"deliberately truncated")

    def snapshot():
        return {f.name: hashlib.sha256(f.read_bytes()).digest() for f in src.iterdir()}

    reference = snapshot()
    report = scan(src, "shot_####.png", 1, 1584, settle_seconds=0)

    def pause(count, number):
        if count == 384:
            raise KeyboardInterrupt

    start = time.perf_counter()
    try:
        transfer(plan_transfer(report, dst, reserve=0), pause)
    except KeyboardInterrupt:
        pass
    retry = plan_transfer(report, dst, reserve=0)
    done = transfer(retry)
    assert reference == snapshot()
    assert done["kept"] == list(range(1, 385))
    assert done["copied"] == list(range(385, 534))
    assert done["holes"] == list(range(534, 1585))
    assert all(
        hashlib.sha256(f.read_bytes()).digest() == reference[f.name]
        for f in dst.glob("*.png")
    )
    print(
        "Synthetic 64x36 PNGs. Interrupted at 384. Kept 384, copied 149, remaining 1051. Original hash check passed."
    )
    print(
        "Transfer including retry and hash checks (seconds):",
        round(time.perf_counter() - start, 3),
    )
