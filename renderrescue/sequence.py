"""Read-only discovery and independent, byte-checked sequence assembly."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from . import core


def discover(folder):
    """Suggest trailing numeric runs only. Never infer intended render bounds."""
    groups = {}
    with os.scandir(folder) as entries:
        for entry in entries:
            if not entry.is_file(follow_symlinks=False):
                continue
            m = re.fullmatch(r"(.*?)([0-9]+)(\.[a-zA-Z]+)", entry.name)
            if not m or m[3].lower() not in core.FORMATS or len(m[2]) > 16:
                continue
            name = m[1] + "#" * len(m[2]) + m[3]
            try:
                core._pattern(name)
            except ValueError:
                continue
            n = int(m[2])
            group = groups.setdefault(
                name, dict(pattern=name, first=n, last=n, count=0)
            )
            group.update(
                first=min(group["first"], n),
                last=max(group["last"], n),
                count=group["count"] + 1,
            )
    return sorted(groups.values(), key=lambda x: (-x["count"], x["pattern"]))[:100]


def plan_assembly(report, alternate, parent):
    """Use only explicitly selected alternates, only for eligible holes."""
    root = Path(report["folder"]).resolve(strict=True)
    alternate = Path(alternate).expanduser().resolve(strict=True)
    parent = Path(parent).expanduser().resolve(strict=True)
    if not parent.is_dir() or not alternate.is_dir() or root.samefile(alternate):
        raise ValueError(
            "Select a separate alternate folder and an existing output parent."
        )
    dims = (report["width"], report["height"])
    if not all(dims):
        raise ValueError("Set the expected resolution and scan again.")
    entries, selected, blocked = [], [], []
    for row in report["frames"]:
        n = row["number"]
        name = core.frame_name(report["pattern"], n)
        if row["status"] == "valid":
            path = root / name
        elif row["status"] in ("missing", "corrupt"):
            path = alternate / name
            row = core.inspect_frame(path, settle_seconds=0, expected_size=dims)
            selected.append(n)
        else:
            blocked.append(n)
            continue
        if row["status"] != "valid":
            blocked.append(n)
            continue
        s = path.lstat()
        if not stat.S_ISREG(s.st_mode) or core._snap(s) != tuple(row["snapshot"]):
            raise ValueError(f"Frame {n} changed. Scan again.")
        entries.append((n, path, core._snap(s)))
    if blocked:
        raise ValueError(
            "No verified source for frames: " + core.compact_ranges(blocked)[:600]
        )
    if not entries:
        raise ValueError("Empty selection.")
    size = sum(s[2] for _, _, s in entries)
    return dict(
        parent=parent,
        entries=entries,
        dimensions=dims,
        alternate_frames=selected,
        total_bytes=size,
        free_bytes=shutil.disk_usage(parent).free,
    )


def _copy_verified(path, dest, snapshot, dims):
    if core._snap(path.lstat()) != snapshot:
        raise ValueError("Source changed after review: " + path.name)
    h = hashlib.sha256()
    with path.open("rb") as src, dest.open("xb") as out:
        if core._snap(os.fstat(src.fileno())) != snapshot:
            raise ValueError("Source changed while opening.")
        for block in iter(lambda: src.read(1024 * 1024), b""):
            h.update(block)
            out.write(block)
        out.flush()
        os.fsync(out.fileno())
    if core._snap(path.lstat()) != snapshot:
        raise ValueError("Source changed during copy.")
    check = hashlib.sha256()
    with dest.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            check.update(block)
    if (
        h.digest() != check.digest()
        or core.inspect_frame(dest, settle_seconds=0, expected_size=dims)["status"]
        != "valid"
    ):
        raise ValueError("Copy verification failed: " + path.name)
    return h.hexdigest()


def assemble(plan, progress=None, reserve=0):
    """Always create a unique folder. Only receipt-bearing folders are complete."""
    parent = plan["parent"]
    if reserve < 0 or shutil.disk_usage(parent).free < plan["total_bytes"] + reserve:
        raise ValueError("Insufficient space for a separate sequence and reserve.")
    out = Path(tempfile.mkdtemp(dir=parent, prefix="RenderRescue-"))
    receipt = {"frames": {}, "alternate_frames": plan["alternate_frames"]}
    try:
        for index, (n, path, snapshot) in enumerate(plan["entries"]):
            if progress:
                progress(index, n)
            if shutil.disk_usage(out).free < snapshot[2] + reserve:
                raise ValueError("Disk reserve reached.")
            with tempfile.TemporaryDirectory(dir=out, prefix=".rr-assembly-") as stage:
                tmp = Path(stage) / path.name
                digest = _copy_verified(path, tmp, snapshot, plan["dimensions"])
                core._install_new(tmp, out / path.name)
                receipt["frames"][path.name] = digest
        receipt["dimensions"] = plan["dimensions"]
        receipt["schema"] = 1
        with tempfile.NamedTemporaryFile(
            dir=out, mode="w", delete=False, encoding="utf-8"
        ) as f:
            json.dump(receipt, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        tmp = Path(f.name)
        core._install_new(tmp, out / "verified.json")
        tmp.unlink(missing_ok=True)
    except (OSError, ValueError, RuntimeError) as exc:
        raise ValueError(f"{exc} Incomplete output retained at {out}") from exc
    return dict(
        folder=str(out),
        count=len(receipt["frames"]),
        alternate_frames=plan["alternate_frames"],
    )


def _unique(items):
    data = {}
    for key, value in items:
        if key in data:
            raise ValueError("Duplicate field in verification record.")
        data[key] = value
    return data


def verify_receipt(directory):
    """Check only named local images. Never open paths supplied by a manifest outside its directory."""
    root = Path(directory).expanduser().resolve(strict=True)
    record = root / "verified.json"
    before = record.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > 128 * 1024**2:
        raise ValueError("Invalid verification record.")
    try:
        data = json.loads(record.read_bytes(), object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("Invalid verification record.") from exc
    frames = data.get("frames") if isinstance(data, dict) else None
    if not isinstance(frames, dict) or not 1 <= len(frames) <= core.MAX_FRAMES:
        raise ValueError("Missing or invalid frames list.")
    for name, digest in frames.items():
        if (
            not re.fullmatch(r"[^/\\:*?\"<>|\x00-\x1f]{1,255}", name)
            or re.match(
                r"(?i)^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]) *(?:\.|$)", name
            )
            or Path(name).suffix.lower() not in core.FORMATS
            or not isinstance(digest, str)
            or not re.fullmatch(r"[a-f0-9]{64}", digest)
        ):
            raise ValueError("Invalid image name or digest in verification record.")
    problems = {}
    for name, digest in frames.items():
        path = root / name
        try:
            s = path.lstat()
            if not stat.S_ISREG(s.st_mode):
                problems[name] = "not a regular file"
                continue
            h = hashlib.sha256()
            with path.open("rb") as f:
                if core._snap(os.fstat(f.fileno())) != core._snap(s):
                    problems[name] = "changed"
                    continue
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(block)
            if core._snap(path.lstat()) != core._snap(s):
                problems[name] = "changed"
            elif h.hexdigest() != digest:
                problems[name] = "digest mismatch"
        except FileNotFoundError:
            problems[name] = "missing"
        except OSError:
            problems[name] = "unreadable"
    if core._snap(record.lstat()) != core._snap(before):
        raise ValueError("Verification record changed while reading.")
    return dict(
        total=len(frames), matched=len(frames) - len(problems), problems=problems
    )
