# RenderRescue v0.2.0rc3 · Recover interrupted Blender renders

**Find the frames worth keeping before you restart Blender.** Scan an image sequence locally, fill gaps from a second machine, then review the exact frames left to render. If the drive is full, copy verified frames to another volume and continue there. If you need feedback now, export a silent MP4 of the work so far.

### What changed in RC3

The last image in our demo is frame 10. The saved shot ends at 12. **Read scene** now shows the planned range, dimensions and FPS before you scan. You can review those settings, preview the first and last filenames and catch a pattern that matches nothing. Switching folders clears imported settings.

### Choose your download

| File ending | First step |
|---|---|
| `Windows-x64.zip` | Extract everything. Run `Check_RenderRescue.cmd`, then `Start_RenderRescue.cmd`. Python and Pillow included. Unsigned. |
| `Linux-x86_64-py312.tar.gz` | Requires CPython 3.12, venv and glibc 2.28+. Extract and run `sh start.sh`. |
| `source.zip` or `.whl` | Python 3.10+ for developers and CLI users. Follow the README. |

Start with **Try the sample sequence**. For the 12-frame recovery demo, copy `examples/demo_project` and follow `docs/TUTORIAL.md`. Only open trusted projects. Stop other programs writing to the sequence before recovery. Blender and FFmpeg are separate installations.

**Tested on Linux** with Blender 4.3.2 Cycles CPU and FFmpeg 7.1.6. The final Linux suite passed 91/91 tests, including a forced Blender interruption. Windows CI passed the portable self-test after a file identity fix. The interactive installer, CUDA and OptiX still need hardware testing. This pre-release works on numbered images. It cannot resume a partial MP4 or restore unsaved samples.

## 中文说明

**目录里最后一张是第 10 帧，工程却计划渲到第 12 帧。** RC3 可以在扫描前读取可信工程保存的帧段、分辨率和帧率，等你确认后填入。首尾文件名直接显示，整段都匹配不到时会提醒你检查模板。换目录后会清除导入的设置。

磁盘满了，可以把完整帧复制到新盘，途中断开也能重新核对后续传。两台电脑各渲了一部分，可以先合并再补渲。想先发预览，可以选择导出连续片段、跳过缺口，或重复上一帧保持时长。预览没有音轨。

**Windows 用户**下载 `Windows-x64.zip` 结尾的文件，全部解压，先双击 `Check_RenderRescue.cmd` 自检，再启动 `Start_RenderRescue.cmd`。Linux 用户按上表选择。打开示例帧序列即可体验扫描。补渲需另装 Blender，导出 MP4 需带 libx264 的 FFmpeg。第一次请使用副本，操作前停止其他写入。

**候选版验证范围**涵盖 Linux CPU 全部 91 项测试，包括强制中断 Blender 后恢复。已修复 Windows 文件变化误判，便携包通过 Windows CI 自检。安装包未签名，交互安装及 NVIDIA 显卡仍待实机验证。只能恢复图片序列，不能续写中断的 MP4 或找回单帧未保存的采样。

### Help test RC3 · 欢迎反馈

If you test on Windows or NVIDIA hardware, please open an issue with your OS, Blender version, device, frame format, expected result and what happened. Remove personal paths and private images first.

欢迎反馈 Windows 安装和显卡使用情况。请写明系统、Blender 版本、渲染设备、图片格式、预期结果和实际现象。提交前请隐去私人路径、令牌和未公开画面。
