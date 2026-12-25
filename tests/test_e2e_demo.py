"""Optional end-to-end test of real Blender output recovery.

Set RENDERRESCUE_E2E=1 to opt in. Requires Blender, Pillow, FFmpeg & FFprobe.
Runs on a fresh copy of the bundled test project and never mutates the sample.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo_project"

def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

@unittest.skipUnless(
    os.environ.get("RENDERRESCUE_E2E") == "1"
    and all(shutil.which(x) for x in ("blender", "ffmpeg", "ffprobe")),
    "opt in with RENDERRESCUE_E2E=1; install Blender, FFmpeg and FFprobe",
)
class EndToEndDemo(unittest.TestCase):
    def test_cli_full_interrupted_sequence(self):
        with tempfile.TemporaryDirectory(prefix="rr-e2e-") as temp:
            p = Path(temp) / "project with spaces"
            shutil.copytree(DEMO, p)
            frames = p / "frames"
            project = p / "recovery_demo.blend"
            donor = p / "from_other_machine"
            before = {x:sha(x) for x in frames.glob("*.png")}
            before[project] = sha(project)
            # An actual corrupted file is in the sample; preserve it by hash.
            common = ["--pattern","shot_####.png","--start","1","--end","12","--size","320x180","--settle","0"]
            def cli(*args, exit_code=0):
                cp = subprocess.run([sys.executable,"-m","renderrescue",*map(str,args),"--json"],
                                    cwd=ROOT,capture_output=True,text=True,encoding="utf-8",timeout=180)
                self.assertEqual(cp.returncode, exit_code, cp.stdout+"\n"+cp.stderr)
                return json.loads(cp.stdout)
            report = cli("scan",frames,*common)
            self.assertEqual(report["repair_frames"],[4,7,8,11,12])
            self.assertEqual(report["counts"]["valid"],7)
            prefix = cli("preview",frames,p/"prefix.mp4",*common,"--fps","12")
            self.assertEqual(prefix["count"],3)
            plan = cli("merge",donor,frames,*common)
            self.assertEqual(plan["would_copy"],[8])
            self.assertFalse((frames/"shot_0008.png").exists())
            m = cli("merge",donor,frames,*common,"--apply")
            self.assertEqual(m["copied"],[8])
            wanted = cli("recover",project,frames,*common,"--device","CPU")
            self.assertEqual(wanted["repair_frames"],[4,7,11,12])
            self.assertFalse((frames/"shot_0007.png").exists())
            recovered = cli("recover",project,frames,*common,"--device","CPU","--apply","--timeout","120")["result"]
            self.assertEqual(sorted(recovered["installed"]),[7,11,12])
            alt = Path(recovered["alternates"]["4"])
            self.assertTrue(alt.is_file())
            for file,h in before.items():
                self.assertEqual(sha(file),h, str(file)+" changed unexpectedly")
            # Build a separate complete sequence without touching any existing file.
            combined = p / "complete"
            combined.mkdir()
            self.assertEqual(len(cli("merge",frames,combined,*common,"--apply")["copied"]),11)
            self.assertEqual(cli("merge",alt.parent,combined,*common,"--apply")["copied"],[4])
            final = cli("scan",combined,*common,"--check")
            self.assertEqual(final["counts"]["valid"],12)
            out = p/"final.mp4"
            info = cli("preview",combined,out,*common,"--fps","12")
            self.assertEqual(info["count"],12)
            raw = subprocess.check_output(["ffprobe","-v","error","-count_frames","-select_streams","v:0","-show_entries","stream=nb_read_frames,width,height,r_frame_rate","-of","json",str(out)], text=True)
            stream=json.loads(raw)["streams"][0]
            self.assertEqual(int(stream["nb_read_frames"]),12)
            self.assertEqual((stream["width"],stream["height"],stream["r_frame_rate"]),(320,180,"12/1"))
            subprocess.run(["ffmpeg","-v","error","-xerror","-i",str(out),"-f","null","-"],check=True)
