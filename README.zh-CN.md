# RenderRescue · Blender 渲染救援台

**渲到第 533 帧，Blender 突然退出。重开以后，该从哪一帧接着渲？**

先扫一遍已经保存的图片。RenderRescue 会逐帧检查图片能否解码、尺寸是否符合预期，列出中间的缺口、损坏的文件和末尾没渲完的部分。你核对帧号后再启动补渲。已有文件全部保留，坏帧的替代件另存。

[下载 RC3](https://github.com/zxs070117-bot/RenderRescue/releases/tag/v0.2.0rc3) · [English](README.md) · [Windows 快速开始](#在-windows-上开始) · [12 帧跟练](docs/TUTORIAL.md) · [安全说明](SECURITY.md) · [实测记录](docs/VALIDATION.md) · [MIT](LICENSE)

**0.2.0rc3 候选版** · 本地工作台与命令行 · 已测 Linux CPU · Windows x64 已通过 CI 自检 · NVIDIA 待实机验证

![真实示例，保留 7 帧，借用 1 帧，补渲 4 帧，得到 12 帧完整副本](docs/RenderRescue-demo-zh.gif)

**交付 12 帧，只重渲了 4 帧。** 这次演示保留了 7 张完整图片，从另一台电脑的目录补入第 8 帧，再用 Blender 渲染第 4、7、11、12 帧。原目录里损坏的第 4 帧仍在，新目录里的 12 张图片全部通过校验。

**第一次试用不用装 Blender。** 点击「打开示例帧序列」可以练习扫描 72 张合成示例帧。要复现上图，请使用[随包的 12 帧 Blender 工程](docs/TUTORIAL.md)，其中的缺帧和损坏由测试人为设置。[工作台大图](docs/dashboard-zh.png) · [逐帧对比](docs/demo-recovery.png) · [同类项目调研](docs/DESIGN.md)

| 遇到的情况 | 推荐操作 |
|---|---|
| Blender 半夜中断 | 选帧文件夹 → 识别文件名模板 → 核对计划帧段 → 扫描 |
| 忘了原定结束帧 | 扫描前选择可信的 .blend → 读取场景 → 核对后填入帧段、尺寸和帧率 |
| C 盘满了 | 停止写入 → 换盘续渲 → 复制完整帧 → 扫描新目录 |
| 两台电脑各渲了一部分 | 合并序列 → 核对待复制帧和冲突 → 只填空位 |
| 想先看成片 | 视频预览 → 选择连续片段、跳过缺口或重复上一帧 |
| 既有缺帧又有坏帧 | 断点续渲 → 检查并生成计划 → 核对后确认 → 重扫并组装序列 |

> 适用于编号图片序列。无法直接续写中断的 MP4，也不能找回单帧尚未保存的采样。建议先渲染为 PNG 等图片序列。

## 在 Windows 上开始

在 GitHub 的 **Releases** 中找到 RC3，展开 **Assets**，选择文件名以 `Windows-x64.zip` 结尾的压缩包。扫描 PNG 无需安装 Blender 或 FFmpeg，图片留在本机。源码包需要另外准备 Python。


**Windows x64 离线包**　先完整解压，再双击 `Start_RenderRescue.cmd`。已内置 Python 和 Pillow。需要安装到当前用户时可运行 `Install.cmd`，卸载方法见 `START.txt`。此包尚未签名。补渲需另装 Blender，导出视频需安装带 libx264 的 FFmpeg 并加入 PATH。

**Linux 离线包**　适配 x86-64、glibc 2.28+、CPython 3.12 和 venv。解压后运行 `sh start.sh doctor` 检查环境，运行 `sh start.sh` 打开界面。

**源码包**　请先安装 Python 3.10 或以上版本，解压整个项目，双击 `Start_RenderRescue.cmd`。启动器会先询问是否创建
项目专用 Python 环境、安装依赖。不捆绑 Blender 和 FFmpeg，也不会自动渲染。

**手动方式：**先安装 Python 3.10 或以上版本。把本项目解压到一个普通文件夹，在该文件夹打开
PowerShell，然后运行（不用更改 PowerShell 的执行策略）：

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m renderrescue gui
```

浏览器会打开本机专属页面。可先点「打开示例帧序列」，看一眼帧检查台。安装 Blender 后，
在「断点续渲」中选择可信的原工程，点「检查并生成计划」，页面会读取工程设置并列出具体
待补帧号。确认已停止其他写入程序，勾选确认项，再执行补渲；合并序列也一样要先核对、
再正式执行。任务会显示进度，可以停止补渲，当前未提交的帧可能需要重算。
任务结束或停止后，重新扫描就能更新状态。也可主动勾选「监控目录 · 每 30 秒」，只读定期检查帧、空间和预计时间；在预检或任务执行期间暂停，不会自动开始补渲。使用时保留命令行窗口，任务结束后按 **Ctrl+C**
退出。下文的
`renderrescue` 是终端命令；如果没激活虚拟环境，可直接写成
`.\.venv\Scripts\python.exe -m renderrescue`。

| 我要做什么 | 需要什么 |
|---|---|
| 检查 PNG、JPEG 或单页 TIFF | Python、Pillow（随项目安装） |
| 做 MP4 预览；解码受支持的 EXR | 本机安装 FFmpeg；检查 EXR 时要能在 PATH 中找到 `ffmpeg` |
| 读取工程设置或补渲 | 本机安装 Blender，用 PATH 或 `--blender "完整路径"` 指定 |

## 渲到一半，C 盘满了怎么办？

1. 停止向原目录写入的渲染程序，扫描原帧，核对模板和完整帧段。
2. 点「换盘续渲」，选择其他盘已有的空目录。核对复制容量、预计补渲容量和预留空间。确认后只复制完整帧。原文件不会自动清理。
3. 复制途中再次停止，用相同来源、模板、范围和目标重新预检。程序会逐字节比对已传文件，遇到冲突就停止。
4. 点「扫描新目录并准备续渲」，确认缺口和工程后再开始补渲。原来的坏帧留在旧盘，新盘直接补齐空位。

**在手机上看结果**　工作台可以导出独立 HTML。默认省略目录、文件名、错误日志和图像。可勾选嵌入最多 24 张缩略图，注意检查画面隐私。[离线交互示例](docs/RenderRescue-Review.html) 需下载后在浏览器中打开。

```powershell
renderrescue transfer "C:\frames" "E:\shot" -p "shot_####.png" --start 1 --end 240
renderrescue verify "E:\assembled"
renderrescue report "C:\frames" review.html -p "shot_####.png" --start 1 --end 240 --compare "E:\assembled" --thumbnails --lang zh
```

换盘默认预演，核对后加 `--apply`。组装完成可用 `verify` 复核，能识别被其他可正常打开的图片替换的帧。Windows 包新增 `Check_RenderRescue.cmd`，在临时目录运行程序自检。

## 先用内置小样验证，不必动自己的工程

选 `examples/demo_project/frames`，文件名填 `shot_####.png`，范围 **1～12**，
分辨率 320 × 180，12 帧/秒。预期会看到 **7 帧有效、1 帧损坏（第 4 帧）、4 帧缺失
（7、8、11、12）**。若刚解压显示写入中，等几秒后重扫。工程文件为
`examples/demo_project/recovery_demo.blend`，另一台机器的模拟结果放在同级的
`from_other_machine`。扫描和预演不会改写原图；如果想实际补渲或合并，先把整个
`demo_project` 复制一份再试，保留原小样便于复现。工程生成脚本也包含在
[`examples/create_demo_blend.py`](examples/create_demo_blend.py)。

## 第一次使用：先检查，不要急着补渲

**先停下所有还在往该目录写帧的渲染进程。** 假设文件名是 `shot_0001.png`
到 `shot_0240.png`，目录为 `D:\shortfilm\frames`：

```powershell
renderrescue scan "D:\shortfilm\frames" --pattern "shot_####.png" --start 1 --end 240 --size 1920x1080
renderrescue inspect "D:\shortfilm\scene.blend"
renderrescue recover "D:\shortfilm\scene.blend" "D:\shortfilm\frames" --pattern "shot_####.png" --start 1 --end 240 --reserve-mib 512
```

第三条命令也只是**预演**。核对项目、场景、输出尺寸和待补帧号无误，再在同一条命令
末尾加 `--apply`。没有前缀的 `0001.png` 对应 `--pattern "####.png"`。
多场景工程可加 `--scene "场景名称"`。其他格式请保留真实文件扩展名。

**为什么补渲成功后，原目录有时还显示坏帧？** 旧文件不会被直接替换。对原本不存在的帧，
工具会把确认有效的新帧装入空位；对已存在的坏帧，另存修复副本并给出位置。停掉所有
写入程序、比较好坏版本并备份后，你可以自行替换。这条边界是有意设计的。

**怎样拿到完整序列？** 补渲后点击「重扫并组装序列」，核对替代帧目录，选择一个已有的保存位置。软件优先保留完整原帧，只用替代帧补齐缺口。确认后新建独立子目录，逐帧复制、解码并比对 SHA-256。全部成功才生成 `verified.json`。组装默认额外预留 512 MiB。若要求原目录连新增文件也没有，请一开始就在副本上操作。

```powershell
renderrescue doctor
renderrescue detect frames
renderrescue assemble frames "frames/renderrescue-job-EXAMPLE/alternates" exports --pattern "shot_####.png" --start 1 --end 240
```

把 EXAMPLE 换成实际任务编号，预检通过后追加 `--apply`。组装一次读取一个替代帧文件夹。需保证镜头、相机、采样和色彩设置一致。

预览默认遇到缺口停止。加 `--skip-gaps` 会缩短时长。加 `--hold-gaps` 则重复上一帧保持时长，要求第一帧完整，仅影响预览视频。

## 六种状态是什么意思

- **有效 / valid**：文件名精确匹配，能解码出像素，尺寸符合要求。它不能证明场景、相机或画面内容正确。
- **缺失 / missing**：这个名字的文件不存在，可列入补渲。
- **损坏 / corrupt**：发现确凿的结构或解码错误，可补渲，但保留原件。
- **可能正在写 / busy**：最近刚改动，或在检查期间发生变化。不补渲，稍候重查。
- **尺寸不符 / mismatch**：能打开，但分辨率不对。先确认画面设置，不自动替换。
- **无法确认 / unverified**：格式不支持、权限不足或证据不够。不简单当成坏帧处理。

扫描默认把最近 3 秒内改动的文件当作写入中；这不是完整的进程锁。建议明确给
`--size`。没给时按可解码帧中的绝对多数确定基准，尺寸混杂且没有多数时不武断判断。

## 只导出已经完成的部分

```powershell
renderrescue preview "D:\shortfilm\frames" "D:\shortfilm\片段预览.mp4" --pattern "shot_####.png" --start 1 --end 240 --fps 24
```

默认只收录**从起始帧开始的连续有效区间**。如果第 101 帧缺失，默认只导出第 1～100 帧。
想看第 102 帧后的一段，可把起始帧改成 102。想忽略断点拼起来看，才加 `--skip-gaps`；
这种预览会缩短时间，不能据此对音频。不会覆盖同名 MP4。预览不带声音，不作为调色母版。

## 合并两台电脑的帧

```powershell
renderrescue merge "E:\从另一台电脑拷来的帧" "D:\shortfilm\frames" --pattern "shot_####.png" --start 1 --end 240 --size 1920x1080
```

第一项是来源，第二项是接收文件夹。确认预演后加 `--apply`，只往空缺位置放入已验证的
好帧。同名文件冲突时不覆盖。分辨率相同不代表来自同一场景，请自行确认 .blend、素材和渲染参数一致。
这不是联网同步，来源可以是已经复制到本机的另一个文件夹。

## 预估耗时和磁盘

你实测是 12 秒一帧，可在 `scan` 末尾加 `--seconds-per-frame 12`。未提供时，只有
存在足够的连续帧文件修改时间样本才估算；复制文件或多机并行渲染时这个推断并不可靠。
空间估计用有效帧的中位文件大小乘待补帧数，**不含**暂存、预览、备份和模拟缓存，要留余量。
不确定的数据会显示未知，不伪造进度。

补渲时还可加 `--reserve-mib 512`，程序在启动和每帧边界检查输出盘剩余空间，发现不足
512 MiB 就停止。网页端默认预留 512 MiB，命令行默认 0（关闭检查）。按作品规模适当调大；
单张超大图依然可能在两次检查之间占满磁盘，因此它不能代替充足的可用容量。
如果任务中途停止，已经装入的有效帧仍保留，任务目录中有结果记录，重新扫描即可继续。

## 使用边界

- 当前是 0.2 候选版，针对**单视图、单文件一帧**的图片序列。普通扫描按连续帧号进行，
  补渲遵守工程中保存的帧步长。只接收明确的帧号范围（每次最多 200,000 帧），不猜动画结尾。
- 支持常用 PNG、JPEG、单页 TIFF。单层扫描线 RGB(A)/Y EXR 依赖 FFmpeg；
  不支持多层、深度或瓦片 EXR。无法验证不等于损坏。
- 补渲不处理带额外文件输出的合成节点、多视图、裁切边框输出或第三方渲染器。
  依赖外部素材、模拟缓存、自定义脚本和插件的项目需要人工核对。仅打开你信任的工程。
- 指定 Cycles 设备可用 `--device CPU`、`CUDA` 或 `OPTIX`。默认 `PROJECT` 遵循工程选择；
  没有兼容显卡时不能承诺 GPU 加速，不同设备的结果也可能略有差异。
- 不替代 Flamenco 等渲染农场，不修复中断的 MP4，不保证断电后找回尚未落盘的数据。
  已有 [Blender Loom](https://github.com/p2or/blender-loom) 等序列工具；本项目侧重
  **崩溃后的检查、谨慎补渲、冲突不覆盖和阶段预览**，不是再做一个渲染队列。

想自己做完整验收：安装 Blender、FFmpeg 和 FFprobe 后，在源码根目录打开 PowerShell：

```powershell
$env:RENDERRESCUE_E2E = "1"
python -m unittest discover -s tests -v
```

该测试在临时副本里走完预演、合并、真实 CPU 补渲、保留损坏原件、生成全新完整目录并解码预览的流程，
不会改内置样例。GPU 性能、不同版本的 Blender 及外部缓存场景仍应在你的机器上验证。

命令支持 `--help`；非 GUI 子命令可加 `--json`。需要自动检查时，用
`scan --check`：全有效返回 0，有待处理帧返回 3。开源许可证见 [LICENSE](LICENSE)。
