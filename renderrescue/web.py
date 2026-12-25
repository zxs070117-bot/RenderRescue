"""RenderRescue's loopback-only, offline browser interface (stdlib HTTP server)."""

from __future__ import annotations

import argparse
import base64
import contextlib
import hmac
import io
import json
import math
import os
from pathlib import Path
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


ASSETS = Path(__file__).with_name("static")
MAX_UI_FRAMES = 50_000


def _text(data, key, *, optional=False):
    s = data.get(key, "")
    if (
        not isinstance(s, str)
        or "\0" in s
        or len(s) > 4096
        or (not optional and not s.strip())
    ):
        raise ValueError(f"Invalid or empty {key}.")
    return s.strip()


def _project_inputs(d):
    project = Path(_text(d, "project")).expanduser()
    if (
        not project.is_absolute()
        or not project.is_file()
        or project.suffix.lower() != ".blend"
    ):
        raise ValueError("Select an existing .blend project on this computer.")
    scene = _text(d, "scene", optional=True) or None
    custom = _text(d, "blender", optional=True)
    if custom:
        b = Path(custom).expanduser()
        if (
            not b.is_absolute()
            or not b.is_file()
            or b.name.lower() not in ("blender", "blender.exe")
        ):
            raise ValueError(
                "Use an absolute path to your installed Blender executable."
            )
        exe = str(b.resolve())
    else:
        from .recovery import _tool, RecoveryError

        try:
            exe = _tool("blender")
        except RecoveryError as exc:
            raise ValueError(
                "Blender was not found. Enter its absolute executable path in the recovery tab."
            ) from exc
    return project, scene, exe


def _num(value, title, minimum, maximum, integral=False):
    if isinstance(value, bool):
        raise ValueError(f"Invalid {title}.")
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid {title}.") from None
    if (
        not math.isfinite(n)
        or n < minimum
        or n > maximum
        or (integral and not n.is_integer())
    ):
        raise ValueError(f"{title} must be between {minimum} and {maximum}.")
    return int(n) if integral else n


def _params(d):
    start = _num(d.get("start"), "start", -10_000_000, 10_000_000, True)
    end = _num(d.get("end"), "end", start, 10_000_000, True)
    if end - start + 1 > MAX_UI_FRAMES:
        raise ValueError("The dashboard accepts up to 50,000 frames per scan.")
    folder = Path(_text(d, "folder")).expanduser()
    if not folder.is_absolute():
        raise ValueError("Use an absolute folder path.")
    if not folder.is_dir():
        raise ValueError("Frame folder does not exist.")
    size = None
    if d.get("width") not in ("", None) or d.get("height") not in ("", None):
        size = (
            _num(d.get("width"), "width", 1, 100000, True),
            _num(d.get("height"), "height", 1, 100000, True),
        )
    speed = d.get("seconds_per_frame")
    return {
        "folder": str(folder.resolve()),
        "pattern": _text(d, "pattern"),
        "start": start,
        "end": end,
        "expected_size": size,
        "settle_seconds": _num(d.get("settle_seconds", 3), "settle seconds", 0, 86400),
        "seconds_per_frame": None
        if speed in ("", None)
        else _num(speed, "seconds/frame", 0.000001, 604800),
    }


def _quote(argv):
    # Display text only. Never executed by this web server.
    if os.name == "nt":
        return " ".join("'" + str(a).replace("'", "''") + "'" for a in argv)
    return shlex.join(list(map(str, argv)))


def _cmd(argv):
    return ("& " if os.name == "nt" else "") + _quote(
        [sys.executable, "-m", "renderrescue", *argv]
    )


def _thumbnail(path):
    from PIL import Image, ImageOps

    with Image.open(path) as orig:
        if orig.width * orig.height > 70_000_000:
            raise ValueError("Frame too large for dashboard thumbnail.")
        orig.thumbnail((900, 400))
        im = ImageOps.exif_transpose(orig).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=86, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(
            "ascii"
        )


