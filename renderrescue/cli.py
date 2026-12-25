"""Small, deterministic CLI for the RenderRescue engines.

Read-only unless an explicit output file or --apply is supplied. Never run user
input as a shell command. CLI diagnostics go to stderr; JSON only to stdout.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import cast

from . import __version__


def _size(value: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)[xX×](\d+)", value)
    if not match or min(map(int, match.groups())) < 1:
        raise argparse.ArgumentTypeError("expected positive dimensions, e.g. 1920x1080")
    return cast(tuple[int, int], tuple(map(int, match.groups())))


def _number(value: str, *, allow_zero: bool) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a number") from exc
    if not math.isfinite(number) or number < 0 or (number == 0 and not allow_zero):
        raise argparse.ArgumentTypeError(
            "expected a finite "
            + ("non-negative" if allow_zero else "positive")
            + " number"
        )
    return number


def _positive(value: str) -> float:
    return _number(value, allow_zero=False)


def _nonnegative(value: str) -> float:
    return _number(value, allow_zero=True)


def _mib(value: str) -> int:
    try:
        n = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a whole number of MiB") from exc
    if not 0 <= n <= 10_485_760:
        raise argparse.ArgumentTypeError("reserve must be between 0 and 10485760 MiB")
    return n


def _scope(p: argparse.ArgumentParser):
    p.add_argument(
        "-p",
        "--pattern",
        default="####.png",
        metavar="NAME",
        help="one filename with a single # run; default: ####.png",
    )
    p.add_argument(
        "--start",
        type=int,
        required=True,
        metavar="N",
        help="expected first frame, inclusive",
    )
    p.add_argument(
        "--end",
        type=int,
        required=True,
        metavar="N",
        help="expected last frame, inclusive",
    )
    p.add_argument(
        "--size", type=_size, metavar="WxH", help="expected resolution, e.g. 1920x1080"
    )
    p.add_argument(
        "--settle",
        type=_nonnegative,
        default=3.0,
        metavar="SEC",
        help="treat files changed more recently than this as busy (default: 3 s)",
    )


def _mode(p: argparse.ArgumentParser):
    group = p.add_mutually_exclusive_group()
    group.add_argument(
        "--dry-run",
        dest="apply",
        action="store_false",
        help="print the plan only (default)",
    )
    group.add_argument(
        "--apply",
        dest="apply",
        action="store_true",
        help="carry out the plan without overwriting existing frames",
    )
    p.set_defaults(apply=False)


def _project(p: argparse.ArgumentParser):
    p.add_argument(
        "--scene", metavar="NAME", help="scene name; default: saved active scene"
    )
    p.add_argument(
        "--blender",
        default="blender",
        metavar="PATH",
        help="Blender executable (default: blender on PATH)",
    )


def _json_option(p: argparse.ArgumentParser):
    p.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        default=argparse.SUPPRESS,
        help="emit machine-readable JSON rather than terminal text",
    )


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="renderrescue",
        description="Find interrupted frames, rescue only what is needed, and keep your original render safe.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    _json_option(p)
    subs = p.add_subparsers(required=True, dest="command")

    health = subs.add_parser(
        "doctor", help="check tools and optionally probe Cycles on a trusted scene"
    )
    health.add_argument("blend", nargs="?", type=Path)
    _project(health)
    _json_option(health)

    d = subs.add_parser("detect", help="suggest patterns from trailing frame digits")
    d.add_argument("directory", type=Path)
    _json_option(d)

    report = subs.add_parser(
        "report", help="create a private offline HTML snapshot without directory names"
    )
    report.add_argument("directory", type=Path)
    report.add_argument("output", type=Path)
    report.add_argument(
        "--compare", type=Path, help="optional matching second folder for before/after"
    )
    report.add_argument(
        "--thumbnails", action="store_true", help="embed up to 24 images per folder"
    )
    report.add_argument("--lang", choices=("en", "zh"), default="en")
    _scope(report)
    _json_option(report)
    verify = subs.add_parser(
        "verify", help="recheck an assembled folder against verified.json"
    )
    verify.add_argument("directory", type=Path)
    _json_option(verify)
    transfer = subs.add_parser(
        "transfer", help="copy healthy frames to an empty or matching secondary folder"
    )
    transfer.add_argument("directory", type=Path)
    transfer.add_argument("target", type=Path)
    transfer.add_argument("--reserve-mib", type=_mib, default=512)
    _scope(transfer)
    _mode(transfer)
    _json_option(transfer)
    b = subs.add_parser(
        "assemble",
        help="build an independent verified sequence from originals and repairs",
    )
    b.add_argument("directory", type=Path)
    b.add_argument("alternate", type=Path)
    b.add_argument("parent", type=Path)
    b.add_argument("--reserve-mib", type=_mib, default=512)
    _scope(b)
    _mode(b)
    _json_option(b)

    s = subs.add_parser("scan", help="decode and classify an explicit sequence range")
    s.add_argument("directory", type=Path)
    _scope(s)
    s.add_argument(
        "--seconds-per-frame",
        type=_positive,
        metavar="SEC",
        help="use a measured per-frame time for the ETA",
    )
    s.add_argument(
        "--check",
        action="store_true",
        help="exit with 3 if any expected frame is not valid",
    )
    _json_option(s)

    i = subs.add_parser(
        "inspect", help="read the saved scene settings from a trusted .blend"
    )
    i.add_argument("blend", type=Path)
    _project(i)
    i.add_argument(
        "--timeout",
        type=_positive,
        default=90.0,
        metavar="SEC",
        help="project inspection timeout (default: 90 s)",
    )
    _json_option(i)

    r = subs.add_parser("recover", help="plan or perform selective Blender rendering")
    r.add_argument("blend", type=Path)
    r.add_argument("directory", type=Path)
    _scope(r)
    _project(r)
    _mode(r)
    r.add_argument(
        "--device",
        choices=("PROJECT", "CPU", "CUDA", "OPTIX"),
        type=str.upper,
        default="PROJECT",
        help="default: PROJECT (keep saved device settings)",
    )
    r.add_argument(
        "--reserve-mib",
        "--min-free-mib",
        type=_mib,
        default=0,
        metavar="MIB",
        help="stop before starting another render frame if free space is below this reserve; 0 disables (default)",
    )
    r.add_argument(
        "--timeout",
        type=_positive,
        metavar="SEC",
        help="optional recovery timeout; leave unset for long renders",
    )
    _json_option(r)

    v = subs.add_parser(
        "preview", help="encode a silent MP4 of available finished frames"
    )
    v.add_argument("directory", type=Path)
    v.add_argument(
        "output", type=Path, help="new .mp4; existing files are never replaced"
    )
    _scope(v)
    v.add_argument(
        "--fps",
        type=_positive,
        default=24.0,
        metavar="FPS",
        help="output frame rate; match the project (default: 24)",
    )
    modes = v.add_mutually_exclusive_group()
    modes.add_argument(
        "--hold-gaps",
        action="store_true",
        help="repeat the last valid frame to preserve duration",
    )
    modes.add_argument(
        "--skip-gaps",
        action="store_true",
        help="skip non-valid frames and shorten the timeline rather than stopping at the first gap",
    )
    v.add_argument(
        "--ffmpeg",
        default="ffmpeg",
        metavar="PATH",
        help="FFmpeg executable (default: ffmpeg on PATH)",
    )
    _json_option(v)

    m = subs.add_parser("merge", help="copy verified donor frames into empty slots")
    m.add_argument("source", type=Path, help="donor sequence folder")
    m.add_argument("destination", type=Path, help="receiving sequence folder")
    _scope(m)
    _mode(m)
    _json_option(m)

    u = subs.add_parser("gui", help="open the local browser dashboard")
    u.add_argument(
        "--port",
        type=int,
        default=0,
        help="loopback port; default: 0 (choose an open port)",
    )
    u.add_argument(
        "--no-browser",
        action="store_true",
        help="print the local address but do not open a browser",
    )
    return p


def _scan(args, *, expected_size=None):
    from .core import scan

    return scan(
        args.directory,
        args.pattern,
        args.start,
        args.end,
        settle_seconds=args.settle,
        expected_size=expected_size or args.size,
        seconds_per_frame=getattr(args, "seconds_per_frame", None),
    )


def _ranges(values):
    from .core import compact_ranges

    return compact_ranges(values) if values else "-"


def _duration(seconds):
    if seconds is None:
        return "unknown"
    seconds = round(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m" if h else f"{m}m {s}s" if m else f"{s}s"


def _bytes(n):
    if n is None:
        return "unknown"
    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or suffix == "TiB":
            return f"{n:.1f} {suffix}"
        n /= 1024


def _dispatch(a):
    """Return (result, human-readable summaries, exit code)."""
    if hasattr(a, "start") and a.end < a.start:
        raise ValueError("--end must be greater than or equal to --start")
    if a.command == "doctor":
        from .diagnostics import doctor

        info = doctor(a.blend, a.blender, a.scene)
        return info, [f"{k}: {v}" for k, v in info.items()], 0
    if a.command == "detect":
        from .sequence import discover

        groups = discover(a.directory)
        return (
            groups,
            [
                f"{g['pattern']}  {g['count']} files  observed {g['first']}..{g['last']}"
                for g in groups
            ],
            0,
        )
    if a.command == "report":
        from . import portable, core

        report = _scan(a)
        after = None
        if a.compare:
            size = a.size or (
                (report["width"], report["height"]) if report["width"] else None
            )
            after = core.scan(
                a.compare,
                a.pattern,
                a.start,
                a.end,
                settle_seconds=a.settle,
                expected_size=size,
            )
        out = portable.save(
            a.output,
            portable.render(report, after, thumbnails=a.thumbnails, language=a.lang),
        )
        return dict(output=out), ["Offline report: " + out], 0
    if a.command == "verify":
        from .sequence import verify_receipt

        info = verify_receipt(a.directory)
        lines = [f"Verified {info['matched']}/{info['total']} listed files"]
        lines.extend(f"{name}: {reason}" for name, reason in info["problems"].items())
        return info, lines, 3 if info["problems"] else 0
    if a.command == "transfer":
        from .transfer import plan_transfer, transfer

        plan = plan_transfer(_scan(a), a.target, a.reserve_mib * 1024**2)
        r = dict(plan["summary"])
        lines = [
            f"Target: {r['target']}",
            f"Copy: {_ranges(r['copy'])}  Verified in place: {_ranges(r['kept'])}",
            f"Remaining holes: {_ranges(r['holes'])}",
            f"Copy {_bytes(r['copy_bytes'])} + estimated render {_bytes(r['estimated_render_bytes'])}, free {_bytes(r['free_bytes'])}",
        ]
        if r["same_volume"]:
            lines.append("Warning: same volume. This does not free disk space.")
        if (
            r["free_bytes"]
            < r["copy_bytes"] + r["estimated_render_bytes"] + r["reserve"]
        ):
            lines.append("Warning: estimated render may exceed available space.")
        if a.apply:
            r["result"] = transfer(plan)
            lines.append("Copies verified. Scan the destination before recovery.")
        else:
            lines.append("DRY RUN — add --apply after review.")
        return r, lines, 0
    if a.command == "assemble":
        from .sequence import plan_assembly, assemble

        plan = plan_assembly(_scan(a), a.alternate, a.parent)
        info = {k: plan[k] for k in ("alternate_frames", "total_bytes", "free_bytes")}
        lines = [
            f"Alternate frames: {_ranges(plan['alternate_frames'])}",
            f"Copy: {_bytes(plan['total_bytes'])} / free: {_bytes(plan['free_bytes'])}",
        ]
        if a.apply:
            info.update(assemble(plan, reserve=a.reserve_mib * 1024**2))
            lines.append("Verified folder: " + info["folder"])
        else:
            lines.append("DRY RUN — add --apply to create a separate sequence.")
        return info, lines, 0
    if a.command == "scan":
        report = _scan(a)
        counts, est = report["counts"], report["estimates"]
        lines = [
            f"{a.directory}  |  {a.pattern}  |  frames {a.start}..{a.end}",
            "  ".join(f"{key}: {value}" for key, value in counts.items()),
            f"Repair candidates: {_ranges(report['repair_frames'])}",
            f"Remaining disk (estimate): {_bytes(est.get('remaining_bytes'))}; free: {_bytes(est.get('free_bytes'))}",
            f"Remaining render time (estimate): {_duration(est.get('remaining_seconds'))}",
        ]
        for k in ("space_basis", "time_basis"):
            if est.get(k):
                lines.append(f"  {k}: {est[k]}")
        for status in ("busy", "mismatch", "unverified"):
            frames = [f["number"] for f in report["frames"] if f["status"] == status]
            if frames:
                lines.append(f"Inspect manually ({status}): {_ranges(frames)}")
        lines.extend(f"Warning: {w}" for w in report.get("warnings", []))
        code = 3 if a.check and any(v for k, v in counts.items() if k != "valid") else 0
        return report, lines, code
    if a.command == "inspect":
        from .recovery import inspect_project

        r = inspect_project(
            a.blend, blender=a.blender, scene=a.scene, timeout=a.timeout
        )
        keys = (
            "scene",
            "scenes",
            "frame_start",
            "frame_end",
            "frame_step",
            "fps",
            "width",
            "height",
            "file_format",
            "filepath",
            "engine",
            "supported",
            "limitations",
        )
        return r, [f"{key}: {r[key]}" for key in keys if key in r], 0
    if a.command == "preview":
        from .core import preview

        if a.output.suffix.lower() != ".mp4":
            raise ValueError("preview output must be a new .mp4 file")
        r = preview(
            _scan(a),
            a.output,
            fps=a.fps,
            skip_gaps=a.skip_gaps,
            hold_gaps=a.hold_gaps,
            ffmpeg=a.ffmpeg,
        )
        lines = [
            f"Saved: {r['output']}",
            f"{r['count']} frames at {a.fps:g} fps; {r['duration_seconds']:.2f} s",
            f"Source ranges included: {_ranges(r['frames'])}",
        ]
        if r.get("skipped_ranges"):
            lines.append(
                ("Held: " if a.hold_gaps else "Not included: ") + r["skipped_ranges"]
            )
        lines.extend(f"Cleanup warning: {w}" for w in r.get("cleanup_warnings", []))
        return r, lines, 0
    if a.command == "merge":
        from .core import merge

        r = merge(
            a.source,
            a.destination,
            a.pattern,
            a.start,
            a.end,
            settle_seconds=a.settle,
            expected_size=a.size,
            apply=a.apply,
        )
        lines = [
            "MERGE"
            if a.apply
            else "DRY RUN — no frames copied; add --apply to proceed."
        ]
        for key in ("would_copy", "copied", "identical", "conflicts", "skipped"):
            if key in r:
                lines.append(f"{key}: {_ranges(r[key])}")
        lines.extend(f"Cleanup warning: {w}" for w in r.get("cleanup_warnings", []))
        if r.get("copy_errors"):
            for n, reason in r["copy_errors"].items():
                lines.append(f"Copy failed at {n}: {reason}")
            return r, lines, 4
        return r, lines, 0
    if a.command == "recover":
        from .recovery import inspect_project, recover_frames

        p = inspect_project(
            a.blend, blender=a.blender, scene=a.scene, probe_device=a.device
        )
        if p.get("supported") is False:
            raise ValueError(
                "project cannot be recovered: " + str(p.get("limitations", []))
            )
        formats = {
            "PNG": {".png"},
            "JPEG": {".jpg", ".jpeg"},
            "TIFF": {".tif", ".tiff"},
            "OPEN_EXR": {".exr"},
        }
        if Path(a.pattern).suffix.lower() not in formats.get(p["file_format"], set()):
            raise ValueError(
                f"--pattern extension does not match project output format {p['file_format']}"
            )
        if a.device != "PROJECT" and p["engine"] != "CYCLES":
            raise ValueError(
                "--device overrides are only supported for Cycles; use PROJECT for this scene"
            )
        dims = (p["width"], p["height"])
        if a.size and a.size != dims:
            raise ValueError(f"--size disagrees with project ({dims[0]}x{dims[1]})")
        if a.start < p["frame_start"] or a.end > p["frame_end"]:
            raise ValueError(
                f"requested range outside this scene's {p['frame_start']}..{p['frame_end']}; use inspect first"
            )
        # A scene saved with step > 1 does not expect the intervening frames.
        s = _scan(a, expected_size=dims)
        step = p["frame_step"]
        expected = lambda n: (n - p["frame_start"]) % step == 0
        planned = [n for n in s["repair_frames"] if expected(n)]
        blocked = {
            f["number"]: f["status"]
            for f in s["frames"]
            if expected(f["number"])
            and f["status"] not in ("valid", "missing", "corrupt")
        }
        result = {
            "mode": "apply" if a.apply else "dry-run",
            "scene": p["scene"],
            "device": a.device,
            "repair_frames": planned,
            "repair_ranges": _ranges(planned) if planned else "",
            "held": blocked,
            "min_free_bytes": a.reserve_mib * 1024**2,
            "free_bytes": s["estimates"].get("free_bytes"),
        }
        lines = [
            "RECOVERY"
            if a.apply
            else "DRY RUN — no rendering or frame writes; add --apply to proceed.",
            f"Scene: {p['scene']} | {dims[0]}x{dims[1]} | step {step}",
            f"Device: {p.get('device_selection', a.device)}",
            f"Frames for recovery: {_ranges(planned)}",
            f"Free disk: {_bytes(result['free_bytes'])}; reserve: {_bytes(result['min_free_bytes']) if a.reserve_mib else 'disabled'}",
        ]
        if a.reserve_mib and planned:
            lines.append(
                "The reserve is checked before starting and between frames; one large frame may still exhaust disk space."
            )
            if (
                result["free_bytes"] is not None
                and result["free_bytes"] < result["min_free_bytes"]
            ):
                lines.append(
                    "Warning: free space is below the selected reserve. Free up space before applying."
                )
        if blocked:
            lines.append(f"Held for inspection: {_ranges(blocked)} (details in --json)")
        if a.apply and planned:

            def progress(text):
                print(text, file=sys.stderr, flush=True)

            applied = recover_frames(
                a.blend,
                a.directory,
                a.pattern,
                planned,
                blender=a.blender,
                scene=p["scene"],
                device=a.device,
                on_progress=progress,
                timeout=a.timeout,
                settle_seconds=a.settle,
                min_free_bytes=result["min_free_bytes"],
            )
            result["result"] = applied
            for k in ("installed", "preserved", "alternates", "skipped"):
                vals = applied.get(k, [])
                lines.append(f"{k}: {_ranges([int(n) for n in vals])}")
            for n, path in applied.get("alternates", {}).items():
                lines.append(
                    f"  Frame {n}: repaired alternative saved as {path} (original retained)"
                )
            if applied.get("job_dir"):
                lines.append(f"Recovery staging folder: {applied['job_dir']}")
        return result, lines, 0
    raise ValueError(f"unknown command: {a.command}")


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and sys.platform == "win32":
            stream.reconfigure(errors="backslashreplace")
    a = parser().parse_args(argv)
    structured = getattr(a, "json_output", False)
    try:
        if a.command == "gui":
            from .web import serve

            if not 0 <= a.port <= 65535:
                raise ValueError("port must be 0..65535")
            serve(port=a.port, open_browser=not a.no_browser)
            return 0
        result, lines, code = _dispatch(a)
        if structured:
            # ASCII escapes keep JSON pipes portable even on legacy Windows
            # code pages; JSON consumers recover the original Unicode paths.
            print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))
        else:
            print("\n".join(lines))
        return code
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except (
        ValueError,
        OSError,
        RuntimeError,
        ImportError,
        subprocess.SubprocessError,
    ) as exc:
        message = str(exc)
        print(
            json.dumps({"error": message}, ensure_ascii=True)
            if structured
            else f"renderrescue: {message}",
            file=sys.stderr,
        )
        return 1
