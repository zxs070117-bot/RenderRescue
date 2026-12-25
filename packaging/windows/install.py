"""Optional per-user Windows install. Refuse all existing targets."""

import os
from pathlib import Path
import shutil
import sys

if sys.platform != "win32":
    raise SystemExit("Windows x64 only")
root = Path(__file__).resolve().parent
name = "RenderRescue-0.2.0rc3"
target = Path(os.environ["LOCALAPPDATA"]) / "Programs" / name
menu = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
shortcut = menu / (name + ".cmd")
if os.path.lexists(shortcut) or os.path.lexists(target):
    raise SystemExit(f"Already present. Check {shortcut} and {target}")
target.mkdir(parents=True)
for item in (
    "runtime",
    "Start_RenderRescue.cmd",
    "Check_RenderRescue.cmd",
    "selftest.py",
    "README.md",
    "README.zh-CN.md",
    "LICENSE",
    "examples",
    "docs",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "device_check.py",
    "START.txt",
):
    src = root / item
    if src.is_dir():
        shutil.copytree(src, target / item)
    else:
        shutil.copyfile(src, target / item)
menu.mkdir(parents=True, exist_ok=True)
with shortcut.open("x", encoding="ascii", newline="\r\n") as f:
    f.write(f'@echo off\n"%LOCALAPPDATA%\\Programs\\{name}\\Start_RenderRescue.cmd"\n')
print(f"Installed in {target}\nStart menu entry: {shortcut}")
