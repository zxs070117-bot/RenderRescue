"""The read-only settings endpoint must never create a recovery plan."""

from pathlib import Path
from unittest import TestCase, mock
import os
import shutil
import hashlib

from renderrescue.web import State

PROJECT = (
    Path(__file__).resolve().parents[1] / "examples/demo_project/recovery_demo.blend"
)


class SceneImport(TestCase):
    def setUp(self):
        self.state = State()
        self.addCleanup(self.state.close)

    def test_invalid_input(self):
        for path in ["", "relative.blend", __file__]:
            with self.assertRaises(ValueError):
                self.state.action("settings", {"project": path})

    def test_invalid_executable(self):
        with self.assertRaisesRegex(ValueError, "installed Blender"):
            self.state.action(
                "settings", {"project": str(PROJECT), "blender": __file__}
            )

    def test_busy_job(self):
        self.state.job = {"state": "running"}
        with self.assertRaisesRegex(ValueError, "active job"):
            self.state.action("settings", {})

    @mock.patch("renderrescue.recovery._tool", return_value="blender")
    @mock.patch("renderrescue.recovery.inspect_project")
    def test_metadata_scope(self, inspect, tool):
        inspect.return_value = dict(
            scene="Shot",
            frame_start=-1,
            frame_end=35,
            frame_step=2,
            fps=23.976,
            width=80,
            height=90,
            file_format="PNG",
            supported=True,
            limitations=[],
            filepath="/private",
        )
        result = self.state.action(
            "settings", {"project": str(PROJECT), "scene": "Shot"}
        )
        self.assertNotIn("filepath", result)
        self.assertEqual(result["frame_step"], 2)
        inspect.assert_called_once_with(PROJECT, blender="blender", scene="Shot")
        self.assertIsNone(self.state.plan)

    def test_saved_scene(self):
        if os.getenv("RENDERRESCUE_E2E") != "1" or not shutil.which("blender"):
            self.skipTest("Opt-in Blender test")
        before = hashlib.sha256(PROJECT.read_bytes()).digest()
        data = self.state.action("settings", {"project": str(PROJECT)})
        self.assertEqual(
            [data[k] for k in ("frame_start", "frame_end", "width", "height", "fps")],
            [1, 12, 320, 180, 12],
        )
        self.assertIsNone(self.state.report)
        self.assertIsNone(self.state.job)
        self.assertEqual(before, hashlib.sha256(PROJECT.read_bytes()).digest())
