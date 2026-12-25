import json
from pathlib import Path
import re
import tempfile
import unittest

from PIL import Image

from renderrescue import core, portable


class PortableTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "private01.png"
        Image.new("RGB", (12, 15), "red").save(self.path)
        self.scan = core.scan(self.root, "private##.png", 1, 2, settle_seconds=0)

    def test_report_omits_paths_and_names(self):
        html = portable.render(self.scan)
        self.assertNotIn(self.path.name, html)
        self.assertNotIn(str(self.root), html)
        self.assertNotIn("private##", html)
        self.assertNotIn("__RR_DATA__", html)
        raw = re.search(r"const data = (.*);", html)[1]
        self.assertFalse(json.loads(raw)["sets"][0]["pictures"])

    def test_report_includes_opt_in_images(self):
        html = portable.render(self.scan, self.scan, thumbnails=True)
        data = json.loads(re.search(r"const data = (.*);", html)[1])
        self.assertEqual(len(data["sets"]), 2)
        self.assertTrue(data["sets"][0]["pictures"]["0"].startswith("/9j/"))

    def test_atomic_html(self):
        path = self.root / "out.html"
        portable.save(path, "first")
        with self.assertRaises(FileExistsError):
            portable.save(path, "second")
        self.assertEqual(path.read_text(), "first")

    def test_stale_thumbnail(self):
        self.path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            portable.render(self.scan, thumbnails=True)

    def test_same_scope_only(self):
        with self.assertRaises(ValueError):
            portable.render(self.scan, dict(self.scan, start=2))
