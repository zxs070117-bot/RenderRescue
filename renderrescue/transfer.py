"""Resumable, source-read-only relocation of a stopped sequence."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat
import tempfile

from . import core
from .sequence import _copy_verified

MARKER = ".renderrescue-transfer.json"


def _identity(folder):
    s = folder.lstat()
    if not stat.S_ISDIR(s.st_mode) or folder.resolve(strict=True) != folder:
        raise ValueError("Destination folder changed or redirected.")
    return s.st_dev, s.st_ino


def _marker(path, data, create=False):
    if create:
        if any(path.parent.iterdir()):
            raise ValueError("Choose an empty destination. Existing files kept.")
        with tempfile.TemporaryDirectory(
            dir=path.parent, prefix=".rr-transfer-"
        ) as tmp:
            staged = Path(tmp) / "marker"
            with staged.open("x", encoding="utf-8") as f:
                json.dump(data, f)
                f.flush()
                os.fsync(f.fileno())
            core._install_new(staged, path)
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_size > 65536:
        raise ValueError("Invalid transfer record.")
    if json.loads(path.read_text(encoding="utf-8")) != data:
        raise ValueError(
            "This destination belongs to a different transfer. Choose an empty folder."
        )


def plan_transfer(report, target, reserve=512 * 1024**2):
    """Exact scope only. Never reuse a target solely because filenames match."""
    if type(reserve) is not int or reserve < 0:
        raise ValueError("Invalid reserve.")
    source = Path(report["folder"]).resolve(strict=True)
    target = Path(target).expanduser().resolve(strict=True)
    if source.samefile(target) or source in target.parents or target in source.parents:
        raise ValueError("Choose a separate, non-nested destination.")
    dest_id = _identity(target)
    held = [
        r["number"]
        for r in report["frames"]
        if r["status"] not in ("valid", "missing", "corrupt")
    ]
    if held:
        raise ValueError(
            "Review busy, mismatched or unverified frames first: "
            + core.compact_ranges(held)[:400]
        )
    if not report["counts"]["valid"]:
        raise ValueError("No verified images to transfer.")
    fields = ("folder", "pattern", "start", "end", "width", "height")
    marker = {"version": 1, **{k: report[k] for k in fields}}
    record = target / MARKER
    resume = os.path.lexists(record)
    if resume:
        _marker(record, marker)
    elif any(target.iterdir()):
        raise ValueError("Choose an empty destination or a matching transfer folder.")
    copy, kept, holes, conflicts, entries = [], [], [], [], []
    size = 0
    for row in report["frames"]:
        n = row["number"]
        name = core.frame_name(report["pattern"], n)
        src, dst = source / name, target / name
        if row["status"] != "valid":
            if os.path.lexists(dst):
                conflicts.append(n)
            else:
                holes.append(n)
            continue
        snap = tuple(row["snapshot"])
        if core._snap(src.lstat()) != snap:
            raise ValueError(f"Source frame {n} changed. Rescan.")
        if os.path.lexists(dst):
            if core._same_bytes(src, dst):
                kept.append(n)
                entries.append((n, src, snap, core._snap(dst.lstat())))
            else:
                conflicts.append(n)
        else:
            copy.append(n)
            entries.append((n, src, snap, None))
            size += row["bytes"]
    if conflicts:
        raise ValueError(
            "Destination conflicts. No files replaced: "
            + core.compact_ranges(conflicts)[:400]
        )
    free = shutil.disk_usage(target).free
    estimated = report["estimates"]["bytes_per_frame"] * len(holes)
    summary = dict(
        target=str(target),
        copy=copy,
        kept=kept,
        holes=holes,
        copy_bytes=size,
        free_bytes=free,
        reserve=reserve,
        estimated_render_bytes=estimated,
        same_volume=source.stat().st_dev == dest_id[0],
        resume=resume,
    )
    if free < size + reserve:
        raise ValueError("Insufficient destination space for copies and reserve.")
    return dict(summary=summary, marker=marker, identity=dest_id, entries=entries)


def transfer(plan, progress=None):
    """Publish only verified files. A second plan validates each completed copy."""
    summary = plan["summary"]
    target = Path(summary["target"])
    marker = plan["marker"]
    dims = (marker["width"], marker["height"])

    def guard():
        if _identity(target) != plan["identity"]:
            raise ValueError("Destination folder changed. Review again.")

    guard()
    if shutil.disk_usage(target).free < summary["copy_bytes"] + summary["reserve"]:
        raise ValueError("Insufficient destination space for copies and reserve.")
    _marker(target / MARKER, marker, create=not summary["resume"])
    copied = []
    checked = {}
    for n, src, snap, old in plan["entries"]:
        guard()
        dst = target / src.name
        if old is not None:
            if (
                core._snap(src.lstat()) != snap
                or core._snap(dst.lstat()) != old
                or not core._same_bytes(src, dst)
            ):
                raise ValueError(f"Previously copied frame {n} changed. Review again.")
            checked[dst] = old
            continue
        if progress:
            progress(len(copied), n)
        if shutil.disk_usage(target).free < snap[2] + summary["reserve"]:
            raise ValueError("Disk reserve reached. Repeat transfer to resume.")
        with tempfile.TemporaryDirectory(dir=target, prefix=".rr-copy-") as tmp:
            stage = Path(tmp) / src.name
            _copy_verified(src, stage, snap, dims)
            guard()
            core._install_new(stage, dst)
        copied.append(n)
        checked[dst] = core._snap(dst.lstat())
    guard()
    if any(core._snap(f.lstat()) != s for f, s in checked.items()):
        raise ValueError("Destination changed during transfer. Rescan.")
    if any(
        os.path.lexists(target / core.frame_name(marker["pattern"], n))
        for n in summary["holes"]
    ):
        raise ValueError("Another process wrote to an empty slot. Rescan.")
    return dict(
        folder=str(target), copied=copied, kept=summary["kept"], holes=summary["holes"]
    )
