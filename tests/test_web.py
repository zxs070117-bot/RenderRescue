"""Loopback dashboard contract and harmless access-boundary checks."""
import contextlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

from renderrescue.web import _params, make_server


class WebContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=make_server()
        cls.port=cls.server.server_port
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(5)
        cls.server.server_close()
    def req(self,method,path,obj=None,headers=None):
        h={"Origin":f"http://127.0.0.1:{self.port}","X-RR-Token":self.server.state.token,
           "Content-Type":"application/json"}
        h.update(headers or {})
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            conn.request(method,path,body=json.dumps(obj) if obj is not None else None,headers=h)
            resp=conn.getresponse()
            return resp.status,resp.read()
        finally:conn.close()
    def test_static_assets(self):
        for name in ["/","/app.css","/app.js"]:
            self.assertEqual(self.req("GET",name)[0],200)
        body=self.req("GET","/")[1]
        self.assertIn(b"Sequence desk",body)
        self.assertNotIn(self.server.state.token.encode(),body)
    def test_loopback_host_and_session(self):
        self.assertEqual(self.req("GET","/",headers={"Host":"example.invalid"})[0],403)
        for bad in [{"X-RR-Token":""},{"Origin":"https://example.invalid"}]:
            self.assertEqual(self.req("POST","/api/scan",{},bad)[0],403)
        self.assertEqual(self.req("POST","/api/scan",{},{"Content-Type":"text/plain"})[0],415)
        self.assertEqual(self.req("OPTIONS","/api/scan")[0],403)
    def test_demo_scan_thumbnail_and_report_replacement(self):
        code,data=self.req("POST","/api/demo",{})
        self.assertEqual(code,200,data)
        pkg=json.loads(data);r=pkg["report"]
        self.assertEqual((r["counts"]["valid"],r["counts"]["missing"],r["counts"]["corrupt"]),(64,6,2))
        self.assertEqual(r["estimates"]["remaining_seconds"],96)
        code,data=self.req("POST","/api/thumbnail",{"id":pkg["report_id"],"number":1})
        self.assertEqual(code,200,data[:150]); self.assertTrue(json.loads(data)["image"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(self.req("POST","/api/thumbnail",{"id":pkg["report_id"],"number":19})[0],400)
        self.req("POST","/api/demo",{})
        self.assertEqual(self.req("POST","/api/thumbnail",{"id":pkg["report_id"],"number":1})[0],400)
    def test_readonly_merge_check_and_dry_run_command(self):
        r=json.loads(self.req("POST","/api/demo",{})[1])
        with tempfile.TemporaryDirectory() as path:
            donor=Path(path)
            src=Path(r["report"]["folder"])/"mesa_0001.png"
            (donor/"mesa_0019.png").write_bytes(src.read_bytes())
            code,data=self.req("POST","/api/merge",{"id":r["report_id"],"source":str(donor)})
            self.assertEqual(code,200,data)
            result=json.loads(data);self.assertIn(19,result["result"]["would_copy"])
            self.assertFalse((src.parent/"mesa_0019.png").exists())
            self.assertEqual(self.req("POST","/api/apply",{"id":r["report_id"],"nonce":result["nonce"],"confirmed":False})[0],400)
            self.assertEqual(self.req("POST","/api/apply",{"id":r["report_id"],"nonce":"wrong","confirmed":True})[0],400)
            code,b=self.req("POST","/api/apply",{"id":r["report_id"],"nonce":result["nonce"],"confirmed":True})
            self.assertEqual(code,200,b)
            job_id=json.loads(b)["job_id"]
            for _ in range(100):
                code,run=self.req("POST","/api/status",{"job_id":job_id});self.assertEqual(code,200,run)
                job=json.loads(run)
                if job["state"]!="running":break
                import time;time.sleep(.03)
            self.assertEqual(job["state"],"complete",job)
            self.assertEqual(job["outcome"]["copied"],[19]);self.assertTrue((src.parent/"mesa_0019.png").is_file())
            (src.parent/"mesa_0019.png").unlink()
            r=json.loads(self.req("POST","/api/demo",{})[1])
            project=donor/"sample scene.blend";project.touch()
            from unittest.mock import patch
            meta=dict(scene="Scene",width=448,height=210,supported=True,file_format="PNG",
                      frame_step=2,frame_start=1,frame_end=72,engine="CYCLES")
            with patch("renderrescue.recovery.inspect_project", return_value=meta), patch("renderrescue.web.shutil.which", return_value="blender"):
                code,data=self.req("POST","/api/plan",{"id":r["report_id"],"project":str(project)})
            self.assertEqual(code,200,data);self.assertEqual(json.loads(data)["targets"],[19,57,59,63])
            self.assertNotIn("--apply",json.loads(data)["command"])
    def test_range_and_path_validation(self):
        with tempfile.TemporaryDirectory() as path:
            base=dict(folder=path,pattern="foo_####.png",start=1,end=2)
            self.assertEqual(_params({**base,"start":-3})["start"],-3)
            for diff in (dict(start=4),dict(end=999999),dict(start=float("nan")),dict(width=10),dict(folder="relative"),dict(start=True)):
                with self.subTest(diff=diff),self.assertRaises(ValueError):
                    _params({**base,**diff})


if __name__=="__main__":unittest.main()