def _demo(folder):
    """A small procedural image sequence, not snapshots of a finished render."""
    from PIL import Image, ImageDraw

    # Layers of sediment and a tiny sun; generated offline, without third-party art.
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(1, 73):
        if n in (19, 20, 44, 57, 58, 59):
            continue
        p = folder / f"mesa_{n:04}.png"
        if n in (38, 63):
            p.write_bytes(b"interrupted PNG")
            continue
        w, h = 448, 210
        im = Image.new("RGB", (w, h))
        g = ImageDraw.Draw(im)
        for y in range(h):
            t = y / (h - 1)
            g.line(
                (0, y, w, y),
                fill=(int(28 + 136 * t), int(37 + 59 * t), int(53 + 12 * t)),
            )
        u = n / 72
        cx = int(w * (0.64 + 0.06 * u))
        cy = int(h * 0.28)
        g.ellipse((cx - 13, cy - 13, cx + 13, cy + 13), fill=(250, 211, 137))
        for k, (level, color) in enumerate(
            (
                (0.61, (139, 109, 106)),
                (0.66, (109, 82, 83)),
                (0.72, (80, 63, 71)),
                (0.82, (54, 52, 60)),
                (0.94, (32, 40, 46)),
            )
        ):
            pts = []
            for x in range(-2, w + 3, 2):
                xx = x / w + u * 0.034 * (k + 1)
                wave = (
                    math.sin(xx * (11 + k * 4) + k * 2.7) * 0.067
                    + math.sin(xx * (25 + k * 3) + k * 0.8) * 0.033
                    + math.sin(xx * 87 + k) * 0.009
                )
                mesa = math.tanh(8 * math.sin(xx * (8 + k) + k * 1.7)) * 0.028
                pts.append((x, int(h * (level + wave + mesa))))
            g.polygon(pts + [(w, h), (0, h)], fill=color)
        im.save(p, compress_level=4)
    return {
        "folder": str(folder),
        "pattern": "mesa_####.png",
        "start": 1,
        "end": 72,
        "width": 448,
        "height": 210,
        "settle_seconds": 0,
        "seconds_per_frame": 12,
    }


