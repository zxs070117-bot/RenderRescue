# Recovery design review / 设计审查

## User evidence and positioning

| Public source | Decision in this release |
|---|---|
| [Blender Stack Exchange, interruption after power loss](https://blender.stackexchange.com/questions/56393/how-to-resume-a-render-that-got-interrupted) | Teach image sequences first. A corrupt movie and a partially sampled frame are outside the recovery contract. |
| [Blender animation manual](https://docs.blender.org/manual/en/latest/render/output/animation.html) | Separate rendering and encoding. Report expected range independently of the last filename seen. |
| [Blender Loom](https://github.com/p2or/blender-loom) | Users already have in-Blender sequence tools. Provide an external scan that works before the project can be opened. |
| [Madi Render Tool](https://github.com/MadihsonNSFW/madi-render-tool) | Queue continuity is useful. Focus here on evidence after a crash, damaged originals, donor conflicts and assembling a new verified delivery. |
| [Batch Render Tools](https://github.com/RayMairlot/Batch-Render-Tools) | Keep the first-run workflow independent of add-on installation. |

Public descriptions were reviewed. No competitor benchmark, adoption forecast or exclusivity claim is implied.

用户关心断电后能救回多少内容，以及什么时候可以先看成片。对应的设计选择是先独立解码磁盘上的图片，再在明确范围内补渲。完整原帧优先，已有坏帧独立修复，最后生成逐帧校验的新副本。没有把图片能解码当成场景正确的证据。

## Contracts and residual risk

- `core` handles filename parsing, dimensions, decoding, merge and video. Busy, inaccessible, unsupported and wrong-sized files are held. OS read failures carrying an errno are inconclusive. A zero-byte placeholder becomes eligible only after the configured settle period. Stop all writers first.
- `sequence` discovers trailing numeric groups and assembles copies. Detection is a hint. It can split padding-width transitions, interpret version digits as frame digits or treat a minus sign as part of the prefix. Enter negative or complex ranges manually.
- `recovery` owns the Blender child, cancellation, per-frame validation and staged publication. `_blender_bridge` runs inside Blender with auto-execution disabled. Project file metadata and destination collisions are checked. Mutating external assets, unbaked simulations, caches and third-party tools are not isolated. Use a trusted project copy.
- A stopped process can leave a stale job record. The first ten completed frames and each hundredth update the running manifest. A handled stop, error or normal finish also writes a snapshot when possible. A hard kill or full drive can prevent the final write. Rescan the actual files.
- Successful monitor entries use file identity, size, timestamps and scan settings. Only watch refreshes reuse entries. Explicit scans, planning and assembly decode again. A metadata cache cannot guarantee content identity. ETA uses entered seconds or a median sequential interval, then up to nine measured frame durations. Predictions exclude startup and may miss changing scene complexity. Output reserve is checked at frame boundaries. Preview and merge can still run out of space.
- Dashboard POST requests require the loopback host, exact origin and session token. Reviewed jobs also require a single-use confirmation. Never share the private link. Reports and manifests contain local paths. Jobs run under the user's account. The interface assumes a trusted local filesystem and executables. No defense against a malicious local account changing directories or files mid-operation is claimed.
- CLI checks report exit 3 for incomplete scans with `--check`, 4 for copy failures, 1 for operation errors, 2 for argument errors and 130 for keyboard interruption. Merge conflicts are reported without replacing files. Dry runs must be reviewed before applying.
- Remaining bottlenecks include a decoder process per EXR, full rescans before modifying data and synchronous preview encoding. Scans are bounded to 50,000 frames in the UI and 200,000 in the CLI. Split longer sequences. No unattended repair or background reconnection across launcher restarts.
