"""Read project metadata and restore selected frames with a real Blender executable.

Only frame names absent at publication time can be installed. Corrupt originals
remain intact; a validated alternate is retained in a separate job folder.
Stop writers before recovery. Use trusted projects with baked dependencies.
"""

from __future__ import annotations

import errno
import json
import math
import os
import queue
import re
import sys
import secrets
import statistics
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Iterable

from .core import frame_name, inspect_frame


class RecoveryError(ValueError):
    """A project, device, render, or publication guard failed."""


_FORMATS = {
    "PNG": {".png"},
    "JPEG": {".jpg", ".jpeg"},
    "TIFF": {".tif", ".tiff"},
    "OPEN_EXR": {".exr"},
}
_DEVICES = {"PROJECT", "CPU", "CUDA", "OPTIX"}
_MAX_FRAMES = 1_000_000
_BRIDGE = Path(__file__).with_name("_blender_bridge.py").resolve()


def _project_path(blend):
    try:
        p = Path(blend).expanduser().resolve(strict=True)
    except OSError as exc:
        raise RecoveryError(f"Cannot find project: {blend}") from exc
    if not p.is_file() or p.suffix.lower() != ".blend":
        raise RecoveryError("A saved .blend project is required.")
    return p


def _file_snapshot(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns


def _windows_blender(env):
    """Prefer stable numeric Foundation installs, then the default Steam library."""
    folders = [
        Path(env[k]) for k in ("ProgramFiles", "ProgramFiles(x86)") if env.get(k)
    ]
    candidates = []
    for folder in folders:
        for item in (folder / "Blender Foundation").glob("Blender */blender.exe"):
            match = re.fullmatch(
                r"Blender (\d+(?:\.\d+)*)(?: LTS)?", item.parent.name, re.I
            )
            if match and item.is_file():
                candidates.append((tuple(map(int, match[1].split("."))), str(item)))
    if candidates:
        return max(candidates)[1]
    for folder in folders:
        item = folder / "Steam/steamapps/common/Blender/blender.exe"
        if item.is_file():
            return str(item)
    return None


def _tool(name):
    raw = os.fspath(name)
    candidate = Path(raw).expanduser()
    if candidate.is_absolute() or candidate.parent != Path(".") or os.sep in raw:
        exe = str(candidate.resolve()) if candidate.is_file() else None
    else:
        exe = shutil.which(raw)
    if not exe and raw == "blender":
        if os.name == "nt":
            exe = _windows_blender(os.environ)
        elif sys.platform == "darwin":
            mac = Path("/Applications/Blender.app/Contents/MacOS/Blender")
            exe = str(mac) if mac.is_file() else None
    if not exe:
        raise RecoveryError(
            f"Blender executable not found: {raw}. Specify the path to Blender."
        )
    return exe


def _timeout(value):
    if value is None:
        return
    if not math.isfinite(value) or value <= 0:
        raise RecoveryError("timeout must be a positive number of seconds")


def _free_bytes(path):
    """Best-effort measurement on the volume that will hold the frames."""
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def _reserve_check(free, reserve):
    if reserve and free is None:
        raise RecoveryError(
            "Cannot check available output disk space; refusing to start with a configured reserve."
        )
    if reserve and free < reserve:
        raise RecoveryError(
            f"Disk reserve reached: {free:,} bytes free; {reserve:,} bytes required. No additional frames started."
        )


def _stop_child(proc):
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    except ProcessLookupError:
        pass


def _invoke(exe, request_path, config, on_event, timeout, cancel=None):
    """Run the bridge, draining stdout concurrently (works on Windows too)."""
    _timeout(timeout)
    token = secrets.token_hex(16)
    config = {**config, "token": token}
    request_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    prefix = "RR-EVENT:" + token + ":"
    args = [
        exe,
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "71",
        "--python",
        str(_BRIDGE),
        "--",
        str(request_path),
    ]
    try:
        proc = subprocess.Popen(
            args,
            cwd=str(request_path.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            shell=False,
            start_new_session=os.name != "nt",
        )
    except OSError as exc:
        raise RecoveryError(f"Unable to launch Blender: {exc}") from exc
    out = proc.stdout
    assert out is not None
    events = queue.Queue(maxsize=128)
    stop = threading.Event()

    def deliver(value):
        while not stop.is_set():
            try:
                events.put(value, timeout=0.25)
                return True
            except queue.Full:
                pass
        return False

    def reader():
        try:
            # Blender's console includes per-sample progress; avoid retaining
            # the entire log and bound arbitrary long non-protocol lines.
            for data in iter(lambda: out.readline(1 << 20), b""):
                if not deliver(data):
                    break
        finally:
            deliver(None)

    worker = threading.Thread(
        target=reader, name="renderrescue-blender-log", daemon=True
    )
    worker.start()
    tail = deque(maxlen=8)
    error = None
    t0 = time.monotonic()
    try:
        while True:
            if cancel and cancel.is_set():
                raise RecoveryError(
                    "Stop requested. Published frames retained, pending files are unverified."
                )
            if timeout is not None and time.monotonic() - t0 > timeout:
                raise RecoveryError("Blender exceeded the configured timeout.")
            try:
                raw = events.get(timeout=0.25)
            except queue.Empty:
                continue
            if raw is None:
                break
            line = raw.decode("utf-8", errors="replace").strip()
            if line.startswith(prefix):
                data = json.loads(line[len(prefix) :])
                if data.get("kind") == "error":
                    error = data.get("message") or "Blender bridge failed"
                else:
                    on_event(data)
            elif line:
                tail.append(line[-600:])
        remain = (
            None if timeout is None else max(0.05, timeout - (time.monotonic() - t0))
        )
        try:
            rc = proc.wait(timeout=remain)
        except subprocess.TimeoutExpired as exc:
            raise RecoveryError("Blender did not exit before the timeout.") from exc
        if rc or error:
            raise RecoveryError(error or f"Blender exited {rc}: " + " | ".join(tail))
    finally:
        stop.set()
        _stop_child(proc)
        worker.join(timeout=2)
        out.close()


def inspect_project(
    blend, *, blender="blender", scene=None, timeout=90, probe_device=None
) -> dict:
    """Inspect a saved project using Blender's own file reader, without rendering.

    Metadata keys include scene/scenes, frame_start/end/step, width/height,
    file_format/extension, fps, filepath/resolved_filepath, engine, supported and
    limitations. 'supported' describes bridge features, not asset provenance,
    resource availability, device compatibility, or whether a simulation is baked.
    """
    project = _project_path(blend)
    exe = _tool(blender)
    metadata = {}

    def receive(event):
        if event["kind"] == "meta":
            metadata.update(event["data"])

    with tempfile.TemporaryDirectory(prefix="renderrescue-inspect-") as d:
        _invoke(
            exe,
            Path(d) / "request.json",
            {
                "operation": "inspect",
                "probe_device": probe_device,
                "blend": str(project),
                "scene": scene,
            },
            receive,
            timeout,
        )
    if not metadata:
        raise RecoveryError("Blender returned no project metadata.")
    return metadata


def _publish_without_replacing(src, dest):
    """Publish only to an absent name on the same filesystem, or fail closed."""
    try:
        os.link(src, dest)
    except FileExistsError:
        return False
    except OSError as exc:
        # Win32 rename fails if dest exists, including on filesystems without
        # hard links. POSIX rename would overwrite, so never use it here.
        if os.name != "nt":
            if exc.errno in (
                errno.ENOTSUP,
                errno.EOPNOTSUPP,
                errno.EPERM,
                errno.EXDEV,
                errno.ENOSYS,
            ):
                raise RecoveryError(
                    "This volume does not support safe no-overwrite publication. The validated staged file has been kept."
                ) from exc
            raise
        try:
            os.rename(src, dest)
        except FileExistsError:
            return False
        return True
    else:
        src.unlink()
        return True


def _manifest(job, report, stage):
    # Atomic replacement is only within our newly created private job.
    path = job / "result.json"
    scratch = job / "result.tmp"
    scratch.write_text(
        json.dumps({"stage": stage, **report}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(scratch, path)


def recover_frames(
    blend,
    directory,
    pattern: str,
    frames: Iterable[int],
    *,
    blender="blender",
    scene=None,
    device="PROJECT",
    on_progress: Callable[[str], None] | None = None,
    timeout: float | None = None,
    settle_seconds: float = 3.0,
    min_free_bytes: int = 0,
    cancel=None,
    on_metrics=None,
) -> dict:
    """Selectively recover a *stopped*, trusted project without overwriting images.

    Only missing or demonstrably corrupt frame files from the explicit selection
    are eligible. Valid, changing, uncertain, and dimension-mismatched files
    are skipped. Recovery does not replace a corrupt original: find its verified
    replacement in result['alternates']. Use source/scene/camera/settings of
    the interrupted render; dimensions alone cannot establish project identity.

    A canceled run retains already published frames and a stage/result manifest.
    If this process is forcibly killed, any 'pending' contents should be treated
    as unverified. 'timeout' covers the bridge process and its per-frame checks
    after the project's initial inspection and target scan.

    'min_free_bytes' (zero disables the guard) checks the output filesystem
    before starting and again inside Blender before each frame. It cannot
    guarantee sufficient space for an individual frame, temporary/cache files,
    or other processes' writes. 'free_bytes' is the last measured free space.
    """
    _timeout(timeout)
    if not math.isfinite(settle_seconds) or settle_seconds < 0:
        raise RecoveryError("settle_seconds must be finite and nonnegative")
    if type(min_free_bytes) is not int or min_free_bytes < 0:
        raise RecoveryError(
            "min_free_bytes must be a nonnegative integer (0 disables the reserve)"
        )
    device = str(device).upper()
    if device not in _DEVICES:
        raise RecoveryError("device must be PROJECT, CPU, CUDA or OPTIX")
    project = _project_path(blend)
    snapshot = _file_snapshot(project)
    exe = _tool(blender)
    root = Path(directory).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise RecoveryError("Output root must be an existing directory.")
    # Reject traversal/drive separators independently of platform and core.
    if (
        not isinstance(pattern, str)
        or not pattern
        or Path(pattern).name != pattern
        or any(ch in pattern for ch in "/\\:")
        or any(ord(ch) < 32 for ch in pattern)
    ):
        raise RecoveryError(
            "A filename pattern with one # group (not a path) is required."
        )
    frame_name(pattern, 1)
    numbers = set()
    for n in frames:
        if type(n) is not int:
            raise RecoveryError("Each target frame must be an integer.")
        numbers.add(n)
        if len(numbers) > _MAX_FRAMES:
            raise RecoveryError("Too many target frames.")
    notify = on_progress or (lambda _s: None)
    notify("Inspecting the saved Blender project")
    meta = inspect_project(project, blender=exe, scene=scene)
    if not meta["supported"]:
        raise RecoveryError(" ".join(meta["limitations"]))
    if Path(pattern).suffix.lower() not in _FORMATS.get(meta["file_format"], set()):
        raise RecoveryError(
            f"Pattern suffix must match the project's {meta['file_format']} output."
        )
    start, end, step = meta["frame_start"], meta["frame_end"], meta["frame_step"]
    if any(n < start or n > end or (n - start) % step for n in numbers):
        raise RecoveryError(
            f"Selected frames must be within {start}..{end}, step {step}."
        )
    size = (meta["width"], meta["height"])
    report = {
        "installed": [],
        "preserved": [],
        "alternates": {},
        "skipped": {},
        "job_dir": None,
        "min_free_bytes": min_free_bytes,
        "free_bytes": None,
    }
    tasks = []
    for n in sorted(numbers):
        name = frame_name(pattern, n)
        dest = root / name
        if dest.is_symlink():
            report["skipped"][n] = "symlink, never followed or modified"
            continue
        state = inspect_frame(dest, settle_seconds=settle_seconds, expected_size=size)
        if state["status"] in {"missing", "corrupt"}:
            tasks.append([n, name])
        elif state["status"] == "valid":
            report["preserved"].append(n)
        else:
            report["skipped"][n] = state["status"] + ": " + str(state.get("reason", ""))
    report["free_bytes"] = _free_bytes(root)
    if not tasks:
        notify("No eligible missing or corrupt frames")
        return report
    if _file_snapshot(project) != snapshot:
        raise RecoveryError("Project changed during preflight; scan again.")
    _reserve_check(report["free_bytes"], min_free_bytes)
    if min_free_bytes:
        notify(
            f"Disk: {report['free_bytes']:,} bytes free; {min_free_bytes:,} bytes reserved"
        )
    job = Path(tempfile.mkdtemp(prefix="renderrescue-job-", dir=root))
    report["job_dir"] = str(job)
    pending = job / "pending"
    pending.mkdir()
    alt = job / "alternates"
    alt.mkdir()
    timings = deque(maxlen=9)
    lookup = dict(tasks)
    resolved = set()

    def receive(event):
        kind = event["kind"]
        if kind == "space":
            report["free_bytes"] = event["free_bytes"]
            if min_free_bytes:
                notify(
                    f"Disk before frame {event['frame']}: {report['free_bytes']} bytes free; "
                    f"{min_free_bytes:,} bytes reserved"
                )
        if kind == "device":
            report["device_selection"] = event["selection"]
            notify("Device: " + event["selection"])
        if kind == "start":
            notify("Rendering frame " + str(event["frame"]))
        if kind != "ready":
            return
        n = event["frame"]
        if n not in lookup or n in resolved:
            raise RecoveryError("Blender returned an unplanned frame.")
        if _file_snapshot(project) != snapshot:
            raise RecoveryError(
                "Project changed during rendering. Staged frame held for review."
            )
        candidate = pending / lookup[n]
        dest = root / lookup[n]
        test = inspect_frame(candidate, settle_seconds=0, expected_size=size)
        if test["status"] != "valid":
            raise RecoveryError(
                f"Frame {n} failed post-render validation: {test['status']} {test.get('reason', '')}."
            )
        if _publish_without_replacing(candidate, dest):
            report["installed"].append(n)
            outcome = "Installed"
        else:
            # Do not write, move, or delete the original even if it is corrupt.
            # Keep our own repair as an alternate, also in a private directory.
            backup = alt / lookup[n]
            if not _publish_without_replacing(candidate, backup):
                raise RecoveryError(
                    "Alternate name already exists. Staged file retained."
                )
            report["alternates"][n] = str(backup)
            outcome = "Saved alternate for existing original"
        resolved.add(n)
        if "seconds" in event:
            timings.append(event["seconds"])
            median = statistics.median(timings)
            report["timing"] = dict(
                seconds_per_frame=median,
                samples=len(timings),
                remaining_seconds=median * (len(tasks) - len(resolved)),
            )
            if on_metrics:
                on_metrics(report["timing"])
        # Bound checkpoint rewrite costs on long sequences. A rescan is
        # authoritative after a hard kill, regardless of manifest freshness.
        if len(resolved) <= 10 or len(resolved) % 100 == 0:
            _manifest(job, report, "running")
        notify(f"{outcome}: frame {n}")

    try:
        _manifest(job, report, "running")
        _invoke(
            exe,
            job / "request.json",
            {
                "operation": "recover",
                "scene": meta["scene"],
                "blend": str(project),
                "device": device,
                "meta": meta,
                "tasks": tasks,
                "min_free_bytes": min_free_bytes,
            },
            receive,
            timeout,
            cancel,
        )
        if len(resolved) != len(tasks):
            raise RecoveryError(
                "Blender ended before every requested frame was validated."
            )
        report["free_bytes"] = _free_bytes(root)
        _manifest(job, report, "complete")
    except BaseException as exc:
        # KeyboardInterrupt is not converted to success; the manifest shows
        # already committed frames and pending files are explicitly unverified.
        try:
            report["error"] = str(exc)
            _manifest(
                job,
                report,
                "interrupted"
                if isinstance(exc, KeyboardInterrupt) or (cancel and cancel.is_set())
                else "failed",
            )
        except OSError:
            pass
        if isinstance(exc, (RecoveryError, OSError)):
            raise RecoveryError(f"{exc} Job retained at {job}") from exc
        raise
    return report
