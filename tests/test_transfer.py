"""Real independent copy, failure, retry and receipt integrity checks."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

from renderrescue import core, sequence, cli
from renderrescue.transfer import MARKER, plan_transfer, transfer
from renderrescue.web import State


class TransferTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.src = self.base / "原始 帧"
        self.dst = self.base / "新盘"
        self.src.mkdir()
        self.dst.mkdir()
        for n in [1, 3, 5]:
            Image.new("RGB", (13, 17), (n, 12, 23)).save(self.src / f"{n:02}.png")
        (self.src / "04.png").write_bytes(b"broken")
        self.params = dict(
            folder=str(self.src), pattern="##.png", start=1, end=5, settle_seconds=0
        )
        self.report = core.scan(**self.params)
        self.original = {f.name: f.read_bytes() for f in self.src.iterdir()}

    def plan(self):
        return plan_transfer(self.report, self.dst, 0)

    def test_open_file_identity(self):
        a, b = self.base / "a", self.base / "b"
        a.write_bytes(b"same")
        b.write_bytes(b"same")
        snapshot = core._snap(a.lstat())
        with a.open("rb") as original, b.open("rb") as unrelated:
            self.assertTrue(core._same_open_file(original, a, snapshot))
            self.assertFalse(core._same_open_file(unrelated, a, snapshot))

    def test_dry_run_true_bytes(self):
        result = self.plan()["summary"]
        self.assertEqual(result["copy"], [1, 3, 5])
        self.assertEqual(result["holes"], [2, 4])
        self.assertEqual(
            result["copy_bytes"],
            sum(len(self.original[x]) for x in ("01.png", "03.png", "05.png")),
        )
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_resume_after_interrupt_no_new_write_to_kept(self):
        def stop(i, n):
            if i == 1:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            transfer(self.plan(), stop)
        first = self.dst / "01.png"
        old = core._snap(first.stat())
        r = transfer(self.plan())
        self.assertEqual(r["copied"], [3, 5])
        self.assertEqual(r["kept"], [1])
        self.assertEqual(core._snap(first.stat()), old)
        self.assertEqual(
            {f.name: f.read_bytes() for f in self.src.iterdir()}, self.original
        )
        self.assertFalse((self.dst / "04.png").exists())
        self.assertFalse(first.samefile(self.src / first.name))
        self.assertFalse(transfer(self.plan())["copied"])

    def test_nested_output_rejected(self):
        self.dst = self.src / "other"
        self.dst.mkdir()
        with self.assertRaises(ValueError):
            self.plan()

    def test_incompatible_resume_rejected(self):
        transfer(self.plan())
        self.report["end"] = 30
        with self.assertRaisesRegex(ValueError, "different transfer"):
            self.plan()

    def test_conflict_preserves_target(self):
        transfer(self.plan())
        f = self.dst / "03.png"
        f.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.plan()
        self.assertEqual(f.read_bytes(), b"other")

    def test_unrelated_destination(self):
        (self.dst / "notes.txt").touch()
        with self.assertRaisesRegex(ValueError, "empty"):
            self.plan()

    def test_guard_after_review(self):
        plan = self.plan()
        with patch("shutil.disk_usage") as usage:
            usage.return_value.free = 1
            with self.assertRaisesRegex(ValueError, "Insufficient"):
                transfer(plan)
        self.assertFalse(list(self.dst.iterdir()))

    def test_changed_source_no_partial_copy(self):
        plan = self.plan()
        (self.src / "03.png").write_bytes(b"moved")
        with self.assertRaisesRegex(ValueError, "changed"):
            transfer(plan)
        self.assertFalse((self.dst / "03.png").exists())
        self.assertFalse(list(self.dst.glob(".rr-copy-*")))

    def test_race_preserves_new_file(self):
        def writer(i, n):
            if i == 0:
                (self.dst / "01.png").write_bytes(b"other")

        with self.assertRaises(FileExistsError):
            transfer(self.plan(), writer)
        self.assertEqual((self.dst / "01.png").read_bytes(), b"other")

    def test_held_not_converted_to_missing(self):
        self.report["frames"][2]["status"] = "busy"
        with self.assertRaisesRegex(ValueError, "busy"):
            self.plan()

    def test_web_rejects_stale_transfer(self):
        s = State()
        self.addCleanup(s.close)
        p = s.action("scan", self.params)
        r = s.action(
            "transfer", dict(id=p["report_id"], target=str(self.dst), reserve_mib=0)
        )
        s.action("scan", self.params)
        with self.assertRaises(ValueError):
            s.action("apply", dict(id=p["report_id"], nonce=r["nonce"], confirmed=True))
        self.assertFalse((self.dst / MARKER).exists())

    def test_cli_transfer(self):
        args = cli.parser().parse_args(
            [
                "transfer",
                str(self.src),
                str(self.dst),
                "-p",
                "##.png",
                "--start",
                "1",
                "--end",
                "5",
                "--settle",
                "0",
                "--reserve-mib",
                "0",
                "--apply",
            ]
        )
        r, _, code = cli._dispatch(args)
        self.assertEqual(code, 0)
        self.assertEqual(r["result"]["holes"], [2, 4])

    def assembly(self):
        for n in (2, 4):
            Image.new("RGB", (13, 17)).save(self.dst / f"{n:02}.png")
        return Path(
            sequence.assemble(sequence.plan_assembly(self.report, self.dst, self.base))[
                "folder"
            ]
        )

    def test_detect_decodable_replacement_and_deletion(self):
        root = self.assembly()
        self.assertEqual(sequence.verify_receipt(root)["matched"], 5)
        Image.new("RGB", (13, 17), "blue").save(root / "01.png")
        (root / "02.png").unlink()
        r = sequence.verify_receipt(root)
        self.assertEqual(r["matched"], 3)
        self.assertEqual(
            r["problems"], {"01.png": "digest mismatch", "02.png": "missing"}
        )
        self.assertEqual(
            cli._dispatch(cli.parser().parse_args(["verify", str(root)]))[2], 3
        )

    def test_reject_receipt_path_and_devices(self):
        for name in ("../a.png", "a:stream.png", "CON.png", "x\\file.png", "f.txt"):
            (self.dst / "verified.json").write_text(
                json.dumps({"frames": {name: "0" * 64}})
            )
            with self.assertRaises(ValueError):
                sequence.verify_receipt(self.dst)

    def test_duplicate_receipt(self):
        (self.dst / "verified.json").write_text('{"frames":{},"frames":{}}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            sequence.verify_receipt(self.dst)

    def test_receipt_link(self):
        try:
            os.symlink(self.src / "01.png", self.dst / "verified.json")
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(ValueError):
            sequence.verify_receipt(self.dst)

    def test_web_verify(self):
        root = self.assembly()
        state = State()
        self.addCleanup(state.close)
        p = state.action("scan", {**self.params, "folder": str(root)})
        self.assertTrue(p["has_receipt"])
        self.assertEqual(state.action("verify", dict(id=p["report_id"]))["matched"], 5)


@unittest.skipUnless(
    os.environ.get("RENDERRESCUE_E2E") == "1" and __import__("shutil").which("blender"),
    "Blender opt-in",
)
class DriveRecovery(unittest.TestCase):
    def test_real_transfer_interrupt_resume_recover(self):
        import shutil, hashlib
        from renderrescue.recovery import recover_frames

        demo = Path(__file__).resolve().parents[1] / "examples/demo_project"
        second = (
            "/dev/shm"
            if Path("/dev/shm").is_dir()
            and os.access("/dev/shm", os.W_OK)
            and shutil.disk_usage("/dev/shm").free > 24 * 1024**2
            else None
        )
        with (
            tempfile.TemporaryDirectory() as td,
            tempfile.TemporaryDirectory(dir=second) as out,
        ):
            src = Path(td) / "source"
            shutil.copytree(demo, src)

            def hashes():
                return {
                    f.relative_to(src): hashlib.sha256(f.read_bytes()).hexdigest()
                    for f in src.rglob("*")
                    if f.is_file()
                }

            original = hashes()
            report = core.scan(src / "frames", "shot_####.png", 1, 12, settle_seconds=0)
            plan = plan_transfer(report, out, 0)
            print(
                f"Transfer volume IDs {src.stat().st_dev} -> {Path(out).stat().st_dev}"
            )

            def interrupt(i, n):
                if i == 3:
                    raise KeyboardInterrupt

            with self.assertRaises(KeyboardInterrupt):
                transfer(plan, interrupt)
            result = transfer(plan_transfer(report, out, 0))
            self.assertEqual(result["kept"], [1, 2, 3])
            self.assertEqual(result["copied"], [5, 6, 9, 10])
            self.assertEqual(result["holes"], [4, 7, 8, 11, 12])
            self.assertEqual(
                core.merge(
                    src / "from_other_machine",
                    out,
                    "shot_####.png",
                    1,
                    12,
                    apply=True,
                    settle_seconds=0,
                )["copied"],
                [8],
            )
            r = recover_frames(
                src / "recovery_demo.blend",
                out,
                "shot_####.png",
                [4, 7, 11, 12],
                device="CPU",
                timeout=180,
                settle_seconds=0,
            )
            self.assertEqual(r["installed"], [4, 7, 11, 12])
            self.assertFalse(r["alternates"])
            self.assertEqual(
                core.scan(out, "shot_####.png", 1, 12, settle_seconds=0)["counts"][
                    "valid"
                ],
                12,
            )
            self.assertEqual(hashes(), original)


class WindowsLayoutTests(unittest.TestCase):
    def test_numeric_blender_order_and_steam(self):
        from renderrescue.recovery import _windows_blender

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env = {"ProgramFiles": str(root)}
            steam = root / "Steam/steamapps/common/Blender/blender.exe"
            steam.parent.mkdir(parents=True)
            steam.touch()
            self.assertEqual(_windows_blender(env), str(steam))
            for version in ("4.9", "4.10", "5.0 Beta"):
                f = root / "Blender Foundation" / ("Blender " + version) / "blender.exe"
                f.parent.mkdir(parents=True)
                f.touch()
            self.assertIn("4.10", _windows_blender(env))

    def test_expanded_device_names(self):
        for pattern in ("COM#.png", "lpt#.foo.jpg"):
            with self.assertRaises(ValueError):
                core.frame_name(pattern, 1)
        self.assertEqual(core.frame_name("COM##.png", 1), "COM01.png")
