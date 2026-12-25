# RenderRescue 0.2.0rc3 · 测试与发布判定 / Validation

2026-12-25 · Linux x86-64 · Python 3.12.16 · Pillow 13.0.0 · Blender 4.3.2 Cycles CPU · FFmpeg / FFprobe 7.1.6 · Chromium 141.0.7390.0

**结论**　已形成可供公开测试的候选包。Linux 完成真实补渲、合并、独立组装、预览、界面与离线安装验证。Windows 和 NVIDIA 成功渲染尚无实机证据，不建议标记为稳定版。本记录为发布前本地测试结果。

## Public RC3 · Windows correction

The first hosted Windows run exposed a false file-change warning when comparing path and handle metadata. The public build checks identity using equivalent descriptors while retaining path checks. Use the GitHub release assets in place of earlier private builds with the same version.

- [Linux Blender](https://github.com/zxs070117-bot/RenderRescue/actions/runs/51772598659/job/160053307901) passed all 91 tests. Local Linux also passed 91/91 in 76.359 s. See [log](evidence/linux-rc3-public.txt).
- [Windows Python 3.13](https://github.com/zxs070117-bot/RenderRescue/actions/runs/51772598659/job/160053308296) passed 76, skipped 15. [Windows portable](https://github.com/zxs070117-bot/RenderRescue/actions/runs/51772598659/job/160053308399) passed offline self-test including transfer, verification, original preservation and local UI assets. No interactive installer or GPU test implied.

公开包修复了 Windows 文件状态误判。请以 GitHub Release 的文件及对应校验值为准。以下为修复前的本地记录。

## RC3 验收结论

- Linux 两轮均为 **90/90，通过且无跳过**，分别用时 80.572 秒与 75.938 秒。新增 5 项覆盖输入、可执行文件、任务互斥、元数据范围和真实工程读取。包含原 85 项。首轮后修改了切换文件夹的前端清理逻辑，再做全量回归。
- Chromium 本机服务测试在 1340×1000 及 390×844 视口检查了读取面板。示例最大现有编号为 10，读取保存的工程得到 1–12、320×180、12 fps。确认前结束帧仍为默认 250。确认后核对模板展开、项目和实际帧段。完成供体合并、CPU 补渲、组装、12/12 复核、预览和换盘。切换目录后检查工程、尺寸清空和 FPS 恢复默认值。
- 独立 jsdom 流程和断网移动视口报告通过。GIF 来自 Chromium 实际操作截图，裁切、添加说明并调整停留时间。界面演示中每帧 12 秒是手填估计。设备选择框和 Windows 启动未在原生系统验证。
- 代码检查中未发现 Ruff E9/F63/F7/F82 问题。扩展规则仍报告导入顺序、字典写法、异常处理等建议。未将风格检查计为通过的测试。
- Both Linux runs passed all 90 tests. The browser read saved Blender settings, confirmed them before scanning, then exercised preview, merge, CPU recovery, assembly, verification and transfer. Windows and NVIDIA remain unverified.

## RC2 验收结论

- **85 项通过，0 跳过**。Linux 全量用时 74.826 秒。此数量包含已有的 60 项测试。浏览器、安装包和专项模拟单独记录，不叠加计数。
- 两个 Linux 文件系统间完成真实复制和断点重试。目标为 /dev/shm 内存文件系统，设备标识 39 → 38。先复制 3 张再中断，重试保留 3 张、复制 4 张。合并第 8 帧，Blender CPU 补齐 4、7、11、12，最终 12 张全部可解码，源目录文件哈希未变化。未使用两块实体硬盘。
- 另用 1,584 个槽位的合成图测试 533 张完整帧，复制 384 张后主动停止，重试只传 149 张。原件哈希一致，目标保留 1,051 个缺口。图片仅 64×36，不是 4K 性能测试。
- 工作台 Chromium 验证了报告下载、复核 12/12、换盘复制 11 帧、切到新目录并准确列出缺失第 4 帧。离线 HTML 在 Chromium 390×844 模拟触控环境断网打开，切换第 4、7 帧和语言正常。未测试实体 Android 或 iPhone。
- 用同尺寸可解码图片替换组装后的文件，复核程序检出摘要不匹配。删除文件会报告缺失。校验只覆盖可信清单中的文件，不验证镜头内容和清单真伪。
- Windows 安装包仅完成结构与依赖检查。Linux 中的 Wine 兼容层启动失败，未执行 Windows 自检命令，不能认定为 Windows 可用性证据。自检 Python 逻辑在 Linux 通过。CUDA 和 OptiX 仍只验证不可用时的处理。

## 各轮复验记录

| 轮次 | 环境与范围 | 实际结果 |
|---|---|---|
| Alpha 默认基线 | 源码与原 Wheel 的 renderrescue 包逐文件比较，默认 unittest | 包内容相符。发现 44 项，通过 43，跳过 1 项需显式开启的完整流程测试，31.933 秒 |
| 第一轮 | 打开 RENDERRESCUE_E2E，原有回归 | 44/44，55.031 秒 |
| 第二轮 | 新增强制终止、独立组装、缓存和保留时长等用例 | 58/58，61.871 秒 |
| 第三轮 | 新增写满时复制失败退出码、预检后供体变化 | **60/60，0 跳过，68.497 秒** |
| RC2 首轮 | 增加换盘、校验、报告及跨文件系统恢复 | 83/83，80.159 秒 |
| RC2 最终 | 增加 Windows 安装目录选择及设备名测试 | 85/85，74.826 秒 |
| 独立浏览器 | Chromium 无头模式，1340×1000 桌面，390×844 窄屏 | 英文示例、中文切换、环境检测、模板识别、跳转坏帧、保留时长预览、合并、CPU 补渲、组装、英文最终预览。截图检查点无横向溢出或页面脚本异常。窄屏仅测试示例 |
| DOM 交互 | Node 与 jsdom，真实本地 API | 通过。监控时钟加速，选择框返回值模拟，不含原生系统对话框 |
| 安装后复验 | 全新含中文和空格的目录，Linux 离线包，独立 venv | 无网络索引安装成功。环境检查、识别、扫描、提前导出、真实 CPU 补渲、组装、复扫、导出、HTTP 页面和脚本样式加载成功 |
| Windows x64 | 按官方 SHA-256 核验嵌入式 Python 3.13.17 及 Pillow 13.0.0，打包、ZIP 校验及文件清点 | 仅静态检查。未在 Windows 执行，未签名 |
| NVIDIA | 真实 Blender 设备探测 | CPU 可选。CUDA 未发现设备。此 Blender 构建没有 OptiX 枚举。拒绝错误选择通过，未验证 GPU 成功路径 |

## 恢复证据

- 独立故障试验在第 2 帧开始事件到达时直接 kill 真实 Blender 子进程。第 1 帧已发布且 SHA-256 不变。第 2 帧未发布。重启后只补第 2、3 帧。另测主动中断、损坏原件留存、独立常规动画渲染像素对照。
- 十二帧示例初始 7 张完整、1 张人为损坏、4 张人为缺失。合并获得 8，再补 4、7、11、12。第 4 帧的原件未替换。新副本 12/12 可解码。原有工程和图片哈希由端到端测试核对。
- Linux 安装包独立试验未借用供体，直接补了 5 帧。逐个复核 12 个新副本的 SHA-256，随包示例原有的 11 个文件逐字节不变。提前导出与最终视频均经 FFprobe 计数，H.264、320×180、12 fps、12 帧。提前版含重复帧。另测 23.976 fps、奇数边长、多处空洞、短视频拒绝发布和不覆盖既有视频。
- 模拟磁盘测试只替换剩余字节测量，或注入 ENOSPC。没有真的填满硬盘。低空间中断时保留先前已完成的帧。另测并发目标冲突、损坏、尺寸混杂、权限与读写异常、空文件、活动文件、链接、提交令牌过期和来源变化。
- 单次微基准使用 40 张纯色 1920×1080 PNG。首次 0.9246 秒，未变化的监控刷新 0.0010 秒，改坏一张后 0.0306 秒，命中 39 张缓存且检出坏帧。另测 1,584 个小图槽位，533 张正常、1 张损坏、1,050 张缺失。每帧手动填写 12 秒时，估计余时 12,612 秒。两组都不代表实际生产速度。
- 本轮修复了示例分辨率和保护期泄漏、来源帧变化、磁盘写满仍可能返回成功、坏帧重组需手工操作等问题。仍需真实长镜头、网络文件系统、Blender 其他版本、系统原生选择框和显卡回归。时长与容量是估计。任务非分布式锁，不保证外部程序同时写入时的一致性。

## Reproduce

Install from source, use a separate copy and keep Blender, FFmpeg, FFprobe and Node available. Run the commands from the source root. On PowerShell set `$env:RENDERRESCUE_E2E = "1"` before unittest. Browser and DOM harnesses require extra development dependencies described in docs/UI_TEST.md.

```sh
python -m pip install .
RENDERRESCUE_E2E=1 python -m unittest discover -s tests -v
python -m renderrescue doctor examples/demo_project/recovery_demo.blend --json
python tests/device_check.py CPU
python examples/benchmark_resume.py
python tests/mobile_report_flow.py
python examples/benchmark_watch.py
python examples/benchmark_scan.py
python tests/run_ui_smoke.py
python tests/browser_flow.py full
```

The RC2 opt-in Linux suite passed all 85 tests without skips. Transfer was interrupted and resumed across two Linux filesystems, including a memory-backed target. Offline HTML was checked in a simulated mobile Chromium viewport. Real Blender child termination, CPU recovery, original hash preservation, donor conflict handling, alternate assembly, MP4 decoding, a separate desktop Chromium flow and an offline Linux installation were exercised. Free-space faults were simulated. The Windows archive was assembled and inspected only. No Windows, macOS, NVIDIA success or remote GitHub Actions run is claimed. The release gate remains open.

Raw test records are included in the source archive under docs/evidence. Only disposable demo paths appear in the browser log.
