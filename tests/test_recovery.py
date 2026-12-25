"""Offline unit coverage plus real Blender integration when Blender is on PATH."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from renderrescue.core import inspect_frame
from renderrescue import recovery
from renderrescue.recovery import (
    RecoveryError, _publish_without_replacing, inspect_project, recover_frames,
)

BLENDER = os.environ.get("RENDERRESCUE_TEST_BLENDER") or shutil.which("blender")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SafePublicationTests(unittest.TestCase):
    def test_no_clobber(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            mine, theirs = root / "stage", root / "original"
            mine.write_bytes(b"mine")
            theirs.write_bytes(b"theirs")
            self.assertFalse(_publish_without_replacing(mine, theirs))
            self.assertEqual(theirs.read_bytes(), b"theirs")
            self.assertEqual(mine.read_bytes(), b"mine")
            theirs.unlink()
            self.assertTrue(_publish_without_replacing(mine, theirs))
            self.assertEqual(theirs.read_bytes(), b"mine")
            self.assertFalse(mine.exists())

    def test_preflight_errors(self):
        with self.assertRaises(RecoveryError):
            inspect_project("not-a-real-project.blend")
        with self.assertRaises(RecoveryError):
            recover_frames("no.blend", ".", "####.png", [1], device="not-a-device")
        for invalid in (-1, True, 1.5, None):
            with self.subTest(reserve=invalid), self.assertRaisesRegex(RecoveryError, "min_free_bytes"):
                recover_frames("no.blend", ".", "####.png", [1], min_free_bytes=invalid)

    def test_reserve_preflight_no_render_or_new_job(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            blend = root / "fixture.blend"
            blend.write_bytes(b"mock")
            output = root / "images"
            output.mkdir()
            meta = dict(supported=True, file_format="PNG", frame_start=1, frame_end=3, frame_step=1,
                        scene="Scene", width=8, height=8)
            with (patch.object(recovery, "inspect_project", return_value=meta),
                  patch.object(recovery, "_tool", return_value="blender"),
                  patch.object(recovery, "_invoke") as renderer,
                  patch.object(recovery.shutil, "disk_usage") as usage):
                usage.return_value.free = 255
                with self.assertRaisesRegex(RecoveryError, "255 bytes free; 512 bytes required"):
                    recover_frames(blend, output, "####.png", [1], min_free_bytes=512)
                renderer.assert_not_called()
                usage.side_effect = OSError("filesystem error")
                with self.assertRaisesRegex(RecoveryError, "Cannot check available output disk space"):
                    recover_frames(blend, output, "####.png", [1], min_free_bytes=512)
                renderer.assert_not_called()
                self.assertEqual(list(output.iterdir()), [])


@unittest.skipUnless(BLENDER, "real-Blender integration requires blender on PATH")
class BlenderRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="renderrescue-integration-")
        cls.addClassCleanup(cls.tmp.cleanup)
        root = Path(cls.tmp.name)
        cls.project = root / "含 空格.blend"
        cls.unsafe = root / "file-output.blend"
        setup = root / "create.py"
        setup.write_text("""
import bpy, sys
from pathlib import Path
dst, unsafe = sys.argv[sys.argv.index("--") + 1:]
s = bpy.context.scene
s.name = "Main Shot"
s.frame_start, s.frame_end, s.frame_step = 1, 9, 2
s.render.engine = "CYCLES"
s.cycles.device = "CPU"
s.cycles.samples = 1
s.cycles.use_denoising = False
s.render.threads_mode = "FIXED"
s.render.threads = 1
s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = 96, 64, 100
s.render.image_settings.file_format = "PNG"
s.render.image_settings.color_mode = "RGBA"
s.render.fps = 24
s.render.filepath = "//DO_NOT_WRITE/shot_####"
cube = bpy.data.objects.get("Cube")
cube.location.x = -1.0
cube.keyframe_insert(data_path="location", frame=1)
cube.location.x = 1.0
cube.keyframe_insert(data_path="location", frame=3)
s.frame_set(1)
bpy.data.scenes.new("Unused")
bpy.ops.wm.save_as_mainfile(filepath=dst, compress=True)
# Blender 4.x supports scene.node_tree; 5.x has a compositor node group.
if hasattr(s, "compositing_node_group"):
    tree = bpy.data.node_groups.new("Test compositor", "CompositorNodeTree")
    s.compositing_node_group = tree
