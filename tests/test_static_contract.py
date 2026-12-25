"""No-browser front-end wiring smoke checks, supplementary to UI API tests."""
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ASSETS=Path(__file__).resolve().parents[1]/"renderrescue"/"static"

class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=[]
        self.labels=[]
        self.resources=[]
    def handle_starttag(self, tag, attrs):
        d=dict(attrs)
        if "id" in d:self.ids.append(d["id"])
        if tag=="label" and d.get("for"):self.labels.append(d["for"])
        if tag=="script" and d.get("src"):self.resources.append(d["src"])
        if tag=="link" and d.get("href"):self.resources.append(d["href"])

class StaticContract(unittest.TestCase):
    def test_dom_ids_and_local_resources(self):
        p=Tags()
        p.feed((ASSETS/"index.html").read_text(encoding="utf-8"))
        js=(ASSETS/"app.js").read_text(encoding="utf-8")
        # Negative lookbehind distinguishes $ by id from $$ by selector.
        refs=set(re.findall(r'(?<!\$)\$\("([^"]+)"\)',js))
        self.assertEqual(len(p.ids),len(set(p.ids)))
        self.assertFalse(refs-set(p.ids),f"Missing JS element IDs: {refs-set(p.ids)}")
        self.assertFalse(set(p.labels)-set(p.ids))
        self.assertEqual(set(p.resources),{"/app.js","/app.css"})
    @unittest.skipUnless(shutil.which("node"),"Node not installed")
    def test_javascript_syntax(self):
        subprocess.run([shutil.which("node"),"--check",str(ASSETS/"app.js")],check=True)
