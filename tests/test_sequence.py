"""Regression tests for 0.2. Run against fresh disposable directories only."""

import errno
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from renderrescue import core, sequence, recovery
from renderrescue.web import State


class SequenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base / "帧 组"
        self.alt = self.base / "备份"
        self.src.mkdir()
        self.alt.mkdir()
        self.a = self.src / "a01.png"
        self.b = self.src / "a02.png"
        self.c = self.alt / "a02.png"
        Image.new("RGB", (13, 15), "red").save(self.a)
        self.b.touch()
        Image.new("RGB", (13, 15), "blue").save(self.c)
        self.args = dict(
            folder=str(self.src), pattern="a##.png", start=1, end=2, settle_seconds=0
        )

    def plan(self):
        return sequence.plan_assembly(core.scan(**self.args), self.alt, self.base)

    def test_detect_separates_extensions_and_widths(self):
        for name in ("a002.png", "a12.png", "a20.jpg", "readme.txt", "other.png"):
            (self.src / name).touch()
        result = sequence.discover(self.src)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0], dict(pattern="a##.png", count=3, first=1, last=12))

    def test_io_error_is_not_proof_of_corruption(self):
        with patch.object(
            core, "_decode_pillow", side_effect=OSError(errno.EMFILE, "too many files")
        ):
            self.assertEqual(
                core.inspect_frame(self.a, settle_seconds=0)["status"], "unverified"
            )

    def test_placeholder_busy_then_eligible(self):
        self.assertEqual(
            core.inspect_frame(self.b, settle_seconds=999)["status"], "busy"
        )
        self.assertIn(
            "placeholder", core.inspect_frame(self.b, settle_seconds=0)["reason"]
        )

    def test_device_names_rejected(self):
        for pattern in ("CON.####.png", "lpt1.##.exr", "NUL .#.jpg"):
            with self.assertRaises(ValueError):
                core.frame_name(pattern, 2)

    def test_cache_only_reuses_stable_successes(self):
        cache = {}
        for hits in (0, 1):
            self.assertEqual(
                core.scan(**self.args, watch_cache=cache)["cached_frames"], hits
            )
        self.a.write_bytes(b"incomplete")
        self.assertEqual(
            core.scan(**self.args, watch_cache=cache)["counts"]["corrupt"], 2
        )
        self.assertFalse(cache)

    def test_assembly_independent_and_hashed(self):
        shutil.copy(self.c, self.alt / self.a.name)
        result = sequence.assemble(self.plan())
        out = Path(result["folder"])
        receipt = json.loads((out / "verified.json").read_text())
        self.assertEqual(receipt["alternate_frames"], [2])
        for f in (self.a, self.c):
            self.assertEqual(
                receipt["frames"][f.name], hashlib.sha256(f.read_bytes()).hexdigest()
            )
            self.assertFalse((out / f.name).samefile(f))
        self.assertEqual(self.b.read_bytes(), b"")

    def test_assembly_refuses_mismatch(self):
        Image.new("RGB", (12, 15)).save(self.c)
        with self.assertRaisesRegex(ValueError, "frames: 2"):
            self.plan()

    def test_assembly_no_receipt_on_changed_source(self):
        plan = self.plan()
        self.c.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            sequence.assemble(plan)
        self.assertFalse(list(self.base.glob("*/verified.json")))

    def test_assembly_reserve(self):
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            sequence.assemble(self.plan(), reserve=10**20)
        self.assertFalse(list(self.base.glob("RenderRescue-*")))

    def test_web_assembly_nonce_and_stale_scan(self):
        state = State()
        self.addCleanup(state.close)
        report = state.action("scan", self.args)
        data = dict(
            id=report["report_id"],
            alternate=str(self.alt),
            parent=str(self.base),
            reserve_mib=0,
        )
        plan = state.action("assemble", data)
        self.assertEqual(plan["alternate_frames"], [2])
        state.action("scan", self.args)
        with self.assertRaises(ValueError):
            state.action("apply", dict(data, nonce=plan["nonce"], confirmed=True))
        self.assertFalse(list(self.base.glob("RenderRescue-*")))

    def test_disk_full_merge_error_exit(self):
        from renderrescue import cli

        self.b.unlink()
        args = cli.parser().parse_args(
            [
                "merge",
                str(self.alt),
                str(self.src),
                "-p",
                "a##.png",
                "--start",
                "2",
                "--end",
                "2",
                "--apply",
                "--settle",
                "0",
            ]
        )
        with patch.object(
            core.shutil, "copyfileobj", side_effect=OSError(errno.ENOSPC, "full")
        ):
            result, _, code = cli._dispatch(args)
        self.assertEqual(code, 4)
        self.assertIn(2, result["copy_errors"])
        self.assertFalse(self.b.exists())
        self.assertFalse(list(self.src.glob(".rr-stage-*")))

    def test_approved_donor_changed(self):
        self.b.unlink()
        args = (self.alt, self.src, "a##.png", 2, 2)
        plan = core.merge(*args, settle_seconds=0, capture=True)
        Image.new("RGB", (13, 15), "yellow").save(self.c)
        os.utime(self.c, (1000000000, 1000000000))
        with self.assertRaisesRegex(ValueError, "changed"):
            core.merge(
                *args, apply=True, approved=plan["donor_snapshots"], settle_seconds=0
            )
        self.assertFalse(self.b.exists())

    def test_hold_needs_first_frame(self):
        self.a.unlink()
        with (
            patch("shutil.which", return_value="ffmpeg"),
            self.assertRaisesRegex(ValueError, "valid first"),
        ):
            core.preview(core.scan(**self.args), self.base / "a.mp4", hold_gaps=True)

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_hold_actual_pixels_and_duration(self):
        shutil.copy(self.c, self.src / "a04.png")
        report = core.scan(**{**self.args, "end": 5})
        out = self.base / "hold.mp4"
        result = core.preview(report, out, fps=23.976, hold_gaps=True)
        self.assertEqual(result["frames"], [1, 1, 1, 4, 4])
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(out),
                "-vf",
                "scale=1:1",
                "-threads",
                "1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ]
        )
        self.assertEqual(
            [raw[i] > raw[i + 2] for i in range(0, len(raw), 3)],
            [True] * 3 + [False] * 2,
        )


