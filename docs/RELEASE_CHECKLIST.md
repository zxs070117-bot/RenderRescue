# GitHub 发布方案 / Release gates

**v0.2.0rc3**　公开测试版。发布前核对下面的检查项，未完成的实机验证应明确列出。正式稳定版单独打标签。

1. **复查发布物**　核对 SHA256SUMS、ZIP 成员、MIT 权属、示例素材和随包许可证。解压源码后将根目录内容放在仓库根，包含隐藏的 .github。不要提交安装包、虚拟环境、私人路径、真实用户工程、令牌或任务日志。
2. **本地复验**　安装源码后开启 RENDERRESCUE_E2E=1，执行 `python -m unittest discover -s tests -v`。另跑 `python tests/run_ui_smoke.py` 和 `python tests/browser_flow.py full`。复核同一工程原始帧与 .blend 的哈希。记录版本和跳过项。
3. **Windows 11 x64 实测**　在含空格和中文的本地 NTFS 目录完整解压。无系统 Python 时启动便携包，验证文件夹选择、中文项目、关闭重开、目标冲突、普通用户安装、再次安装拒绝覆盖和卸载。保留 SmartScreen，记录签名状态。用 `runtime\python.exe -I -X utf8 -m renderrescue doctor examples\demo_project\recovery_demo.blend` 检查依赖。在外部 FFmpeg 可用及不可用时分别测试。测试保留空间高于可用空间时安全拒绝。
4. **NVIDIA 实测**　在解压目录中依次运行 `runtime\python.exe -I -X utf8 device_check.py CPU`、`runtime\python.exe -I -X utf8 device_check.py CUDA`、`runtime\python.exe -I -X utf8 device_check.py OPTIX`。每次要求 decoded=2 且 preserved=2。记录显卡、驱动、Blender 版本和实际 GPU 活动。设备枚举不代表硬件实际工作。再在实际长镜头副本中验证停止、重启和同帧画面对照。失败不得标为通过。
5. **检查 CI**　查看 Windows、Linux、macOS Python 矩阵、Linux Blender 集成与 Windows 离线包检查结果。检查 Issue 模板、漏洞报告渠道和权限。核对最终提交与测试证据。
6. **发布候选版**　建议仓库名 RenderRescue。说明采用 “Inspect and recover interrupted Blender image sequences locally. Keep originals, merge frames and export previews.” 主题可选 blender、rendering、image-sequence、ffmpeg、animation、python。按 RELEASE_DRAFT.md 写预发布说明，挂源码、系统包、Wheel、校验清单与测试报告。正式版需完成上述硬件和平台门槛，修复阻断问题后重新构建验证。新版本重新生成校验值，保留旧版本记录。
7. **发布后**　优先处理数据完整性、安装失败和设备误判。若发现覆盖风险，立即暂停推荐该版本、保留复现记录、发布告警与修订版本。分享时用可复现的十二帧示例，避免夸大兼容性或承诺 Star 数。

### RC3 追加检查

- 选示例帧文件夹，读取可信示例工程，确认前保持原值，确认后核对 1–12、320×180 和 12 fps。更换文件夹应清空工程与导入的设置。

- 从 Windows 普通用户账户运行 Check_RenderRescue.cmd。要求临时目录的读写、复制、组装、HTML 和回环页面均通过。
- 分别用两个实体盘和同一卷不同目录测试换盘。确认同卷提示、容量不足拒绝、复制中断后续传、目标同名异内容拒绝、源文件哈希不变。
- 断网打开导出的 HTML，检查语言切换、缩略图授权和路径隐私。对组装目录运行 verify，替换一张同尺寸图片后应返回 3。

## English maintainer summary

Review MIT rights, package checksums, samples and third-party licenses. Run the full opt-in suite, browser tests and CI. Require native Windows install, picker, paths, collision and uninstall checks. Test CPU, CUDA and OptiX separately with the included device_check script and observe real device activity. Record exact OS, driver and Blender versions. Use a prerelease tag and the supplied notes after approval. Rebuild and retest for a stable tag. Suspend affected downloads if a data-safety issue is found.

## Build from the source root

Use a clean output directory. Build the Python wheel first. Pass the resulting Wheel path and a new cache directory to the Windows builder. It fetches pinned CPython and Pillow archives if missing, verifies SHA-256 and bundles their license files. For Linux use a CPython 3.12 x86-64 build host and a compatible manylinux wheel. Test installed artifacts outside the checkout.

```sh
python -m pip wheel --no-deps . -w dist
python packaging/build_windows.py dist/renderrescue-0.2.0rc3-py3-none-any.whl cache
python -m pip download --only-binary=:all: --no-deps Pillow==13.0.0 -d linux-wheels
python packaging/build_linux.py dist/renderrescue-0.2.0rc3-py3-none-any.whl linux-wheels/pillow-13.0.0-cp312-cp312-manylinux*x86_64.whl
```

Upstream artifacts and digests are documented at [Python 3.13.17](https://www.python.org/downloads/release/python-31317/) and [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/#files). Review dependency updates and licenses on each release.
