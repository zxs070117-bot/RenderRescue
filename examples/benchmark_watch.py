"""Measure a cold scan, an unchanged watch refresh, and a modified frame."""
import tempfile
import time
from pathlib import Path
from PIL import Image
from renderrescue.core import scan

with tempfile.TemporaryDirectory() as td:
    for n in range(1, 41):
        Image.new("RGB", (1920,1080), (n,40,80)).save(Path(td)/f"{n:04}.png")
    cache={}
    for stage, expected in (("cold",0),("warm",40),("changed",39)):
        if stage=="changed":
            (Path(td)/"0018.png").write_bytes(b"broken")
        start=time.perf_counter()
        r=scan(td,"####.png",1,40,watch_cache=cache,settle_seconds=0)
        print(stage,round(time.perf_counter()-start,4),r["cached_frames"],r["counts"])
        assert r["cached_frames"]==expected
        assert r["counts"]["corrupt"]==int(stage=="changed")
