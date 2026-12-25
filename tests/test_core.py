import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from renderrescue import core


class TestCore(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a = self.root/"source"
        self.b = self.root/"target"
        self.a.mkdir(); self.b.mkdir()
        self.p = "shot_####.png"

    def frame(self,n,shape=(13,11),color=None,where=None,pattern=None):
        where = where or self.a
        f = where/core.frame_name(pattern or self.p,n)
        Image.new("RGB",shape,color or (n%256*17%256,20,40)).save(f)
        t = time.time()-100+n
        os.utime(f,(t,t))
        return f

    def test_signed_names_ranges_and_guardrails(self):
        self.assertEqual(core.frame_name("shot_####_L.png",-20),"shot_-0020_L.png")
        self.assertEqual(core.frame_name("##.png",100),"100.png")
        self.assertEqual(core.compact_ranges([8,4,1,4,2,9]),"1-2,4,8-9")
        self.assertEqual(core.compact_ranges([]),"")
        for bad in ("../####.png","a/####.png","C:\\####.png", "#-#.png","plain.png","####.mp4"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                core.frame_name(bad,1)
        for opts in (dict(start=2,end=1),dict(start=0,end=200000),dict(start=0,end=1,seconds_per_frame=float("nan"))):
            with self.subTest(opts=opts),self.assertRaises(ValueError): core.scan(self.a,self.p,**opts)

    def test_sorted_plan_real_decode_wrong_type_and_exact_pattern(self):
        self.frame(1)
        self.frame(2).write_bytes(b"")
        jpg = self.frame(4)
        Image.new("RGB",(13,11)).save(jpg,format="JPEG")
        self.frame(5)
        self.frame(3,pattern="shot_####_aux.png")
        self.frame(3,pattern="shot_##.png")
        r = core.scan(self.a,self.p,1,5,settle_seconds=0,seconds_per_frame=12)
        self.assertEqual([i["status"] for i in r["frames"]],["valid","corrupt","missing","corrupt","valid"])
        self.assertEqual(r["repair_ranges"],"2-4")
        self.assertEqual(r["estimates"]["remaining_seconds"],36)
        self.assertEqual(r["estimates"]["remaining_bytes"],3*r["estimates"]["bytes_per_frame"])
        self.assertGreater(r["estimates"]["free_bytes"],0)

    def test_busy_never_planned(self):
        f = self.frame(2)
        f.write_bytes(b"partial")
        r = core.scan(self.a,self.p,2,2,settle_seconds=60)
        self.assertEqual(r["frames"][0]["status"],"busy")
        self.assertEqual(r["repair_frames"],[])

    def test_file_changes_mid_scan(self):
        f = self.frame(1)
        orig = core._decode_pillow
        def changing(path,fmt):
            size = orig(path,fmt)
            os.utime(f,(1234567890,1234567890))
            return size
        with patch.object(core,"_decode_pillow",changing):
            self.assertEqual(core.inspect_frame(f,settle_seconds=0)["status"],"busy")

    def test_size_mismatch_and_tie_do_not_rerender(self):
        self.frame(1); self.frame(2,(8,7))
        r=core.scan(self.a,self.p,1,2)
        self.assertEqual(r["counts"]["unverified"],2)
        self.frame(3)
        r=core.scan(self.a,self.p,1,3)
        self.assertEqual((r["width"],r["height"]),(13,11))
        self.assertEqual(r["counts"]["mismatch"],1)
        self.assertEqual(r["repair_frames"],[])
        self.assertEqual(core.inspect_frame(self.a/"shot_0001.png",expected_size=(8,7))["status"],"mismatch")

    def test_ambiguous_eta_and_known_eta(self):
        for i in range(1,5):
            f=self.frame(i)
            os.utime(f,(1600000000+4*i,1600000000+4*i))
        r=core.scan(self.a,self.p,1,5)
        self.assertEqual(r["estimates"]["seconds_per_frame"],4)
        self.assertEqual(r["estimates"]["remaining_seconds"],4)
        self.assertIsNone(core.scan(self.a,self.p,2,4)["estimates"]["seconds_per_frame"])
        self.assertIsNone(core.scan(self.b,self.p,1,3)["estimates"]["remaining_bytes"])

    def test_multiframe_and_symlink_not_followed(self):
        a=Image.new("RGB",(10,8),(1,2,3)); b=Image.new("RGB",(10,8),(6,5,4))
        f=self.a/"stack_0001.tiff"
        a.save(f,save_all=True,append_images=[b])
        self.assertEqual(core.inspect_frame(f,settle_seconds=0)["status"],"unverified")
        try:
            link = self.a/"shot_0001.png"; link.symlink_to(f)
        except OSError:
            self.skipTest("symlinks not supported on host")
        self.assertEqual(core.inspect_frame(link,settle_seconds=0)["status"],"unverified")

    def test_png_jpeg_tiff_and_damaged_pixels(self):
        for suffix in ("png","jpg","tiff"):
            with self.subTest(suffix=suffix):
                f=self.frame(1,pattern="####."+suffix)
                self.assertEqual(core.inspect_frame(f)["status"],"valid")
                f.write_bytes(f.read_bytes()[:len(f.read_bytes())//2])
                self.assertNotEqual(core.inspect_frame(f,settle_seconds=0)["status"],"valid")

    def test_truncated_terminal_png_vs_unusual_trailing_data(self):
        f = self.frame(1)
        original = f.read_bytes()
        f.write_bytes(original[:-4])
        self.assertEqual(core.inspect_frame(f,settle_seconds=0)["status"],"corrupt")
        f.write_bytes(original+b"trail")
        self.assertEqual(core.inspect_frame(f,settle_seconds=0)["status"],"unverified")

    def test_merge_dry_run_safe_install_and_conflicts(self):
        for n in range(1,5): self.frame(n)
        shutil.copy2(self.a/"shot_0001.png",self.b/"shot_0001.png")
        bad=self.frame(2,where=self.b,color=(255,255,255))
        broken=self.frame(3,where=self.b); broken.write_bytes(b"bad")
        old=bad.read_bytes()
        dry=core.merge(self.a,self.b,self.p,1,4,settle_seconds=0)
        self.assertEqual(dry["would_copy"],[4]); self.assertEqual(dry["identical"],[1])
        self.assertEqual(dry["conflicts"],[2,3]); self.assertEqual(len(list(self.b.iterdir())),3)
        real=core.merge(self.a,self.b,self.p,1,4,settle_seconds=0,apply=True)
        self.assertEqual(real["copied"],[4]); self.assertEqual(bad.read_bytes(),old)
        self.assertEqual(broken.read_bytes(),b"bad")
        self.assertEqual(len(list(self.b.iterdir())),4)
        self.assertEqual(core.merge(self.a,self.b,self.p,1,4,settle_seconds=0,apply=True)["identical"],[1,4])

    def test_merge_race_does_not_replace_new_destination(self):
        self.frame(1)
        orig=core._install_new
        def racing(staged,dest):
            dest.write_bytes(b"concurrent file"); orig(staged,dest)
        with patch.object(core,"_install_new",racing):
            r=core.merge(self.a,self.b,self.p,1,1,settle_seconds=0,apply=True)
        self.assertEqual(r["conflicts"],[1])
        self.assertEqual((self.b/"shot_0001.png").read_bytes(),b"concurrent file")
        self.assertEqual(len(list(self.b.iterdir())),1)

    def test_merge_refuses_size_and_partial_source(self):
        self.frame(1,where=self.b); self.frame(3,(9,11))
        self.frame(2).write_bytes(b"bad")
        r=core.merge(self.a,self.b,self.p,1,3,settle_seconds=0,apply=True)
        self.assertCountEqual(r["skipped"],[1,2,3])
        self.assertEqual(len(list(self.b.iterdir())),1)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg not installed")
    def test_preview_true_encoding_count_order_and_no_clobber(self):
        import json
        folder=self.a/"quote's 测试"
        folder.mkdir()
        self.frame(1,where=folder,color=(255,0,0)); self.frame(2,where=folder,color=(0,255,0))
        self.frame(4,where=folder,color=(0,0,255))
        # Verify a hole in the middle is not duplicated or flattened unless explicit.
        r=core.scan(folder,self.p,1,4)
        for skip,expected in ((False,[1,2]),(True,[1,2,4])):
            target=self.b/f"test{skip}.mp4"
            p=core.preview(r,target,fps=24,skip_gaps=skip)
            self.assertEqual(p["frames"],expected)
            probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(target)]))
            self.assertEqual(len(probe["streams"]),1)
            self.assertEqual(probe["streams"][0]["codec_name"],"h264")
            self.assertEqual(int(probe["streams"][0]["nb_frames"]),len(expected))
            self.assertAlmostEqual(float(probe["streams"][0]["duration"]),len(expected)/24,places=5)
            rgb=subprocess.check_output(["ffmpeg","-v","error","-threads","1","-i",str(target),
                                         "-vf","crop=4:4:0:0,scale=1:1","-threads","1","-f","rawvideo","-pix_fmt","rgb24","-"])
            self.assertEqual([max(range(3),key=lambda c: rgb[i+c]) for i in range(0,len(rgb),3)],list(range(len(expected))))
            with self.assertRaises(FileExistsError): core.preview(r,target)
        (folder/"shot_0001.png").write_bytes(b"changed since scan")
        with self.assertRaises(RuntimeError): core.preview(r,self.b/"stale.mp4")
        r=core.scan(folder,self.p,1,4,settle_seconds=0)
        with self.assertRaises(ValueError): core.preview(r,self.b/"noprefix.mp4")

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg needed for count verification")
    def test_short_but_well_formed_movie_is_not_published(self):
        self.frame(1); self.frame(2)
        report=core.scan(self.a,self.p,1,2)
        run=subprocess.run
        def simulate_short_encode(cmd,*args,**kwargs):
            cmd=list(cmd)
            if "-movflags" in cmd:
                cmd[cmd.index("-frames:v")+1]="1"
            return run(cmd,*args,**kwargs)
        with patch("subprocess.run",simulate_short_encode), self.assertRaisesRegex(RuntimeError,"decoded 1 frames"):
            core.preview(report,self.b/"bad.mp4")
        self.assertEqual(list(self.b.iterdir()),[])

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg needed for count verification")
    def test_ffmpeg_only_count_fallback(self):
        self.frame(1)
        report=core.scan(self.a,self.p,1,1)
        movie=self.b/"valid.mp4"
        core.preview(report,movie)
        # Simulate a standalone ffmpeg on PATH without any ffprobe.
        wrapper=self.b/("ffmpeg.exe" if os.name=="nt" else "ffmpeg")
        if os.name=="nt":
            self.skipTest("Copying FFmpeg alone may omit its DLLs on Windows")
        wrapper.write_text('#!/bin/sh\nexec "'+shutil.which("ffmpeg")+'" "$@"\n')
        wrapper.chmod(0o755)
        with patch("shutil.which",return_value=None):
            self.assertEqual(core._verify_movie(movie,str(wrapper),1),"ffmpeg full decode count")

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required for EXR sample")
    def test_exr_and_unsupported_variant(self):
        a=self.frame(1); b=self.a/"shot_0001.exr"
        subprocess.run(["ffmpeg","-v","error","-threads","1","-i",str(a),
                        "-c:v","exr","-pix_fmt","gbrpf32le","-threads","1",str(b)],check=True)
        self.assertEqual(core.inspect_frame(b,settle_seconds=0)["status"],"valid")
        raw=b.read_bytes()
        b.write_bytes(raw[:4]+(0x1002).to_bytes(4,"little")+raw[8:])
        self.assertEqual(core.inspect_frame(b,settle_seconds=0)["status"],"unverified")


if __name__ == "__main__":
    unittest.main()