class State:
    def __init__(self):
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.report = self.params = self.report_id = None
        self._tmp = None
        self.plan = None
        self.job = None
        self.job_lock = threading.Lock()
        self.stop = threading.Event()
        self.worker = None
        self.cache = {}

    def close(self):
        self.stop.set()
        if self.worker and self.worker.is_alive():
            # Never remove temporary sources under a live renderer.
            self.worker.join()
        if self._tmp:
            self._tmp.cleanup()

    def _scan(self, params, watch=False):
        from . import core

        if not watch:
            self.cache.clear()
        report = core.scan(**params, watch_cache=self.cache)
        self.plan = None
        self.params = params
        self.report = report
        self.report_id = secrets.token_urlsafe(16)
        return {
            "has_receipt": (Path(report["folder"]) / "verified.json").is_file(),
            "report": report,
            "report_id": self.report_id,
            "controls": {
                **params,
                "width": params["expected_size"][0] if params["expected_size"] else "",
                "height": params["expected_size"][1] if params["expected_size"] else "",
            },
        }

    def _job_update(self, **values):
        with self.job_lock:
            self.job.update(values)

    def _job_info(self):
        with self.job_lock:
            return dict(self.job) if self.job else None

    def _prepare_render(self, project, params, scene, device, exe, reserve_mib):
        from .recovery import inspect_project
        from . import core

        before = project.stat()
        meta = inspect_project(project, blender=exe, scene=scene, probe_device=device)
        if not meta["supported"]:
            raise ValueError("Unsupported project: " + "; ".join(meta["limitations"]))
        fmt = {
            "PNG": (".png",),
            "JPEG": (".jpg", ".jpeg"),
            "TIFF": (".tif", ".tiff"),
            "OPEN_EXR": (".exr",),
        }
        if Path(params["pattern"]).suffix.lower() not in fmt.get(
            meta["file_format"], ()
        ):
            raise ValueError(
                "Filename extension does not match project output format "
                + meta["file_format"]
            )
        if device != "PROJECT" and meta["engine"] != "CYCLES":
            raise ValueError("Device overrides are only supported for Cycles.")
        dims = (meta["width"], meta["height"])
        if params["expected_size"] and params["expected_size"] != dims:
            raise ValueError(
                f"Your expected resolution disagrees with this scene ({dims[0]} × {dims[1]})."
            )
        if params["start"] < meta["frame_start"] or params["end"] > meta["frame_end"]:
            raise ValueError(
                f"Selected range is outside scene range {meta['frame_start']}–{meta['frame_end']}."
            )
        audit = core.scan(**{**params, "expected_size": dims})

        def wanted(n):
            return (n - meta["frame_start"]) % meta["frame_step"] == 0

        targets = [n for n in audit["repair_frames"] if wanted(n)]
        held = [
            f["number"]
            for f in audit["frames"]
            if wanted(f["number"])
            and f["status"] not in ("valid", "missing", "corrupt")
        ]
        free = shutil.disk_usage(params["folder"]).free
        reserve = reserve_mib * 1024 * 1024
        if targets and free < reserve:
            raise ValueError(
                f"Available space ({free // (1024**2)} MiB) is below the selected reserve ({reserve_mib} MiB)."
            )
        after = project.stat()
        signature = lambda v: (v.st_dev, v.st_ino, v.st_size, v.st_mtime_ns)
        if signature(before) != signature(after):
            raise ValueError("Project changed during planning; retry.")
        return dict(
            kind="recover",
            nonce=secrets.token_urlsafe(24),
            project=str(project),
            exe=exe,
            scene=meta["scene"],
            device=device,
            params=dict(params),
            targets=targets,
            estimated=(audit["estimates"]["bytes_per_frame"] or 0) * len(targets),
            snapshot=signature(after),
            held=held,
            meta=meta,
            reserve=reserve,
            free=free,
        )

    def _start_job(self, plan):
        from . import core
        from .recovery import recover_frames

        if self._job_info() and self._job_info()["state"] == "running":
            raise ValueError("A job is already running.")
        job_id = secrets.token_urlsafe(24)
        self.stop.clear()
        self.job = dict(
            job_id=job_id,
            kind=plan["kind"],
            state="running",
            total=len(plan["targets"]),
            done=0,
            message="Starting local job…",
            outcome=None,
        )

        def check_stop():
            if self.stop.is_set():
                raise ValueError("Stopped at a safe progress checkpoint.")

        def do_work():
            p = plan["params"]
            kind = plan["kind"]
            done = 0
            try:
                if kind == "recover":
                    z = Path(plan["project"]).stat()
                    if (z.st_dev, z.st_ino, z.st_size, z.st_mtime_ns) != plan[
                        "snapshot"
                    ]:
                        raise ValueError(
                            "Project changed since preflight. Inspect it again."
                        )

                    def progress(msg):
                        nonlocal done
                        if msg.startswith("Installed: frame ") or msg.startswith(
                            "Saved alternate for existing original: frame "
                        ):
                            done += 1
                        self._job_update(message=msg[:400], done=done)
                        check_stop()

                    check_stop()
                    out = recover_frames(
                        plan["project"],
                        p["folder"],
                        p["pattern"],
                        plan["targets"],
                        blender=plan["exe"],
                        scene=plan["scene"],
                        device=plan["device"],
                        settle_seconds=p["settle_seconds"],
                        on_progress=progress,
                        min_free_bytes=plan["reserve"],
                        cancel=self.stop,
                        on_metrics=lambda m: self._job_update(timing=m),
                    )
                elif kind == "transfer":
                    from .transfer import transfer

                    def transfer_progress(index, number):
                        nonlocal done
                        done = index
                        check_stop()
                        self._job_update(done=index, message=f"Copying frame {number}")

                    check_stop()
                    out = transfer(plan["transfer"], transfer_progress)
                elif kind == "assemble":
                    from .sequence import assemble

                    def copied(index, number):
                        nonlocal done
                        done = index
                        check_stop()
                        self._job_update(done=index, message=f"Copying frame {number}")

                    out = assemble(plan["assembly"], copied, plan["reserve"])
                else:
                    # Apply exactly the reviewed frame numbers. Revalidate each source
                    # and destination before copying; never expand the approved scope.
                    out = {
                        k: [] for k in ("copied", "identical", "conflicts", "skipped")
                    }
                    for n in plan["targets"]:
                        check_stop()
                        self._job_update(message="Verifying frame " + str(n), done=done)
                        donor = Path(plan["source"]) / core.frame_name(p["pattern"], n)
                        try:
                            if core._snap(donor.lstat()) != plan["donor_snapshots"][n]:
                                raise ValueError(
                                    f"Donor frame {n} changed since approval. Review again."
                                )
                        except OSError as exc:
                            raise ValueError(
                                f"Donor frame {n} unavailable. Review again."
                            ) from exc
                        one = core.merge(
                            plan["source"],
                            p["folder"],
                            p["pattern"],
                            n,
                            n,
                            settle_seconds=p["settle_seconds"],
                            expected_size=plan["dimensions"],
                            apply=True,
                            approved=plan["donor_snapshots"],
                        )
                        if one["copy_errors"] or one["skipped"]:
                            raise ValueError(
                                f"Merge stopped at frame {n}: "
                                + one["details"][0]["reason"]
                            )
                        for k in out:
                            out[k].extend(one.get(k, []))
                        done += 1
                self._job_update(
                    state="complete",
                    message="Job finished. Scan again for the latest frame map.",
                    done=len(plan["targets"]),
                    outcome=out,
                )
            except Exception as exc:
                self._job_update(
                    state="stopped" if self.stop.is_set() else "failed",
                    message=str(exc)[:1800],
                    done=done,
                )

        self.worker = threading.Thread(
            target=do_work, name="renderrescue-local-job", daemon=False
        )
        self.worker.start()
        return {"job_id": job_id, "total": len(plan["targets"])}

    def action(self, name, d):
        if name in ("status", "stop"):
            info = self._job_info()
            if not info or d.get("job_id") != info["job_id"]:
                raise ValueError("Unknown job.")
            if name == "stop" and info["state"] == "running":
                self.stop.set()
            return info
        if self._job_info() and self._job_info()["state"] == "running":
            raise ValueError(
                "Finish or stop the active job before changing the sequence."
            )
        if name == "apply":
            if (
                not self.plan
                or not isinstance(d.get("nonce"), str)
                or not hmac.compare_digest(self.plan["nonce"], d["nonce"])
                or d.get("id") != self.report_id
                or d.get("confirmed") is not True
            ):
                raise ValueError("A current, explicitly confirmed plan is required.")
            plan = self.plan
            self.plan = None
            if (
                plan["kind"] == "recover"
                and self._tmp
                and Path(self._tmp.name).resolve()
                in Path(plan["params"]["folder"]).parents
            ):
                raise ValueError(
                    "Temporary demo folder. Select a real sequence. 示例目录关闭后会清理，请选择真实工程目录。"
                )
            if not plan["targets"]:
                raise ValueError("Nothing eligible to apply.")
            job = self._start_job(plan)
            self.report_id = None
            return job
        if name == "choose":
            if d.get("kind") not in {"folder", "blend", "output"}:
                raise ValueError("Invalid picker.")
            if os.name == "nt":
                from .picker import windows_picker

                return {"path": windows_picker(d["kind"])}
            # Independent native dialog; always use a fixed, known stdlib program.
            # Picker is optional; headless users can paste any absolute local path.
            script = """import sys, tkinter as tk
from tkinter import filedialog as f
r=tk.Tk(); r.withdraw(); r.attributes('-topmost',True)
kind=sys.argv[1]
try:
 p=f.askdirectory(parent=r) if kind=='folder' else (f.askopenfilename(parent=r,filetypes=[('Blender','*.blend')]) if kind=='blend' else f.asksaveasfilename(parent=r,defaultextension='.mp4',filetypes=[('MP4','*.mp4')],confirmoverwrite=True))
 print(p, end='')
finally: r.destroy()
"""
            proc = subprocess.run(
                [sys.executable, "-I", "-X", "utf8", "-c", script, d["kind"]],
                capture_output=True,
                timeout=180,
                check=False,
            )
            if proc.returncode:
                raise ValueError(
                    "Native file picker unavailable; paste the absolute path into the field."
                )
            return {"path": proc.stdout.decode("utf-8").strip()}
        if name == "demo":
            if not self._tmp:
                self._tmp = tempfile.TemporaryDirectory(prefix="renderrescue-demo-")
            directory = Path(self._tmp.name) / "Mesa"
            data = (
                _demo(directory)
                if not directory.exists()
                else dict(
                    folder=str(directory),
                    pattern="mesa_####.png",
                    start=1,
                    end=72,
                    width=448,
                    height=210,
                    settle_seconds=0,
                    seconds_per_frame=12,
                )
            )
            return self._scan(_params(data))
        if name == "settings":
            from .recovery import inspect_project

            project, scene, exe = _project_inputs(d)
            meta = inspect_project(project, blender=exe, scene=scene)
            return {
                k: meta[k]
                for k in (
                    "scene",
                    "frame_start",
                    "frame_end",
                    "frame_step",
                    "width",
                    "height",
                    "fps",
                    "file_format",
                    "supported",
                    "limitations",
                )
            }
        if name == "doctor":
            from .diagnostics import doctor

            return doctor()
        if name == "detect":
            from .sequence import discover

            folder = Path(_text(d, "folder")).expanduser()
            if not folder.is_absolute():
                raise ValueError("Use an absolute folder path.")
            return {"groups": discover(folder)}
        if name == "scan":
            return self._scan(_params(d), watch=d.get("watch") is True)
        if (
            not self.report
            or not self.report_id
            or not isinstance(d.get("id"), str)
            or not hmac.compare_digest(d["id"], self.report_id)
        ):
            raise ValueError("Scan again: the report is stale or missing.")
        r = self.report
        p = self.params
        if name == "report":
            from .portable import render

            return {
                "html": render(
                    r,
                    thumbnails=d.get("thumbnails") is True,
                    language=d.get("lang", "en"),
                )
            }
        if name == "verify":
            from .sequence import verify_receipt

            return verify_receipt(p["folder"])
        if name == "transfer":
            from .transfer import plan_transfer
            from .core import scan

            self.plan = None
            target = Path(_text(d, "target")).expanduser()
            if not target.is_absolute():
                raise ValueError("Select an absolute target folder.")
            if self._tmp and Path(self._tmp.name).resolve() in (
                target.resolve(),
                *target.resolve().parents,
            ):
                raise ValueError("Select a permanent destination.")
            reserve = (
                _num(d.get("reserve_mib", 512), "reserve", 0, 10485760, True) * 1024**2
            )
            move = plan_transfer(scan(**p), target, reserve)
            summary = move["summary"]
            self.plan = dict(
                kind="transfer",
                nonce=secrets.token_urlsafe(24),
                params=dict(p),
                transfer=move,
                targets=summary["copy"],
            )
            return dict(nonce=self.plan["nonce"], **summary)
        if name == "assemble":
            from .sequence import plan_assembly
            from .core import scan

            self.plan = None
            alternate = Path(_text(d, "alternate")).expanduser()
            parent = Path(_text(d, "parent")).expanduser()
            if not alternate.is_absolute() or not parent.is_absolute():
                raise ValueError("Choose absolute folder paths.")
            if self._tmp and Path(self._tmp.name).resolve() in (
                parent.resolve(),
                *parent.resolve().parents,
            ):
                raise ValueError(
                    "Choose a permanent destination outside the disposable sample."
                )
            assembly = plan_assembly(scan(**p), alternate, parent)
            reserve = (
                _num(d.get("reserve_mib", 512), "reserve", 0, 10485760, True) * 1024**2
            )
            if assembly["total_bytes"] + reserve > assembly["free_bytes"]:
                raise ValueError("Insufficient free space for copies and reserve.")
            self.plan = dict(
                kind="assemble",
                nonce=secrets.token_urlsafe(24),
                targets=[x[0] for x in assembly["entries"]],
                params=dict(p),
                assembly=assembly,
                reserve=reserve,
            )
            return dict(
                nonce=self.plan["nonce"],
                count=len(self.plan["targets"]),
                alternate_frames=assembly["alternate_frames"],
                total_bytes=assembly["total_bytes"],
            )
        if name == "thumbnail":
            num = _num(d.get("number"), "frame", p["start"], p["end"], True)
            frame = r["frames"][num - p["start"]]
            if frame is None or frame["status"] != "valid":
                raise ValueError("No verified frame available.")
            src = Path(p["folder"]) / frame["name"]
            if src.is_symlink() or not src.is_file():
                raise ValueError("Frame changed; scan again.")
            st = src.stat()
            if st.st_mtime_ns != frame["mtime_ns"] or st.st_size != frame["bytes"]:
                raise ValueError("Frame changed; scan again.")
            return {"image": _thumbnail(src)}
        if name == "preview":
            from . import core

            if r.get("cached_frames"):
                r = core.scan(**p)
            out = Path(_text(d, "output")).expanduser()
            if self._tmp and Path(self._tmp.name).resolve() in out.resolve().parents:
                raise ValueError(
                    "Save outside the disposable sample folder. 请保存到示例临时目录之外。"
                )
            if not out.is_absolute() or out.suffix.lower() != ".mp4":
                raise ValueError("Use an absolute new .mp4 path.")
            fps = _num(d.get("fps", 24), "FPS", 0.01, 240)
            return core.preview(
                r,
                str(out),
                fps=fps,
                skip_gaps=d.get("skip_gaps") is True,
                hold_gaps=d.get("hold_gaps") is True,
            )
        flags = ["--pattern", p["pattern"], "--start", p["start"], "--end", p["end"]]
        if name == "merge":
            self.plan = None
            from . import core

            src = Path(_text(d, "source")).expanduser()
            if (
                not src.is_absolute()
                or not src.is_dir()
                or src.resolve() == Path(p["folder"]).resolve()
            ):
                raise ValueError("Select a different existing source folder.")
            result = core.merge(
                str(src),
                p["folder"],
                p["pattern"],
                p["start"],
                p["end"],
                settle_seconds=p["settle_seconds"],
                expected_size=p["expected_size"],
                apply=False,
                capture=True,
            )
            argv = [
                "merge",
                str(src),
                p["folder"],
                *flags,
                "--settle",
                p["settle_seconds"],
            ]
            if p["expected_size"]:
                argv += ["--size", f"{p['expected_size'][0]}x{p['expected_size'][1]}"]
            self.plan = dict(
                kind="merge",
                nonce=secrets.token_urlsafe(24),
                source=str(src.resolve()),
                params=dict(p),
                donor_snapshots=result.pop("donor_snapshots"),
                targets=result["would_copy"],
                dimensions=p["expected_size"]
                or ((r["width"], r["height"]) if r["width"] and r["height"] else None),
            )
            if not self.plan["dimensions"] and self.plan["targets"]:
                # Pin dimensions from the full donor scan; never derive distinct
                # dimensions per frame during a multi-frame merge.
                audit = core.scan(
                    str(src),
                    p["pattern"],
                    p["start"],
                    p["end"],
                    settle_seconds=p["settle_seconds"],
                )
                if audit["width"] and audit["height"]:
                    self.plan["dimensions"] = (audit["width"], audit["height"])
                else:
                    self.plan = None
                    raise ValueError(
                        "Set an expected resolution and rescan before merging."
                    )
            return {
                "result": result,
                "command": _cmd(argv),
                "nonce": self.plan["nonce"],
            }
        if name == "plan":
            device = d.get("device", "PROJECT")
            if device not in ("PROJECT", "CPU", "CUDA", "OPTIX"):
                raise ValueError("Unknown device.")
            project, scene, exe = _project_inputs(d)
            self.plan = None
            reserve_mib = _num(
                d.get("reserve_mib", 512), "disk reserve MiB", 0, 10_485_760, True
            )
            plan = self._prepare_render(project, p, scene, device, exe, reserve_mib)
            self.plan = plan
            args = [
                "recover",
                str(project),
                p["folder"],
                *flags,
                "--settle",
                p["settle_seconds"],
                "--blender",
                exe,
                "--scene",
                plan["scene"],
                "--device",
                device,
                "--min-free-mib",
                reserve_mib,
            ]
            if p["expected_size"]:
                args += ["--size", f"{p['expected_size'][0]}x{p['expected_size'][1]}"]
            return {
                "command": _cmd(args),
                "shell": "PowerShell" if os.name == "nt" else "Shell",
                "nonce": plan["nonce"],
                "targets": plan["targets"],
                "held": plan["held"],
                "meta": plan["meta"],
                "reserve": plan["reserve"],
                "free": plan["free"],
                "estimated": plan["estimated"],
            }

        raise ValueError("Unknown action.")


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_close(self):
        super().server_close()
        self.state.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "RenderRescue"

    def log_message(self, *args):
        pass

    def _reply(self, code, body, kind):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionError, OSError):
            pass

    def _json(self, status, data):
        self._reply(
            status,
            json.dumps(data, ensure_ascii=False, default=str, allow_nan=False).encode(),
            "application/json; charset=utf-8",
        )

    def _host(self):
        return self.headers.get_all("Host") == [f"127.0.0.1:{self.server.server_port}"]

    def do_GET(self):
        if not self._host():
            return self._json(403, {"error": "Loopback host required."})
        assets = {
            "/": ("index.html", "text/html"),
            "/app.css": ("app.css", "text/css"),
            "/app.js": ("app.js", "text/javascript"),
        }
        if self.path not in assets:
            return self._json(404, {"error": "Not found."})
        path, kind = assets[self.path]
        self._reply(200, (ASSETS / path).read_bytes(), kind + "; charset=utf-8")

    def do_POST(self):
        state = self.server.state
        if (
            not self._host()
            or self.headers.get_all("Origin")
            != [f"http://127.0.0.1:{self.server.server_port}"]
            or not hmac.compare_digest(
                self.headers.get("X-RR-Token", "").encode(), state.token.encode()
            )
        ):
            return self._json(403, {"error": "Unauthorized local session."})
        if not self.path.startswith("/api/") or self.path[5:] not in {
            "choose",
            "demo",
            "doctor",
            "settings",
            "detect",
            "assemble",
            "transfer",
            "verify",
            "report",
            "scan",
            "thumbnail",
            "preview",
            "merge",
            "plan",
            "apply",
            "status",
            "stop",
        }:
            return self._json(404, {"error": "Unknown action."})
        if self.headers.get_content_type() != "application/json":
            return self._json(415, {"error": "JSON required."})
        if (
            self.headers.get("Transfer-Encoding")
            or len(self.headers.get_all("Content-Length", [])) != 1
        ):
            return self._json(400, {"error": "Invalid request size."})
        try:
            n = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            n = -1
        if n < 0 or n > 16384:
            return self._json(413, {"error": "Maximum request size: 16 KiB."})
        try:
            d = json.loads(self.rfile.read(n))
            if not isinstance(d, dict):
                raise ValueError("Expected a JSON object.")
            if not state.lock.acquire(blocking=False):
                return self._json(
                    409,
                    {"error": "Another operation is in progress. Try again shortly."},
                )
            try:
                result = state.action(self.path[5:], d)
            finally:
                state.lock.release()
            self._json(200, result)
        except (
            ValueError,
            OverflowError,
            TypeError,
            RuntimeError,
            OSError,
            ImportError,
            subprocess.SubprocessError,
        ) as e:
            self._json(400, {"error": str(e)[:2000] or type(e).__name__})
        except Exception as e:
            self._json(500, {"error": "Operation failed: " + type(e).__name__})

    def do_OPTIONS(self):
        self._json(403, {"error": "Cross-origin access is not supported."})


def make_server(port=0):
    server = LocalServer(("127.0.0.1", int(port)), Handler)
    server.state = State()
    return server


def serve(port=0, open_browser=True):
    """Start the local dashboard; return after Ctrl+C. No remote bind mode."""
    with make_server(port) as server:
        url = f"http://127.0.0.1:{server.server_port}/#token={server.state.token}"
        print(
            f"RenderRescue - local only. Open this private URL on this computer:\n{url}\nPress Ctrl+C to close.",
            flush=True,
        )
        if open_browser:
            with contextlib.suppress(Exception):
                webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", default=0, type=int)
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args()
    serve(args.port, not args.no_browser)