@unittest.skipUnless(
    os.environ.get("RENDERRESCUE_E2E") == "1" and shutil.which("blender"),
    "real Blender opt-in",
)
class CrashTests(unittest.TestCase):
    project = (
        Path(__file__).resolve().parents[1]
        / "examples/demo_project/recovery_demo.blend"
    )

    def test_kill_real_blender_while_rendering_then_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            processes = []
            real = subprocess.Popen

            def launch(*args, **kwargs):
                proc = real(*args, **kwargs)
                processes.append(proc)
                return proc

            def crash(line):
                if line == "Rendering frame 2":
                    self.assertIsNone(processes[-1].poll())
                    processes[-1].kill()

            def restore(**kw):
                return recovery.recover_frames(
                    self.project,
                    folder,
                    "####.png",
                    [1, 2, 3],
                    device="CPU",
                    settle_seconds=0,
                    timeout=120,
                    **kw,
                )

            with (
                patch.object(subprocess, "Popen", launch),
                self.assertRaisesRegex(recovery.RecoveryError, "Blender exited"),
            ):
                restore(on_progress=crash)
            first = folder / "0001.png"
            digest = hashlib.sha256(first.read_bytes()).digest()
            self.assertFalse((folder / "0002.png").exists())
            self.assertEqual(
                json.loads(
                    next(folder.glob("*/result.json")).read_text(encoding="utf8")
                )["stage"],
                "failed",
            )
            result = restore()
            self.assertEqual(result["installed"], [2, 3])
            self.assertEqual(result["preserved"], [1])
            self.assertEqual(result["timing"]["samples"], 2)
            self.assertEqual(digest, hashlib.sha256(first.read_bytes()).digest())

    def test_optix_explicit_probe(self):
        try:
            meta = recovery.inspect_project(self.project, probe_device="OPTIX")
        except recovery.RecoveryError as exc:
            self.assertIn("OPTIX", str(exc).upper())
        else:
            self.assertTrue(meta["device_selection"].startswith("OPTIX:"))
