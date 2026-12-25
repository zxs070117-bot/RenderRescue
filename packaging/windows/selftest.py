"""Offline smoke test for installed packages. No user scene or GPU required."""

from pathlib import Path
import tempfile
import threading
from urllib.request import build_opener, ProxyHandler

from PIL import Image
from renderrescue import __version__, core, sequence, portable, transfer
from renderrescue.web import make_server


def check(ok, step):
    if not ok:
        raise RuntimeError(step)
    print("PASS / 通过   " + step, flush=True)


def run():
    print("RenderRescue", __version__, "· local self-test / 本地自检")
    with tempfile.TemporaryDirectory(prefix="RenderRescue 自检 ") as td:
        base = Path(td)
        src, alt, dst = [base / name for name in ("source", "修复", "新盘")]
        for folder in (src, alt, dst):
            folder.mkdir()
        Image.new("RGB", (16, 16), "red").save(src / "01.png")
        (src / "02.png").write_bytes(b"broken")
        Image.new("RGB", (16, 16), "blue").save(alt / "02.png")
        r = core.scan(src, "##.png", 1, 2, settle_seconds=0)
        check(
            r["repair_frames"] == [2] and r["counts"]["valid"] == 1, "Decode / 图片解码"
        )
        t = transfer.transfer(transfer.plan_transfer(r, dst, 0))
        check(t["copied"] == [1] and t["holes"] == [2], "Transfer / 换盘复制")
        a = sequence.assemble(sequence.plan_assembly(r, alt, base))
        check(
            sequence.verify_receipt(a["folder"])["matched"] == 2
            and (src / "02.png").read_bytes() == b"broken",
            "Verify copies / 校验副本和原件",
        )
        out = base / "review.html"
        portable.save(out, portable.render(r, thumbnails=True))
        check(out.stat().st_size > 1000, "Offline report / 离线报告")
    with make_server() as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            client = build_opener(ProxyHandler({}))
            for asset in ("", "app.js", "app.css"):
                with client.open(
                    f"http://127.0.0.1:{server.server_port}/{asset}", timeout=10
                ) as response:
                    check(
                        response.status == 200 and len(response.read()) > 1000,
                        asset or "Dashboard / 工作台",
                    )
        finally:
            server.shutdown()
            worker.join()
    print("Core checks only. Blender, FFmpeg and GPU not tested. 未运行渲染与编码。")


if __name__ == "__main__":
    run()
