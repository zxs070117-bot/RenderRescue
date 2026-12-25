"""Public CLI contract; no account, Blender session or network required."""
import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from renderrescue import cli


def invoke(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main([str(x) for x in args])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class PublicCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.dest = self.base / "render test"
        self.dest.mkdir()
        self.source = self.base / "donor"
        self.source.mkdir()
        self.old = time.time() - 60

    def frame(self, dest, n, size=(20, 12), color=(25, 120, 220)):
        path = dest / f"shot_{n:04d}.png"
        Image.new("RGB", size, color).save(path)
        os.utime(path, (self.old, self.old))
        return path

    @property
    def fixed(self):
        return ["--pattern", "shot_####.png", "--start", 1, "--end", 4, "--size", "20x12"]

    def test_version_and_help_without_gui(self):
        self.assertEqual(invoke("--version")[0], 0)
        code, text, _ = invoke("--help")
        self.assertEqual(code, 0)
        self.assertIn("recover", text)
        self.assertIn("merge", text)

    def test_scan_and_check_exit_codes_and_json_before_subcommand(self):
        self.frame(self.dest, 1)
        code, out, err = invoke("--json", "scan", self.dest, *self.fixed, "--seconds-per-frame", 12, "--check")
        self.assertEqual(code, 3)
        self.assertEqual(err, "")
        report = json.loads(out)
        self.assertEqual(report["counts"]["valid"], 1)
        self.assertEqual(report["repair_frames"], [2, 3, 4])
        self.assertEqual(report["estimates"]["remaining_seconds"], 36)
        for n in [2, 3, 4]:
            self.frame(self.dest, n)
        self.assertEqual(invoke("scan", self.dest, *self.fixed, "--check", "--json")[0], 0)

    def test_pattern_traversal_rejected_as_clean_json_error(self):
        code, out, err = invoke("scan", self.dest, "--pattern", "../####.png", "--start", 1, "--end", 2, "--json")
        self.assertEqual(code, 1)
        self.assertFalse(out)
        self.assertIn("error", json.loads(err))

    def test_invalid_dimensions_range_and_nan(self):
        for extra in (["--size", "0x1"], ["--seconds-per-frame", "NaN"], ["--settle", "-1"]):
            self.assertEqual(invoke("scan", self.dest, *self.fixed, *extra)[0], 2)
        self.assertEqual(invoke("scan", self.dest, "--start", 4, "--end", 1)[0], 1)

    def test_dry_run_and_actual_merge_keeping_conflict(self):
        a = self.frame(self.dest, 1, color=(0, 0, 0))
        before = a.read_bytes()
        self.frame(self.source, 1, color=(255, 255, 255))
        self.frame(self.source, 2)
        code, out, _ = invoke("merge", self.source, self.dest, *self.fixed, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["would_copy"], [2])
        self.assertFalse((self.dest / "shot_0002.png").exists())
        code, out, _ = invoke("merge", self.source, self.dest, *self.fixed, "--apply", "--json")
        self.assertEqual(code, 0)
        r = json.loads(out)
        self.assertEqual(r["copied"], [2])
        self.assertEqual(r["conflicts"], [1])
        self.assertEqual(a.read_bytes(), before)

    def test_preview_refuses_overwrite_even_when_ffmpeg_not_installed(self):
        self.frame(self.dest, 1)
        existing = self.base / "already.mp4"
        existing.write_bytes(b"keep")
        code, _, err = invoke("preview", self.dest, existing, *self.fixed)
        self.assertEqual(code, 1)
        self.assertIn("exist", err.lower())
        self.assertEqual(existing.read_bytes(), b"keep")

    def test_recovery_dry_run_filters_scene_step_and_held(self):
        self.frame(self.dest, 1)
        self.frame(self.dest, 3, size=(6, 4))  # mismatch, hold instead of repair
        project = {"scene": "Lookdev", "width": 20, "height": 12, "frame_step": 2,
                   "frame_start": 1, "frame_end": 5, "supported": True,
                   "file_format": "PNG", "engine": "CYCLES"}
        with patch("renderrescue.recovery.inspect_project", return_value=project), \
             patch("renderrescue.recovery.recover_frames") as blender:
            code, out, _ = invoke("recover", self.base / "scene.blend", self.dest, *self.fixed,
                                  "--end", 5, "--json")
        self.assertEqual(code, 0)
        r = json.loads(out)
        self.assertEqual(r["repair_frames"], [5])
        self.assertEqual(r["held"], {"3": "mismatch"})
        self.assertEqual(r["mode"], "dry-run")
        self.assertEqual(r["min_free_bytes"], 0)
        blender.assert_not_called()

    def test_reserve_mib_reports_bytes_in_plan_and_never_applies(self):
        project = {"scene": "Scene", "width": 20, "height": 12, "frame_step": 1,
                   "frame_start": 1, "frame_end": 4, "supported": True,
                   "file_format": "PNG", "engine": "CYCLES"}
        with patch("renderrescue.recovery.inspect_project", return_value=project), \
             patch("renderrescue.recovery.recover_frames") as blender:
            code, out, err = invoke("recover", self.base / "scene.blend", self.dest, *self.fixed,
                                    "--reserve-mib", 512, "--json")
            self.assertEqual(code, 0)
            plan = json.loads(out)
            self.assertEqual(plan["min_free_bytes"], 512 * 1024**2)
            self.assertIn("free_bytes", plan)
            self.assertEqual(plan["mode"], "dry-run")
            self.assertEqual(err, "")
            blender.assert_not_called()
            for bad in ("-1", "0.5", "NaN", "10485761"):
                self.assertEqual(invoke("recover", self.base / "scene.blend", self.dest,
                                        *self.fixed, "--reserve-mib", bad)[0], 2)

    def test_plan_checks_format_and_rejects_out_of_range(self):
        project = {"scene": "Scene", "width": 20, "height": 12, "frame_step": 1,
                   "frame_start": 1, "frame_end": 6, "supported": True,
                   "file_format": "PNG", "engine": "CYCLES"}
        with patch("renderrescue.recovery.inspect_project", return_value=project):
            code, _, err = invoke("recover", self.base / "scene.blend", self.dest, *self.fixed,
                                  "--pattern", "frame_####.exr")
            self.assertEqual(code, 1)
            self.assertIn("format", err)
            code, _, err = invoke("recover", self.base / "scene.blend", self.dest, *self.fixed,
                                  "--end", 200)
            self.assertEqual(code, 1)
            self.assertIn("outside", err)

    def test_recovery_apply_calls_only_scanned_candidates(self):
        self.frame(self.dest, 1)
        self.frame(self.dest, 3)
        project = {"scene": "Scene", "width": 20, "height": 12, "frame_step": 1,
                   "frame_start": 1, "frame_end": 4, "supported": True,
                   "file_format": "PNG", "engine": "CYCLES"}
        with patch("renderrescue.recovery.inspect_project", return_value=project), \
             patch("renderrescue.recovery.recover_frames", return_value={
                 "installed": [2], "preserved": [], "alternates": {4: "/tmp/example"}, 
                 "skipped": {}, "job_dir": "/tmp/rescue",
             }) as blender:
            code, out, _ = invoke("recover", self.base / "scene.blend", self.dest, *self.fixed,
                                  "--settle", 0, "--device", "cpu", "--min-free-mib", 24, "--apply")
            self.assertEqual(code, 0)
            self.assertIn("repaired alternative", out)
            self.assertEqual(blender.call_args.args[3], [2, 4])
            self.assertEqual(blender.call_args.kwargs["device"], "CPU")
            self.assertEqual(blender.call_args.kwargs["settle_seconds"], 0)
            self.assertEqual(blender.call_args.kwargs["min_free_bytes"], 24 * 1024**2)

    def test_read_only_failure_for_absent_program(self):
        code, _, err = invoke("inspect", self.base / "absent.blend",
                              "--blender", "rr-nonexistent-blender", "--json")
        self.assertEqual(code, 1)
        self.assertIn("error", json.loads(err))

    def test_port_bounds_checked(self):
        code, _, err = invoke("gui", "--port", 70000, "--no-browser")
        self.assertEqual(code, 1)
        self.assertIn("port", err)


if __name__ == "__main__":
    unittest.main()
