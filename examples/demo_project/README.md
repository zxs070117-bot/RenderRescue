# Recovery Demo / 真实渲染示例

The miniature copper-ring scene and its PNG sequence were created for this repository in Blender 4.3.2 / Cycles CPU. The render range is 1–12 at 12 fps, 320×180. The frame folder intentionally has seven valid frames, one corrupt frame (4), and four missing frames (7, 8, 11, 12). Frame 8 is available separately in `from_other_machine`. Frame 4 contains a deliberately damaged test payload, not a valid PNG.

1. Extract or copy this whole demo folder somewhere writable. The scan and preview operations never modify the originals.
2. Start RenderRescue and enter the absolute path to `frames`, pattern `shot_####.png`, range 1–12, and 12 fps for preview; optionally specify 320×180 as the expected dimensions.
3. The first uninterrupted preview covers frames 1–3. Skip-gaps preview uses frames 1–3, 5–6, 9–10 and changes timing.
4. Dry-run the merge from `from_other_machine` to `frames`; review then apply. Frame 8 should be copied, no existing file replaced.
5. Use the recovery CLI on `recovery_demo.blend` with the `frames` folder and exact pattern. Run the dry-run first and read the resulting plan; with apply enabled, RenderRescue rerenders missing and corrupt frames only. Corrupt original 4 is preserved; its verified alternative is kept in the recovery job folder. Review/copy that alternative into a separate clean assembly or manually archive the original once safe.
6. Stop any other Blender workers during merge and recover. Use a trusted .blend only. The demo is deliberately tiny; it does not benchmark GPU or production render speed.

本例由 Blender 4.3.2 Cycles CPU 真正渲染。12 帧，12 fps，320×180；有效帧 7 张、坏帧 1 张（4）、缺帧 4 张（7、8、11、12）。另一台机器文件夹中另有第 8 帧。先扫描，再生成预览、试合并、补渲；第 4 帧坏文件应保留，修复替代件单独保存。请先将整个示例复制到可写目录，且停止其他正在写入帧的 Blender 进程。

The sample assets were newly created for RenderRescue. No external images, music, or third-party scene assets are included.
