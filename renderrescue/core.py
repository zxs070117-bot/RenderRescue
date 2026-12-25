"""RenderRescue's deliberately conservative, local-only image-sequence operations.

A report is a snapshot, not a lock. Stop render workers before a repair/merge.
Pillow is optional for inspection of EXR-only jobs; FFmpeg is optional for
PNG/JPEG/TIFF-only scans. No caller-supplied shell fragments are executed.
"""

from __future__ import annotations

import errno
import json
import math
import os
import re
import shutil
import stat
import statistics
import struct
import subprocess
import tempfile
import time
import warnings
from collections import Counter
from pathlib import Path

try:
    from PIL import Image, UnidentifiedImageError
except ImportError:  # package remains useful for EXR with FFmpeg
    Image = None
    UnidentifiedImageError = OSError

FORMATS = {
    ".png": "PNG",
    ".jpeg": "JPEG",
    ".jpg": "JPEG",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".exr": "EXR",
}
STATES = ("valid", "missing", "corrupt", "busy", "unverified", "mismatch")
MAX_FRAMES = 200_000


def _pattern(pattern):
    if (
        not isinstance(pattern, str)
        or not pattern.strip()
        or len(pattern) > 255
        or any(c in '/\\:*?"<>|' or ord(c) < 32 for c in pattern)
    ):
        raise ValueError(
            "Pattern must be a single portable filename, e.g. shot_####.png"
        )
    if re.match(r"(?i)^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]) *(?:\.|$)", pattern):
        raise ValueError("Reserved Windows device name")
    hashes = list(re.finditer(r"#+", pattern))
    if len(hashes) != 1 or len(hashes[0][0]) > 16:
        raise ValueError(
            "Use exactly one group of 1–16 # characters for the frame number"
        )
    if Path(pattern).suffix.lower() not in FORMATS:
        raise ValueError(
            "Supported sequence formats: PNG, JPEG, single-page TIFF, scanline EXR"
        )
    m = hashes[0]
    return pattern[: m.start()], len(m[0]), pattern[m.end() :]


def _format(spec, n):
    prefix, width, suffix = spec
    name = prefix + ("-" if n < 0 else "") + str(abs(n)).zfill(width) + suffix
    if len(name) > 255 or re.match(r"(?i)^(?:com|lpt)[1-9] *(?:\.|$)", name):
        raise ValueError("Expanded frame name is too long or reserved on Windows.")
    return name


def frame_name(pattern, number):
    """Return the exact Blender-style basename without touching the filesystem."""
    if type(number) is not int:
        raise ValueError("Frame number must be an integer")
    return _format(_pattern(pattern), number)


def compact_ranges(numbers):
    values = sorted(set(numbers))
    if not values:
        return ""
    out = []
    start = prev = values[0]
    for value in values[1:]:
        if value != prev + 1:
            out.append(str(start) if start == prev else f"{start}-{prev}")
            start = value
        prev = value
    out.append(str(start) if start == prev else f"{start}-{prev}")
    return ",".join(out)


def _range(start, end):
    if type(start) is not int or type(end) is not int or end < start:
        raise ValueError("Provide an inclusive integer range with end >= start")
    if end - start + 1 > MAX_FRAMES:
        raise ValueError(f"Limit each scan to {MAX_FRAMES:,} frames")
    return range(start, end + 1)


def _seconds(x, minimum=0):
    if (
        isinstance(x, bool)
        or not isinstance(x, (int, float))
        or not math.isfinite(x)
        or x < minimum
    ):
        raise ValueError("Invalid time value")
    return float(x)


def _size(size):
    if size is None:
        return None
    if (
        not isinstance(size, (list, tuple))
        or len(size) != 2
        or any(type(v) is not int or v < 1 for v in size)
    ):
        raise ValueError(
            "Expected size must be (positive integer width, positive integer height)"
        )
    return tuple(size)


