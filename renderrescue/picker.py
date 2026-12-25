"""Native Windows picker for embedded CPython (which does not ship Tk)."""

import os
from pathlib import Path
import subprocess

_DIALOGS = {
    "folder": ("FolderBrowserDialog", "SelectedPath"),
    "blend": ("OpenFileDialog", "FileName"),
    "output": ("SaveFileDialog", "FileName"),
}


def windows_picker(kind):
    dialog, field = _DIALOGS[kind]
    # Only fixed constants appear in the script. User paths are returned on
    # stdout and never become PowerShell input. No policy changes or elevation.
    code = (
        """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Windows.Forms
$d = New-Object System.Windows.Forms.%s
"""
        % dialog
    )
    if kind == "blend":
        code += "$d.Filter = 'Blender (*.blend)|*.blend'\n"
    if kind == "output":
        code += "$d.Filter = 'MP4 (*.mp4)|*.mp4'\n$d.DefaultExt = 'mp4'\n"
    code += "if ($d.ShowDialog() -eq 'OK') { [Console]::Write($d.%s) }" % field
    exe = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    result = subprocess.run(
        [str(exe), "-NoLogo", "-NoProfile", "-STA", "-Command", code],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=180,
    )
    if result.returncode:
        raise ValueError("Paste an absolute path. 文件选择器不可用，请粘贴完整路径。")
    return result.stdout.decode("utf-8-sig")