else:
    s.use_nodes = True
    tree = s.node_tree
tree.nodes.new("CompositorNodeOutputFile")
bpy.ops.wm.save_as_mainfile(filepath=unsafe)
# Independent reference: use Blender's ordinary animation writer rather than
# the private bridge. The saved source file is unchanged from the first save.
bpy.ops.wm.open_mainfile(filepath=dst, load_ui=False, use_scripts=False)
s = bpy.context.scene
s.frame_start = s.frame_end = 3
s.render.filepath = str(Path(dst).with_name("golden_####"))
bpy.ops.render.render(animation=True)
""".strip(), encoding="utf-8")
        cmd = [BLENDER, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
               "--python-exit-code", "71", "--python", str(setup), "--", str(cls.project), str(cls.unsafe)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        if proc.returncode:
            raise RuntimeError(proc.stdout[-4000:] + proc.stderr[-4000:])
        cls.project_hash = digest(cls.project)
        cls.golden3 = root / "golden_0003.png"

    def frame(self, root, n):
        return root / f"shot_{n:04}.png"

    def apply(self, root, frames, **kwargs):
        return recover_frames(self.project, root, "shot_####.png", frames,
                              blender=BLENDER, scene="Main Shot", device="CPU",
                              timeout=90, settle_seconds=0, **kwargs)

    def test_metadata_and_blocked_outputs(self):
        m = inspect_project(self.project, blender=BLENDER)
        self.assertEqual((m["scene"], m["frame_start"], m["frame_end"], m["frame_step"]),
                         ("Main Shot", 1, 9, 2))
        self.assertEqual((m["width"], m["height"], m["file_format"], m["fps"]), (96, 64, "PNG", 24))
        self.assertIn("Unused", m["scenes"])
        self.assertTrue(m["supported"], m["limitations"])
        bad = inspect_project(self.unsafe, blender=BLENDER)
        self.assertFalse(bad["supported"])
        self.assertIn("File Output", " ".join(bad["limitations"]))

    def test_real_interrupt_resume_and_preserve_corrupt(self):
        with tempfile.TemporaryDirectory(dir=self.tmp.name, prefix="frames-") as temp:
            root = Path(temp)
            def interrupt(line):
                if line == "Installed: frame 1":
                    raise KeyboardInterrupt("simulate user stopping the render")
            with self.assertRaises(KeyboardInterrupt):
                self.apply(root, [1, 3, 5], on_progress=interrupt)
            first = self.frame(root, 1)
            self.assertEqual(inspect_frame(first, settle_seconds=0)["status"], "valid")
            first_digest, first_mtime = digest(first), first.stat().st_mtime_ns
            self.assertFalse(self.frame(root, 3).exists())
            manifest = next(root.glob("renderrescue-job-*/result.json"))
            self.assertEqual(json.loads(manifest.read_text())["stage"], "interrupted")
            corrupt = self.frame(root, 5)
            corrupt.write_bytes(b"not an image")
            later = self.apply(root, [1, 3, 5])
            self.assertEqual(later["installed"], [3])
            self.assertEqual(later["preserved"], [1])
            self.assertEqual(later["skipped"], {})
            self.assertIn(5, later["alternates"])
            self.assertEqual(inspect_frame(Path(later["alternates"][5]), expected_size=(96,64), settle_seconds=0)["status"], "valid")
            self.assertEqual(inspect_frame(self.frame(root, 3), expected_size=(96,64), settle_seconds=0)["status"], "valid")
            # Compare actual pixels of the animated shot, not PNG metadata.
            from PIL import Image
            with Image.open(self.golden3) as reference, Image.open(self.frame(root, 3)) as recovered, Image.open(first) as old:
                self.assertEqual(recovered.convert("RGB").tobytes(), reference.convert("RGB").tobytes())
                self.assertNotEqual(old.convert("RGB").tobytes(), reference.convert("RGB").tobytes())
            self.assertEqual(corrupt.read_bytes(), b"not an image")
            self.assertEqual((digest(first), first.stat().st_mtime_ns), (first_digest, first_mtime))
            self.assertEqual(digest(self.project), self.project_hash)
            self.assertFalse((self.project.parent / "DO_NOT_WRITE").exists())
            self.assertEqual(json.loads((Path(later["job_dir"]) / "result.json").read_text())["stage"], "complete")

    def test_gpu_selection_reports_availability(self):
        with tempfile.TemporaryDirectory(dir=self.tmp.name) as temp:
            try:
                output = recover_frames(self.project, temp, "shot_####.png", [1],
                                        blender=BLENDER, scene="Main Shot", device="CUDA", timeout=90)
            except RecoveryError as exc:
                self.assertIn("CUDA", str(exc).upper(), str(exc))
                self.assertFalse(self.frame(Path(temp), 1).exists())
            else:
                self.assertTrue(output["device_selection"].startswith("CUDA:"))
                self.assertEqual(output["installed"], [1])

    def test_low_disk_between_actual_frames_retains_first(self):
        # Mock only the Blender child's disk-usage measurement, not rendering
        # or the guard itself. This simulates a second process filling the disk
        # without risking actual disk exhaustion.
        with tempfile.TemporaryDirectory(dir=self.tmp.name, prefix="low-disk-") as temp:
            root = Path(temp)
            wrapper = root / "mock_disk_bridge.py"
            wrapper.write_text("""
