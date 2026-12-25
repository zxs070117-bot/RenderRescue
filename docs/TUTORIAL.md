# Recover a shot / 从中断到交付

## 中文跟练

1. 复制完整的 `examples/demo_project` 文件夹，退出所有往副本写帧的进程。打开工作台，先点「环境检测」。检测只是查看工具能否找到。补渲还需要可用的 Blender，视频需要 FFmpeg，推荐同时有 FFprobe。
2. 选择副本里的 `frames`，点「识别文件名模板」，核对 `shot_####.png`。虽然观察到的最大编号是 10，**结束帧应填 12**。起始填 1。也可以选副本中的可信工程，点「读取场景」，核对后再点「填入帧段、尺寸和帧率」。检查首尾文件名预览。刚复制完请等待至少 3 秒，点击扫描。预期 7 张完整、4 张缺失、1 张损坏。点击「下一处异常」定位第 4 帧。
3. 先交预览时，选择全新的 MP4 文件路径并填 12 fps。默认只取 1–3，时长 0.25 秒。跳过缺口可取 7 帧，约 0.58 秒。重复上一帧可生成 1 秒等时长预览，停顿处仍需补渲。预览是无声 H.264，不能代替色彩管理母版。
4. 先合并。选 `from_other_machine`，确认来源确实是同一镜头和渲染设置，预检只有第 8 帧可复制。确认后执行。等待 3 秒再重扫。
5. 打开「断点续渲」，选副本中的 `recovery_demo.blend`。设备选 CPU，预检应包含 4、7、11、12。保存工程和外部素材必须匹配。完成后 7、11、12 进入空位，第 4 帧保存在新任务的 `alternates` 下。原目录继续报告第 4 帧损坏属于预期行为。
6. 等待保护期结束，点「重扫并组装序列」，核对替代帧目录，选择有空间的目标父目录。预检应显示 12 个文件，仅第 4 帧用替代件。确认后点击「扫描完整副本」。检查新目录的 `verified.json`，应有 12 个散列。换新文件名输出最终预览。
7. 如中途再次停止，保存任务路径。重新扫描原帧，检查哪些已安装，勿直接把 `pending` 当成完成帧。旧坏帧仍会进入计划。若已有多个修复目录，先将它们用合并功能逐个复制到空目录，人工核对冲突，再将该目录作为替代帧来源。组装只处理连续编号。
8. 原盘不足时，先在另一磁盘建空目录，将该目录作为扫描目标，原盘作为合并来源。设置准确模板、范围与尺寸；确认只复制完整帧，再在新盘补渲。原盘保留。软件不会自动清理磁盘。

## English walkthrough

1. Copy all of `examples/demo_project`. Stop other writers. Open **Check tools**. Keep the terminal open. Blender is needed to recover, FFmpeg to export.
2. Select the copied `frames` directory. **Find filename patterns** suggests `shot_####.png`. Set the planned range to **1–12**, even though the highest existing file is 10. Alternatively, select the trusted project copy, click **Read scene**, check the saved range, then click **Use range, size & FPS**. Check both suggested filenames. Wait three seconds after copying. Scan and click **Next issue**. Expect seven good frames, four gaps, and damaged frame 4.
3. Choose a fresh MP4 path at 12 fps. Prefix mode exports three frames. Skip mode exports seven. Hold mode exports twelve by repeating the last good picture at holes. Holds are editorial placeholders only.
4. Compare `from_other_machine` and confirm only frame 8. Apply, wait for the age guard and rescan. Verify shot identity manually.
5. Under **Resume render**, select the trusted copied `recovery_demo.blend`, choose CPU and inspect. Approve only 4, 7, 11, 12. The original 4 stays damaged. Its verified replacement lives under the new job's `alternates` folder.
6. After the age guard, **Rescan & assemble**. Confirm one alternate for 4 and an existing output parent. Scan the new subfolder. Look for twelve signatures in `verified.json` and export to a fresh movie path.
7. After a second stop, use a new scan to identify committed frames. Never use pending files directly. For multiple alternate folders, merge them into a fresh directory and review conflicts first. Assembly expects consecutive numbers.
8. If the output disk is full, scan an empty folder on another volume with explicit resolution and range. Merge valid files from the original into that folder, then recover there. Nothing is automatically deleted.