def _snap(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def _same_open_file(stream, path, expected):
    """Check identity without mixing Windows path and descriptor metadata."""
    opened = os.fstat(stream.fileno())
    if os.name != "nt":
        return _snap(opened) == expected
    # Windows path stat and fstat can expose different file identifiers or
    # timestamp precision. Compare two descriptors and recheck the full path
    # snapshot independently. Reject filesystems without usable identifiers.
    if _snap(path.lstat()) != expected or opened.st_size != expected[2]:
        return False
    with path.open("rb") as other:
        current = os.fstat(other.fileno())
        if not opened.st_ino or _snap(opened) != _snap(current):
            return False
        return _snap(path.lstat()) == expected


class _Unsupported(Exception):
    """The file cannot be verified, so we must not call it corrupt."""


def _decode_pillow(path, expected):
    if Image is None:
        raise _Unsupported("Pillow is not installed")
    # Never loosen Pillow's safety limits, and don't treat those limits as corruption.
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(path) as im:
                if im.format != expected:
                    raise ValueError(f"Expected {expected} bytes, found {im.format}")
                if getattr(im, "n_frames", 1) != 1:
                    raise _Unsupported(
                        "Multi-image/animated input is not a single rendered frame"
                    )
                size = im.size
                im.verify()
            with Image.open(path) as im:
                im.load()  # headers alone cannot establish a usable frame
            if expected == "PNG":
                with open(path, "rb") as f:
                    f.seek(-12, 2)
                    if f.read(12) != b"\0\0\0\0IEND\xaeB`\x82":
                        # Distinguish a genuinely cut-off terminal chunk from
                        # decodable PNGs with unusual trailing metadata.
                        size_bytes = f.tell()
                        f.seek(8)
                        while f.tell() + 12 <= size_bytes:
                            head = f.read(8)
                            length, kind = struct.unpack(">I4s", head)
                            if f.tell() + length + 4 > size_bytes:
                                break
                            if kind == b"IEND":
                                if length != 0 or f.read(4) != bytes.fromhex(
                                    "ae426082"
                                ):
                                    raise ValueError("Invalid terminal PNG chunk")
                                raise _Unsupported(
                                    "Unexpected data following valid PNG end marker"
                                )
                            f.seek(length + 4, 1)
                        raise ValueError("Truncated PNG end marker")
            return size
        except (
            Image.DecompressionBombWarning,
            Image.DecompressionBombError,
            MemoryError,
        ) as exc:
            raise _Unsupported("Image exceeds decoder safety limits") from exc
        except OSError as exc:
            if getattr(exc, "errno", None) in (
                errno.EACCES,
                errno.EPERM,
                errno.EIO,
                errno.ENOMEM,
            ):
                raise _Unsupported(f"Image cannot be read: {exc}") from exc
            if (
                "not available" in str(exc).lower()
                or "not supported" in str(exc).lower()
                or "unsupported" in str(exc).lower()
            ):
                raise _Unsupported(str(exc)) from exc
            raise


def _exr_size(f):
    # Bound the header walk and never trust on-disk attribute lengths.
    def word():
        out = bytearray()
        for _ in range(256):
            c = f.read(1)
            if not c:
                raise ValueError("Truncated EXR header")
            if c == b"\0":
                return bytes(out)
            out.extend(c)
        raise ValueError("EXR header string too long")

    head = f.read(8)
    if len(head) != 8 or head[:4] != b"\x76\x2f\x31\x01":
        raise ValueError("Wrong or truncated EXR signature")
    ver = struct.unpack("<I", head[4:])[0]
    if ver & 0xFF != 2 or ver & ~0x4FF:
        raise _Unsupported(
            "Only ordinary non-deep, single-part scanline EXR is supported"
        )
    dims = None
    windows = {}
    while f.tell() <= 8 * 1024 * 1024:
        name = word()
        if not name:
            break
        typ = word()
        sz = f.read(4)
        if len(sz) != 4:
            raise ValueError("Truncated EXR attribute")
        n = struct.unpack("<I", sz)[0]
        if n > 8 * 1024 * 1024:
            raise _Unsupported("Unusually large EXR metadata")
        if name in (b"dataWindow", b"displayWindow") and typ == b"box2i" and n == 16:
            raw = f.read(16)
            if len(raw) != 16:
                raise ValueError("Truncated EXR data window")
            windows[name] = struct.unpack("<iiii", raw)
            if name == b"dataWindow":
                x0, y0, x1, y1 = windows[name]
                dims = (x1 - x0 + 1, y1 - y0 + 1)
        elif name == b"channels" and typ == b"chlist":
            # FFmpeg may silently select a subset of multilayer EXR channels.
            # Do not claim the other layers or passes were validated.
            raw = f.read(n)
            if len(raw) != n:
                raise ValueError("Truncated EXR channel list")
            pos = 0
            channels = []
            while pos < len(raw) and raw[pos] != 0:
                end = raw.find(b"\0", pos)
                if end < 0 or end + 17 > len(raw):
                    raise ValueError("Malformed EXR channel list")
                channels.append(raw[pos:end])
                pos = end + 17
            if not channels or set(channels) not in (
                {b"R", b"G", b"B"},
                {b"R", b"G", b"B", b"A"},
                {b"Y"},
                {b"Y", b"A"},
            ):
                raise _Unsupported(
                    "Multilayer or nonstandard EXR channels need a dedicated verifier"
                )
        else:
            f.seek(n, 1)
    else:
        raise _Unsupported("EXR header above verification limit")
    if dims is None or min(dims) < 1:
        raise ValueError("Invalid EXR data window")
    if windows.get(b"displayWindow") != windows[b"dataWindow"]:
        raise _Unsupported("Cropped/overscan EXR windows require a dedicated verifier")
    if dims[0] * dims[1] > 90_000_000:
        raise _Unsupported("EXR exceeds 90 megapixel verification limit")
    return dims


def _decode_exr(path):
    with open(path, "rb") as f:
        size = _exr_size(f)
    prog = shutil.which("ffmpeg")
    if not prog:
        raise _Unsupported("FFmpeg is needed to fully decode EXR pixels")
    try:
        p = subprocess.run(
            [
                prog,
                "-v",
                "error",
                "-nostdin",
                "-xerror",
                "-err_detect",
                "explode",
                "-threads",
                "1",
                "-f",
                "image2",
                "-pattern_type",
                "none",
                "-c:v",
                "exr",
                "-i",
                str(path.absolute()),
                "-frames:v",
                "1",
                "-f",
                "null",
                "-",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise _Unsupported("EXR decoder unavailable or timed out") from exc
    if p.returncode:
        reason = p.stderr.decode(errors="replace").strip()[-350:]
        # FFmpeg sometimes uses a generic 'Invalid data' for unsupported EXRs;
        # a conservative uncertainty is preferable to overwriting a good frame.
        raise _Unsupported("EXR could not be fully decoded: " + reason)
    return size


def inspect_frame(path, *, settle_seconds=3.0, expected_size=None):
    """Inspect one exact regular file; never open an image for writing.

    A newly touched file is 'busy' rather than 'corrupt'. Any metadata change
    during decode also makes it busy. No heuristic proves a writer has stopped.
    """
    path = Path(path)
    settle = _seconds(settle_seconds)
    dims = _size(expected_size)
    row = dict(
        name=path.name,
        status="unverified",
        reason="",
        bytes=0,
        mtime_ns=None,
        width=None,
        height=None,
    )

    def result(status, reason):
        row.update(status=status, reason=reason)
        return row

    try:
        before = path.lstat()
    except FileNotFoundError:
        return result("missing", "No file with this exact name")
    except OSError as e:
        return result("unverified", str(e))
    row.update(
        snapshot=_snap(before), bytes=before.st_size, mtime_ns=before.st_mtime_ns
    )
    if not stat.S_ISREG(before.st_mode):
        return result(
            "unverified",
            "Not an ordinary file; links and directories are never followed",
        )
    if settle > 0 and (time.time_ns() - before.st_mtime_ns) / 1e9 < settle:
        return result("busy", "Recently modified; wait and rescan")
    if not before.st_size:
        return result(
            "corrupt",
            "Empty file or Blender placeholder. Confirm all workers have stopped.",
        )
    code = FORMATS.get(path.suffix.lower())
    if not code:
        return result("unverified", "Unknown file extension")
    try:
        w, h = _decode_exr(path) if code == "EXR" else _decode_pillow(path, code)
        row["width"], row["height"] = w, h
        if dims is not None and (w, h) != dims:
            result("mismatch", f"Expected {dims[0]}×{dims[1]}, got {w}×{h}")
        else:
            result("valid", "Pixels decoded")
    except _Unsupported as e:
        result("unverified", str(e))
    except (PermissionError, MemoryError) as e:
        result("unverified", str(e))
    except (ValueError, OSError, SyntaxError, EOFError, struct.error) as e:
        if isinstance(e, OSError) and e.errno is not None:
            return result("unverified", str(e))
        result("corrupt", str(e) or "Incomplete or unreadable image")
    except (
        Exception
    ) as e:  # An unexpected decoder failure is not evidence of corruption.
        result("unverified", f"Decoder could not certify image: {e}")
    try:
        if _snap(before) != _snap(path.lstat()):
            return result("busy", "File changed during inspection")
    except OSError:
        return result("busy", "File disappeared during inspection")
    return row


def scan(
    folder,
    pattern,
    start,
    end,
    *,
    settle_seconds=3.0,
    expected_size=None,
    seconds_per_frame=None,
    watch_cache=None,
):
    """Validate only exact requested names. No prefix mixing, auto-deletion or repair."""
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Select an existing image-sequence directory")
    spec = _pattern(pattern)
    frames = _range(start, end)
    _seconds(settle_seconds)
    dims = _size(expected_size)
    if seconds_per_frame is not None:
        _seconds(seconds_per_frame)
        if seconds_per_frame <= 0:
            raise ValueError("Seconds per frame must be positive")
    rows = []
    reused = 0
    fresh = {}
    for i in frames:
        path = root / _format(spec, i)
        key = (path, settle_seconds, dims)
        item = watch_cache.get(key) if watch_cache is not None else None
        if item:
            try:
                if _snap(path.lstat()) != item["snapshot"]:
                    item = None
            except OSError:
                item = None
        if item is None:
            item = inspect_frame(
                path, settle_seconds=settle_seconds, expected_size=dims
            )
        else:
            reused += 1
        if watch_cache is not None and item["status"] == "valid":
            fresh[key] = item
        rows.append(dict(number=i, **item))
    if watch_cache is not None:
        watch_cache.clear()
        watch_cache.update(fresh)
    notes = []
    inferred = dims is None
    if inferred:
        sizes = Counter(
            (x["width"], x["height"]) for x in rows if x["status"] == "valid"
        )
        if sizes:
            top, hits = sizes.most_common(1)[0]
            if hits * 2 > sum(sizes.values()):
                dims = top
                for x in rows:
                    if x["status"] == "valid" and (x["width"], x["height"]) != top:
                        x.update(
                            status="mismatch",
                            reason=f"Does not match majority size {top[0]}×{top[1]}",
                        )
            else:
                for x in rows:
                    if x["status"] == "valid":
                        x.update(
                            status="unverified",
                            reason="Mixed image sizes; specify expected dimensions",
                        )
                notes.append(
                    "No majority image size. Supply the intended resolution before merging or previewing."
                )
    counts = dict.fromkeys(STATES, 0)
    for x in rows:
        counts[x["status"]] += 1
    repair = [x["number"] for x in rows if x["status"] in ("missing", "corrupt")]
    valid = [x for x in rows if x["status"] == "valid"]
    if any(counts[k] for k in ("busy", "unverified", "mismatch")):
        notes.append(
            "Busy, unverifiable and dimension-mismatched files are excluded from the repair plan."
        )
    typical = math.ceil(statistics.median(x["bytes"] for x in valid)) if valid else None
    cost = typical * len(repair) if typical is not None else (0 if not repair else None)
    sec = seconds_per_frame
    basis = "user input" if sec is not None else "insufficient evidence"
    if sec is None:
        gaps = [
            (b["mtime_ns"] - a["mtime_ns"]) / 1e9
            for a, b in zip(valid, valid[1:])
            if b["number"] == a["number"] + 1 and b["mtime_ns"] > a["mtime_ns"]
        ]
        if len(gaps) >= 3 and statistics.median(gaps) >= 0.2:
            sec = statistics.median(gaps)
            basis = "median adjacent-frame modification interval; only meaningful for sequential rendering, not copied/parallel jobs"
    elapsed = sec * len(repair) if sec is not None else (0 if not repair else None)
    try:
        free = shutil.disk_usage(root).free
    except OSError:
        free = None
    if free is not None and cost and cost > free:
        notes.append(
            "Estimated additional image bytes exceed free space on the scanned volume."
        )
    return dict(
        folder=str(root),
        pattern=pattern,
        start=start,
        end=end,
        width=dims[0] if dims else None,
        height=dims[1] if dims else None,
        size_basis="majority of decodable images" if inferred else "caller",
        frames=rows,
        cached_frames=reused,
        counts=counts,
        repair_frames=repair,
        repair_ranges=compact_ranges(repair),
        estimates=dict(
            bytes_per_frame=typical,
            remaining_bytes=cost,
            free_bytes=free,
            seconds_per_frame=sec,
            remaining_seconds=elapsed,
            time_basis=basis,
            space_basis="median valid image size × planned frame count; excludes temp files, MP4, backups and unverified frames",
        ),
        warnings=notes,
    )


def _same_bytes(a, b):
    sa, sb = a.lstat(), b.lstat()
    if not all(stat.S_ISREG(s.st_mode) for s in (sa, sb)) or sa.st_size != sb.st_size:
        return False
    with a.open("rb") as fa, b.open("rb") as fb:
        while True:
            x, y = fa.read(1024 * 1024), fb.read(1024 * 1024)
            if x != y:
                return False
            if not x:
                break
    return _snap(sa) == _snap(a.lstat()) and _snap(sb) == _snap(b.lstat())


def _install_new(tmp, dest):
    """Publish a complete same-volume temporary file without clobbering dest."""
    try:
        os.link(tmp, dest)
    except FileExistsError:
        raise
    except OSError as e:
        if os.name == "nt" and e.errno in (
            errno.EPERM,
            errno.ENOTSUP,
            errno.EACCES,
            errno.EINVAL,
        ):
            # Unlike POSIX rename(), Windows rename() fails if the target exists.
            os.rename(tmp, dest)
        else:
            raise RuntimeError(
                "No safe no-overwrite publication on this filesystem: " + str(e)
            ) from e


def merge(
    source,
    dest,
    pattern,
    start,
    end,
    *,
    settle_seconds=3.0,
    expected_size=None,
    apply=False,
    capture=False,
    approved=None,
):
    """Copy verified frames into genuinely empty slots; never replace existing data.

    An existing byte-identical frame is reported separately; *all* other
    pre-existing entries are conflicts. Dry-run performs no writes. Staging in
    the destination directory and a no-replace publication avoid partial frames.
    """
    source, dest = (Path(p).expanduser().resolve(strict=True) for p in (source, dest))
    if source == dest:
        raise ValueError("Source and destination must be different folders")
    if not source.is_dir() or not dest.is_dir():
        raise ValueError("Both directories must already exist")
    _range(start, end)
    _pattern(pattern)
    _seconds(settle_seconds)
    expected_size = _size(expected_size)
    dest_scan = scan(
        dest,
        pattern,
        start,
        end,
        settle_seconds=settle_seconds,
        expected_size=expected_size,
    )
    if (
        expected_size is None
        and not dest_scan["width"]
        and any(x["width"] for x in dest_scan["frames"])
    ):
        raise ValueError("Destination has mixed image sizes; supply expected_size")
    dims = expected_size or (
        (dest_scan["width"], dest_scan["height"]) if dest_scan["width"] else None
    )
    src_scan = scan(
        source, pattern, start, end, settle_seconds=settle_seconds, expected_size=dims
    )
    dims = dims or (
        (src_scan["width"], src_scan["height"]) if src_scan["width"] else None
    )
    result = {
        k: []
        for k in (
            "copied",
            "would_copy",
            "identical",
            "conflicts",
            "skipped",
            "details",
        )
    }
    result["cleanup_warnings"] = []
    result["copy_errors"] = {}
    if capture:
        result["donor_snapshots"] = {}

    def note(key, n, why):
        result[key].append(n)
        result["details"].append(dict(number=n, action=key, reason=why))

    for sr, dr in zip(src_scan["frames"], dest_scan["frames"]):
        n, name = sr["number"], sr["name"]
        src, dst = source / name, dest / name
        if sr["status"] != "valid":
            note("skipped", n, "Source " + sr["status"] + ": " + sr["reason"])
            continue
        if dr["status"] != "missing":
            try:
                equal = dr["status"] == "valid" and _same_bytes(src, dst)
            except OSError:
                equal = False
            note(
                "identical" if equal else "conflicts",
                n,
                "Byte-identical"
                if equal
                else f"Existing destination ({dr['status']}); kept unchanged",
            )
            continue
        if approved is not None and approved.get(n) != sr["snapshot"]:
            raise ValueError(f"Donor frame {n} changed. Review again.")
        if not apply:
            if capture:
                result["donor_snapshots"][n] = sr["snapshot"]
            note("would_copy", n, "Verified source; destination absent at scan time")
            continue
        tmp = None
        try:
            before = src.lstat()
            if not stat.S_ISREG(before.st_mode) or _snap(before) != tuple(
                sr["snapshot"]
            ):
                result["copy_errors"][n] = "Source changed after scan"
                note("skipped", n, "Source changed after scan")
                continue
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=dest,
                prefix=".rr-stage-",
                suffix=src.suffix,
                delete=False,
            ) as tf:
                tmp = Path(tf.name)
                with src.open("rb") as sf:
                    if not _same_open_file(sf, src, _snap(before)):
                        raise RuntimeError("Source changed while opening")
                    shutil.copyfileobj(sf, tf, 1024 * 1024)
                tf.flush()
                os.fsync(tf.fileno())
            if _snap(before) != _snap(src.lstat()):
                result["copy_errors"][n] = "Source changed during copy"
                note("skipped", n, "Source changed during copy")
                continue
            check = inspect_frame(tmp, settle_seconds=0, expected_size=dims)
            if check["status"] != "valid":
                result["copy_errors"][n] = check["reason"]
                note(
                    "skipped", n, "Staged copy failed verification: " + check["reason"]
                )
                continue
            _install_new(tmp, dst)
            note("copied", n, "Validated and installed into an empty slot")
        except FileExistsError:
            note(
                "conflicts",
                n,
                "Another process created the destination; kept unchanged",
            )
        except (OSError, RuntimeError) as e:
            result["copy_errors"][n] = str(e)
            note("skipped", n, "Copy not installed: " + str(e))
            if getattr(e, "errno", None) == errno.ENOSPC:
                break
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError as exc:
                    # A transient file lock should not hide the true copy
                    # outcome. Never remove anything except our own temp file.
                    result["cleanup_warnings"].append(
                        f"Staging file retained: {tmp.name}: {exc}"
                    )
    return result


def _verify_movie(movie, encoder, wanted):
    """Independently decode the completed MP4; never rely on a requested frame cap."""
    probe_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    sibling = Path(encoder).parent / probe_name
    probe = (
        str(sibling)
        if sibling.is_file() and os.access(sibling, os.X_OK)
        else shutil.which("ffprobe")
    )
    if probe:
        cmd = [
            probe,
            "-v",
            "error",
            "-count_frames",
            "-show_entries",
            "stream=codec_type,codec_name,nb_read_frames",
            "-of",
            "json",
            str(movie),
        ]
    else:
        cmd = [
            encoder,
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-nostats",
            "-progress",
            "pipe:1",
            "-threads",
            "2",
            "-i",
            str(movie),
            "-map",
            "0:v:0",
            "-an",
            "-sn",
            "-f",
            "null",
            "-",
        ]
    check = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True)
    diag = check.stderr.decode(errors="replace").strip()
    if check.returncode or diag:
        raise RuntimeError(
            "MP4 decode verification failed; no preview published: " + diag[-700:]
        )
    try:
        if probe:
            streams = json.loads(check.stdout)["streams"]
            if (
                len(streams) != 1
                or streams[0].get("codec_name") != "h264"
                or streams[0].get("codec_type") != "video"
            ):
                raise ValueError("Preview should have exactly one H.264 video stream")
            count = int(streams[0]["nb_read_frames"])
        else:
            counts = re.findall(rb"^frame=\s*(\d+)\s*$", check.stdout, re.MULTILINE)
            if not counts:
                raise ValueError("Decoder did not report a frame count")
            count = int(counts[-1])
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise RuntimeError("Could not verify decoded MP4: " + str(e)) from e
    if count != wanted:
        raise RuntimeError(
            f"MP4 verification decoded {count} frames; expected {wanted}. No preview published."
        )
    return "ffprobe full frame count" if probe else "ffmpeg full decode count"


def preview(
    report, output, *, fps=24, skip_gaps=False, hold_gaps=False, ffmpeg="ffmpeg"
):
    """Encode an H.264 silent MP4 without modifying source files or existing movies.

    Default = consecutive run starting at the *requested* first frame. Opting
    into skip_gaps deliberately shortens the timeline, it does not interpolate.
    """
    if skip_gaps and hold_gaps:
        raise ValueError("Select only one gap mode.")
    _seconds(fps)
    if not 0.01 <= fps <= 240:
        raise ValueError("FPS must be between 0.01 and 240")
    output = Path(output).expanduser().absolute()
    if os.name == "nt" and (":" in output.name or output.is_reserved()):
        raise ValueError("Choose an ordinary Windows output name.")
    if output.suffix.lower() != ".mp4" or not output.parent.is_dir():
        raise ValueError("Select a new .mp4 path inside an existing directory")
    if os.path.lexists(output):
        raise FileExistsError("Preview output already exists; choose a new name")
    exe = shutil.which(str(ffmpeg))
    if not exe:
        raise RuntimeError(
            "FFmpeg was not found. Install it or supply its executable path."
        )
    root = Path(report["folder"]).resolve(strict=True)
    start, end, pattern = report["start"], report["end"], report["pattern"]
    span, spec = _range(start, end), _pattern(pattern)
    rows = report["frames"]
    if len(rows) != len(span):
        raise ValueError("Incomplete report: scan the sequence again")
    use, paths, snaps = [], [], []
    omitted = []
    ended = False
    for n, row in zip(span, rows):
        name = _format(spec, n)
        if row["number"] != n or row["name"] != name:
            raise ValueError("Invalid scan report; rescan")
        if row["status"] != "valid" or (ended and not (skip_gaps or hold_gaps)):
            omitted.append(n)
            if hold_gaps:
                if not paths:
                    raise ValueError("Hold mode requires a valid first frame.")
                use.append(use[-1])
                paths.append(paths[-1])
                snaps.append(snaps[-1])
            ended = True
            continue
        path = root / name
        s = path.lstat()
        if not stat.S_ISREG(s.st_mode) or _snap(s) != tuple(row["snapshot"]):
            raise RuntimeError(
                f"Frame {n} changed since inspection; rescan before exporting"
            )
        if any(c in str(path) for c in "\r\n"):
            raise ValueError(
                "Preview does not support newline characters in folder paths"
            )
        use.append(n)
        paths.append(path)
        snaps.append(_snap(s))
    if not paths:
        raise ValueError(
            "No valid contiguous prefix at the requested start (or no valid frames)"
        )
    # Manifest uses only exact paths generated from the validated pattern.
    # Numeric PTS is assigned at input fps so each source image yields one frame.
    with tempfile.TemporaryDirectory(
        dir=output.parent, prefix=".rr-preview-", ignore_cleanup_errors=True
    ) as td:
        td = Path(td)
        manifest = td / "input.ffconcat"
        with manifest.open("w", encoding="utf-8", newline="\n") as f:
            f.write("ffconcat version 1.0\n")
            for path in paths:
                quoted = path.as_posix().replace("'", "'\\''")
                f.write(f"file '{quoted}'\n")
        movie = td / "preview.mp4"
        cmd = [
            exe,
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-xerror",
            "-r",
            str(fps),
            "-f",
            "concat",
            "-safe",
            "0",
            "-protocol_whitelist",
            "file",
            "-i",
            str(manifest),
            "-map",
            "0:v:0",
            "-an",
            "-sn",
            "-vf",
            "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-frames:v",
            str(len(paths)),
            "-movflags",
            "+faststart",
            "-n",
            str(movie),
        ]
        p = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        if p.returncode or not movie.exists() or not movie.stat().st_size:
            raise RuntimeError(
                "FFmpeg could not finish the preview: "
                + p.stderr.decode(errors="replace").strip()[-1200:]
            )
        verified_by = _verify_movie(movie, exe, len(paths))
        for n, path, ss in zip(use, paths, snaps):
            if _snap(path.lstat()) != ss:
                raise RuntimeError(
                    f"Frame {n} changed while encoding; no movie published"
                )
        _install_new(movie, output)
    return dict(
        output=str(output),
        frames=use,
        count=len(use),
        duration_seconds=len(use) / fps,
        skipped_ranges=compact_ranges(omitted),
        mode="hold" if hold_gaps else "skip-gaps" if skip_gaps else "prefix",
        verified_by=verified_by,
        cleanup_warnings=[f"Temporary folder retained: {td.name}"]
        if td.exists()
        else [],
    )
