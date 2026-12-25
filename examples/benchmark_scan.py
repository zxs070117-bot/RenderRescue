"""Reproducible, tiny-file scan benchmark (not a production render benchmark)."""
from __future__ import annotations
import json
from pathlib import Path
import sys
import tempfile
import time

from PIL import Image
from renderrescue.core import scan

def main():
    with tempfile.TemporaryDirectory(prefix="renderrescue-bench-") as d:
        path = Path(d)
        # 66-second shot at 24fps. Simulate stopping after 533 frames.
        for i in range(1,534):
            Image.new("RGB", (64,36), (i%256, i*3%256, i*7%256)).save(path/f"shot_{i:04}.png")
        (path/"shot_0534.png").write_bytes(b"truncated test file")
        t0 = time.perf_counter()
        report=scan(path,"shot_####.png",1,1584,settle_seconds=0,
                    expected_size=(64,36),seconds_per_frame=12)
        result={"fixture": "533 tiny 64x36 PNGs, 1 corrupt, 1050 absent, original procedural images",
                "elapsed_seconds":round(time.perf_counter()-t0,3),
                "counts": report["counts"], "repair_ranges": report["repair_ranges"],
                "estimated_remaining_seconds":report["estimates"]["remaining_seconds"],
                "note":"Synthetic local scan; not a 4K benchmark or render-speed claim."}
        assert result["counts"]==dict(valid=533,missing=1050,corrupt=1,busy=0,unverified=0,mismatch=0)
        assert result["repair_ranges"]=="534-1584"
        assert result["estimated_remaining_seconds"]==1051*12
        print(json.dumps(result, indent=2))
if __name__=="__main__":
    main()
