"""Assemble the offline CPython 3.12 Linux x86-64 distribution from local wheels."""

import shutil
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
wheel, pillow = map(lambda a: Path(a).resolve(), sys.argv[1:3])
if "cp312-cp312-manylinux" not in pillow.name or not pillow.name.endswith("x86_64.whl"):
    raise SystemExit("Pass the Linux CPython 3.12 x86-64 Pillow wheel.")
name = "RenderRescue-0.2.0rc3-Linux-x86_64-py312"
with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp) / name
    (base / "wheels").mkdir(parents=True)
    for item in (wheel, pillow):
        shutil.copyfile(item, base / "wheels" / item.name)
    for item in (
        "LICENSE",
        "README.md",
        "README.zh-CN.md",
        "SECURITY.md",
        "CONTRIBUTING.md",
    ):
        shutil.copyfile(root / item, base / item)
    shutil.copytree(root / "docs", base / "docs")
    shutil.copytree(root / "examples/demo_project", base / "examples/demo_project")
    shutil.copyfile(
        root / "examples/create_demo_blend.py", base / "examples/create_demo_blend.py"
    )
    shutil.copy2(root / "packaging/linux-start.sh", base / "start.sh")
    print(shutil.make_archive(str(wheel.parent / name), "gztar", tmp, name))