## Saved settings / 读取工程设置

先选帧目录，再读取可信工程。需要指定 Blender 路径或非默认场景时，展开下方「断点续渲」中的设备选项。读取只显示保存在磁盘上的工程设置，不能识别临时命令行覆盖。不会改变文件名模板、启动补渲或确认计划。步长不是 1 时，请仔细核对跳号，连续扫描会把跳过的帧列为缺失。工作台单次最多扫描 50,000 帧。

Choose the frame folder first. For a custom Blender executable or a named scene, use the options under **Resume render**. Only saved settings are available. Check any command-line overrides yourself. Reading does not change the pattern or start recovery. Non-unit steps require manual review because continuous scans show skipped numbers as gaps. The dashboard accepts up to 50,000 frames per scan.

## Troubleshooting / 常见情况

| Symptom / 现象 | Action / 处理 |
|---|---|
| All missing / 全缺失 | Check prefix, zeros, extension and directory before approval. 核对前缀、位数、后缀和目录，避免误补全片。 |
| Busy / 写入中 | Stop writers, check clocks, wait and rescan. 停止写入并检查系统时间，不要随意关闭保护期。 |
| No image for EXR / 没有缩略图 | Thumbnail availability differs from FFmpeg verification. EXR 可验证但未必能缩略预览。 |
| CUDA / OptiX unavailable | Check Blender build and drivers. Choose CPU explicitly if desired. 检查驱动和构建，手动选择 CPU 重试。 |
| Picker unavailable / 选择框打不开 | Paste an absolute local path, without quotes. 直接粘贴不带引号的完整路径。 |
| No safe publication / 目标卷不能安全写入 | Prefer local NTFS on Windows or a hard-link capable Linux volume. 先在支持的本地磁盘工作。 |

## RC2 · 换盘续传与复核 / Transfer and recheck

目标必须是已存在的独立空目录或同一项未完成的换盘目录。不可放在源目录内，也不能是源目录的上级。第一次复制时会在目标写入 `.renderrescue-transfer.json`，包含原始路径、尺寸、范围和模板。它用于本地续传，请勿公开。重试会比对已有帧。遇到不同内容、忙碌帧、未验证帧或尺寸冲突，先解决问题再继续。完成后改为扫描目标目录。已开始在新盘补渲时，请直接从新盘继续，不要再从旧盘发起同一项复制。跨盘模式只复制完整帧，不会主动删除任何原帧。原盘空间不会自动释放。

组装时会在新目录生成 verified.json。复核会逐一核对记录所列文件，发现丢失、读不到、链接或哈希变化时提示异常。它不会核查记录之外的新文件，也不能证明记录文件本身可信。CLI 返回 3 表示有差异。普通换盘目录使用续传记录，没有组装校验记录。

离线报告是导出时的快照，查看不会触发渲染。打开 HTML 后点帧号，或用左右箭头切换。对比模式中同一帧号可切换恢复前和恢复后。图像采样上限为每组 24 张，部分 EXR 可能无缩略图。仅使用自己信任的 HTML。若内置预览不支持交互，请下载后在系统浏览器中打开。

Use a separate empty directory. The target stores a private .renderrescue-transfer.json containing the original path and scope. Repeat with the same settings to resume copying. Stop on held files or conflicts. Once rendering has started on the new volume, resume from that directory directly. The old volume is never automatically cleared.

Only assembled folders have a verified.json receipt. Verify checks listed files only, ignores extra files and assumes a trusted receipt. Exit 3 indicates differences. Offline reports are snapshots. Select numbers or arrows to review frames and compare the same index across sets. At most 24 stills per set are sampled when enabled. Some EXRs may lack stills.