import importlib.util
from types import SimpleNamespace
spec = importlib.util.spec_from_file_location("original_bridge", %r)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
free_bytes = iter([1024, 255])  # enough at frame 1, below reserve at frame 3
module.shutil = SimpleNamespace(disk_usage=lambda _path: SimpleNamespace(free=next(free_bytes)))
module.main()
""" % str(recovery._BRIDGE), encoding="utf-8")
            # inspect_project shares the bridge, but it does not check disk.
            with patch.object(recovery, "_BRIDGE", wrapper):
                with self.assertRaisesRegex(RecoveryError, "before frame 3: 255 bytes free; 512 bytes required"):
                    self.apply(root, [1, 3, 5], min_free_bytes=512)
            first = self.frame(root, 1)
            self.assertEqual(inspect_frame(first, settle_seconds=0)["status"], "valid")
            first_hash = digest(first)
            self.assertFalse(self.frame(root, 3).exists())
            self.assertFalse(self.frame(root, 5).exists())
            job = next(root.glob("renderrescue-job-*"))
            report = json.loads((job / "result.json").read_text(encoding="utf-8"))
            self.assertEqual((report["stage"], report["min_free_bytes"], report["free_bytes"]),
                             ("failed", 512, 255))
            self.assertEqual(report["installed"], [1])
            self.assertIn("Disk reserve reached", report["error"])
            self.assertFalse(any((job / "pending").iterdir()))
            # Turn off the synthetic low-space condition and finish normally.
            resumed = self.apply(root, [1, 3, 5], min_free_bytes=512)
            self.assertEqual(resumed["installed"], [3, 5])
            self.assertEqual(resumed["preserved"], [1])
            self.assertEqual(resumed["min_free_bytes"], 512)
            self.assertGreaterEqual(resumed["free_bytes"], 512)
            self.assertEqual(digest(first), first_hash)
            self.assertEqual(digest(self.project), self.project_hash)

    def test_unsupported_range_format_scene(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(RecoveryError, "step"):
                self.apply(Path(temp), [2])
            with self.assertRaisesRegex(RecoveryError, "suffix"):
                recover_frames(self.project, temp, "shot_####.jpeg", [1], blender=BLENDER)
            with self.assertRaisesRegex(RecoveryError, "No such scene"):
                inspect_project(self.project, blender=BLENDER, scene="absent")
            with self.assertRaisesRegex(RecoveryError, "File Output"):
                recover_frames(self.unsafe, temp, "shot_####.png", [1], blender=BLENDER)
            self.assertEqual(list(Path(temp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
