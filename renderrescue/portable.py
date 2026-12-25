"""A single-file mobile report. No filenames, directories or diagnostics exported."""

from __future__ import annotations
import base64
import io
import os
import json
from pathlib import Path
import stat
import tempfile

from . import core


def _still(root, row):
    from PIL import Image

    path = root / row["name"]
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or core._snap(before) != tuple(row["snapshot"]):
        raise ValueError("Source changed. Scan again.")
    try:
        with Image.open(path) as im:
            if im.width * im.height > 70_000_000:
                return None
            im.thumbnail((480, 270))
            clean = Image.new("RGB", im.size)
            clean.paste(im.convert("RGB"))
            buf = io.BytesIO()
            clean.save(buf, "JPEG", quality=84)
    except (OSError, Image.DecompressionBombError):
        return None
    if core._snap(path.lstat()) != core._snap(before):
        raise ValueError("Frame changed during export.")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _snapshot(report, thumbnails):
    rows = report["frames"]
    valid = [i for i, f in enumerate(rows) if f["status"] == "valid"]
    images = {}
    if thumbnails and valid:
        picks = {valid[round((len(valid) - 1) * i / 23)] for i in range(24)}
        for i in sorted(picks):
            image = _still(Path(report["folder"]), rows[i])
            if image:
                images[i] = image
    return dict(
        start=report["start"],
        width=report["width"],
        height=report["height"],
        states=[core.STATES.index(f["status"]) for f in rows],
        sizes=[f["bytes"] for f in rows],
        pictures=images,
        repairs=report["repair_ranges"],
        count=report["counts"]["valid"],
    )


def render(report, after=None, *, thumbnails=False, language="en"):
    if after is not None and any(
        after[k] != report[k] for k in ("start", "end", "pattern")
    ):
        raise ValueError("Comparison requires the same frame range and pattern.")
    data = {"zh": language == "zh", "sets": [_snapshot(report, thumbnails)]}
    if after is not None:
        data["sets"].append(_snapshot(after, thumbnails))
    encoded = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    template = Path(__file__).with_name("static") / "portable.html"
    return template.read_text(encoding="utf-8").replace("__RR_DATA__", encoded)


def save(output, html):
    out = Path(output).expanduser().absolute()
    if out.suffix.lower() != ".html" or not out.parent.is_dir():
        raise ValueError("Choose a new .html file inside an existing folder.")
    if os.name == "nt" and (":" in out.name or out.is_reserved()):
        raise ValueError("Choose a regular Windows filename.")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".rr-report-") as d:
        tmp = Path(d) / "report.html"
        tmp.write_text(html, encoding="utf-8")
        core._install_new(tmp, out)
    return str(out)
