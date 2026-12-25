"""Build portable Windows x64 archive from pinned, hash-verified artifacts."""

import hashlib
from pathlib import Path
import shutil
import tempfile
import urllib.request
import zipfile
import sys

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip": "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38",
    "https://files.pythonhosted.org/packages/d7/ed/1b16fb66a37e1b9e41370b93b2c614c7da761a5b2a41dc333f7af4639962/pillow-13.0.0-cp313-cp313-win_amd64.whl": "9dda0788a9932776a75d8bcc020076edc308ce2508b51f6739a45e3158b3fc42",
}


def build(wheel, cache):
    cache.mkdir(parents=True, exist_ok=True)
    name = "RenderRescue-0.2.0rc3-Windows-x64"
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / name
        runtime = base / "runtime"
        runtime.mkdir(parents=True)
        for url, digest in FILES.items():
            archive = cache / url.split("/")[-1]
            if not archive.exists():
                with (
                    urllib.request.urlopen(url, timeout=120) as r,
                    archive.open("xb") as f,
                ):
                    shutil.copyfileobj(r, f)
            if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
                raise ValueError("Unexpected download hash: " + archive.name)
            with zipfile.ZipFile(archive) as z:
                z.extractall(runtime)
        with zipfile.ZipFile(wheel) as z:
            z.extractall(runtime)
        shutil.copytree(ROOT / "docs", base / "docs")
        for item in (
            "LICENSE",
            "README.md",
            "README.zh-CN.md",
            "SECURITY.md",
            "CONTRIBUTING.md",
        ):
            shutil.copyfile(ROOT / item, base / item)
        (base / "examples").mkdir(exist_ok=True)
        shutil.copyfile(
            ROOT / "examples/create_demo_blend.py",
            base / "examples/create_demo_blend.py",
        )
        for item in (ROOT / "packaging/windows").iterdir():
            if item.is_file():
                if item.suffix == ".cmd":
                    (base / item.name).write_text(
                        item.read_text(encoding="ascii"),
                        encoding="ascii",
                        newline="\r\n",
                    )
                else:
                    shutil.copyfile(item, base / item.name)
        shutil.copyfile(ROOT / "tests/device_check.py", base / "device_check.py")
        shutil.copytree(ROOT / "examples/demo_project", base / "examples/demo_project")
        for item in (
            "python.exe",
            "python313.dll",
            "python313.zip",
            "LICENSE.txt",
            "PIL/_imaging.cp313-win_amd64.pyd",
            "renderrescue/_blender_bridge.py",
            "renderrescue/static/app.js",
        ):
            assert (runtime / item).is_file(), item
        print(shutil.make_archive(str(wheel.parent / name), "zip", tmp, name))


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
