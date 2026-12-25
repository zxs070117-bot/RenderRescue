"""Manual release gate. Run from the repo root or portable archive."""

import argparse
import hashlib
import json
import platform
import tempfile
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
if root.name == "tests":
    root = root.parent
    sys.path.insert(0, str(root))
from renderrescue import recovery, core

parser = argparse.ArgumentParser()
parser.add_argument("device", choices=("CPU", "CUDA", "OPTIX"))
parser.add_argument("--blender", default="blender")
a = parser.parse_args()
project = root / "examples/demo_project/recovery_demo.blend"
digest = hashlib.sha256(project.read_bytes()).hexdigest()
with tempfile.TemporaryDirectory(prefix="RR 实测 ") as tmp:
    meta = recovery.inspect_project(project, blender=a.blender, probe_device=a.device)
    result = recovery.recover_frames(
        project,
        tmp,
        "shot_####.png",
        [1, 2],
        device=a.device,
        blender=a.blender,
        timeout=300,
    )
    repeat = recovery.recover_frames(
        project,
        tmp,
        "shot_####.png",
        [1, 2],
        device=a.device,
        blender=a.blender,
        settle_seconds=0,
    )
    report = core.scan(
        tmp, "shot_####.png", 1, 2, expected_size=(320, 180), settle_seconds=0
    )
    if (
        report["counts"]["valid"] != 2
        or result["installed"] != [1, 2]
        or repeat["preserved"] != [1, 2]
        or digest != hashlib.sha256(project.read_bytes()).hexdigest()
    ):
        raise RuntimeError("Verification failed")
    print(
        json.dumps(
            dict(
                system=platform.platform(),
                blender=meta["blender_version"],
                selection=result["device_selection"],
                decoded=2,
                preserved=2,
                seconds_per_frame=result["timing"]["seconds_per_frame"],
            ),
            ensure_ascii=True,
        )
    )
