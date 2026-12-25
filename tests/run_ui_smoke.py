"""Optional DOM event integration. Not a visual-browser/layout test.

Install Node 22+/24 and jsdom 28.1.0 separately; run from the source checkout.
Requires installed Blender and FFmpeg. The sample is copied to a fresh temp
directory before the local-only server is started.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import threading
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from renderrescue.web import make_server

def main():
    for tool in ("node", "blender", "ffmpeg"):
        if not shutil.which(tool):
            raise SystemExit(f"Missing optional test prerequisite: {tool}")
    with tempfile.TemporaryDirectory(prefix="rr-dom-") as d:
        target = Path(d)/"project"
        shutil.copytree(ROOT/"examples"/"demo_project",target)
        with make_server() as server:
            t=threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            try:
                subprocess.run(["node",str(ROOT/"tests"/"ui_smoke.cjs"),
                    f"http://127.0.0.1:{server.server_port}",server.state.token,
                    str(target/"recovery_demo.blend"),str(target/"frames"),str(target/"preview.mp4")],
                    cwd=ROOT,check=True,timeout=240)
            finally:
                server.shutdown()
                t.join()
if __name__=="__main__":
    main()
