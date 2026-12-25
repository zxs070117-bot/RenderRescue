# RenderRescue · Blender frame recovery

**Blender stopped at frame 533. Which frames actually need another render?**

RenderRescue checks the numbered images on disk, shows which ones decode at the expected size and prepares a list of missing or damaged frames. Review the list before Blender starts. Existing files stay untouched, even when they’re broken.

[Download RC3](https://github.com/zxs070117-bot/RenderRescue/releases/tag/v0.2.0rc3) · [简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [12-frame tutorial](docs/TUTORIAL.md) · [Safety](SECURITY.md) · [Test results](docs/VALIDATION.md) · [MIT](LICENSE)

**0.2.0rc3** · Local browser UI + CLI · Linux CPU tested · Windows x64 CI smoke-tested · NVIDIA hardware pending

![Real Blender demo. Seven original frames plus one borrowed frame and four renders produce twelve verified copies.](docs/RenderRescue-demo.gif)

**12 frames delivered, 4 re-rendered.** In this test, seven frames were usable. A second folder supplied frame 8. Blender rendered 4, 7, 11 and 12. Frame 4’s damaged original stayed in place. RenderRescue assembled a new sequence and verified all twelve copies.

**Try it without Blender.** Open the dashboard and choose **Try the sample sequence** for a 72-frame practice scan. To reproduce the GIF, use the separate [12-frame Blender example](docs/TUTORIAL.md) with deliberately introduced gaps and damage. [Full dashboard](docs/dashboard.png) · [Before and after](docs/demo-recovery.png) · [Design notes](docs/DESIGN.md)

| What happened? | Start here |
|---|---|
| Blender stopped overnight | Select your frame folder → Find filename patterns → check the planned range → Scan sequence |
| You forgot the planned end frame | Before scanning, open a trusted .blend with **Read scene**. Review its saved range, size and FPS, then apply the settings. |
| The render drive filled up | Stop other writers → Switch drive → copy verified frames → scan the destination |
| Another machine rendered part of the shot | Merge folders → check the proposed copies and conflicts → fill empty slots only |
| The client needs a cut now | Preview movie → choose continuous, skip gaps or hold the last frame |
| A frame is damaged | Resume render → Inspect & plan → review and confirm → Rescan & assemble |

> Works with image sequences. It cannot resume a partial MP4 or restore unsaved samples within a frame. Plan future renders as numbered images.

## Quick start

Choose the system archive in the **RC3 pre-release assets**. The source ZIP requires a separate Python installation. Scanning PNG sequences needs neither Blender nor FFmpeg. Install Blender to read scenes and re-render, and FFmpeg with libx264 to export silent MP4 previews. Your images stay on this computer.


**Windows x64 archive** · Extract the entire folder. Double-click `Start_RenderRescue.cmd` for portable use or `Install.cmd` for optional per-user installation. Python and Pillow are included. See `START.txt` for removal. Unsigned candidate. Windows CI covers the portable self-test. Desktop installation and GPU rendering still need hands-on testing.

**Linux offline archive** · x86-64, CPython 3.12, glibc 2.28+ and venv. Extract and run `sh start.sh`. For a quick check use `sh start.sh doctor`.

**Source archive** · Requires Python 3.10+. From a cloned or extracted repository, use
the commands for your OS:

```powershell
# Windows PowerShell, without changing its execution policy:
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m renderrescue gui
```
```sh
# macOS / Linux:
python -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m renderrescue gui
```

A private loopback address opens in your browser. Its **Try the sample sequence**
control generates a disposable sequence so you can try scanning before pointing
the tool at real work. With Blender installed, use **Resume render → Inspect &
plan** to read the saved scene and list exact frame numbers. Actual recovery and
merging require a separate checkbox and apply action. Jobs show progress, and
you can stop a running recovery. The current frame may be lost. Leave the launcher open until the job stops. Enable **Watch folder · 30 s** if you want the dashboard to rescan periodically; it is read-only, pauses during planned/active work, and never launches recovery by itself. You can also copy CLI commands. **Ctrl+C** exits
the launcher. In examples below, if your Windows virtual environment is not
activated, replace `renderrescue` with `.\.venv\Scripts\python.exe -m renderrescue`.

Python and Pillow are enough to check PNG, JPEG and single-page TIFF.
Install **FFmpeg** to make previews and decode supported EXR frames;
install **Blender** for project inspection and re-rendering. Put executables on
PATH or supply `--blender` / `--ffmpeg` as applicable. For EXR inspection, the
`ffmpeg` executable must be on PATH. RenderRescue never downloads Blender or FFmpeg. The Python installation step may download Pillow and build tooling from PyPI.

## When the render drive is full

Select **Switch drive** and an existing empty folder on a different drive. Review the copy size, remaining frame estimate and reserve. Stop other writers. Confirm to copy verified images only. If interrupted, select the same source, range, pattern and destination. Completed files are compared byte for byte. **Scan destination & plan** takes you to recovery without starting Blender. Source files stay in place. No disk space is reclaimed automatically.

```sh
renderrescue transfer frames new-drive -p "shot_####.png" --start 1 --end 240
renderrescue verify assembled-folder
renderrescue report frames review.html -p "shot_####.png" --start 1 --end 240 --compare assembled-folder --thumbnails
```

Transfer is a dry run until you add `--apply`. Verify checks listed file bytes against an assembly receipt, including images replaced by other decodable images. Export a self-contained HTML snapshot with **Offline HTML**. Paths, filenames and diagnostic messages are omitted. Embedding up to 24 JPEG thumbnails per set is opt-in. Images may contain sensitive material. [Downloadable offline example](docs/RenderRescue-Review.html) · [Safety and limitations](docs/TUTORIAL.md)

**Windows quick check** · Run `Check_RenderRescue.cmd` in the extracted x64 archive to exercise the embedded runtime, image decoding, transfer, assembly, HTML and local HTTP assets in temporary folders.

## Try the included 12-frame scene

For the Python source launcher on Windows, extract the **whole** source archive and double-click
`Start_RenderRescue.cmd`. It offers to create a project-local Python environment
and install dependencies; project inspection/rendering still requires an
external Blender installation, and MP4 output requires FFmpeg. Or use the
portable Python commands above. On macOS/Linux, `./start.sh` is an optional interactive source launcher.

| Demo input | Value |
|---|---|
| Sequence | `examples/demo_project/frames` |
| Pattern and bounds | `shot_####.png`, frames **1–12**, 320 × 180, 12 fps |
| Expected scan | **7 valid**, **1 corrupt** (4), **4 missing** (7, 8, 11, 12) |
| Trusted sample project | `examples/demo_project/recovery_demo.blend` |
| Donor folder | `examples/demo_project/from_other_machine` |

```sh
renderrescue scan examples/demo_project/frames --pattern "shot_####.png" --start 1 --end 12 --size 320x180
```

If you just extracted the project, wait a few seconds if the files show as *busy*. Try a scan or dry run directly. For a repeatable writable demo, copy the whole
`examples/demo_project` folder to a new working directory **before** merging
or applying recovery. To regenerate the Blender project itself, see
[`examples/create_demo_blend.py`](examples/create_demo_blend.py).

## Rescue an interrupted sequence

Your sequence is `frames/shot_0001.png` through `shot_0240.png`. The workstation
stopped during the night. **First stop any other writer to that folder.**

```sh
renderrescue scan frames --pattern "shot_####.png" --start 1 --end 240 --size 1920x1080
renderrescue inspect scene.blend
renderrescue recover scene.blend frames --pattern "shot_####.png" --start 1 --end 240 --reserve-mib 512
# Review the plan and the matching scene. Only then:
renderrescue recover scene.blend frames --pattern "shot_####.png" --start 1 --end 240 --reserve-mib 512 --apply
```

Use the **same project, scene, assets, and render settings** as the original
sequence. For a multi-scene file, use `--scene "Scene Name"`. Recovery checks
the scene's resolution, frame boundaries and step. It stages its output before
installing new frames. **It does not replace files.** For an existing corrupt
frame, it leaves the original in place and gives you a recovered alternative
and its path. The original intentionally still scans as corrupt. Use **Rescan & assemble** to finish in a new directory.

### Read the verdict

| Status | What was observed | Can it enter the repair plan? |
|---|---|---|
| `valid` | The exact file decoded at the expected dimensions | No |
| `missing` | No file with that exact name | Yes |
| `corrupt` | A structural or decoding failure was confirmed | Yes, original retained |
| `busy` | Too recent or changed during inspection | No; wait and check again |
| `mismatch` | Decoded size differs from expected dimensions | No; check the camera/output settings |
| `unverified` | Unsupported format, inaccessible file or insufficient evidence | No; inspect manually |

The default settle window is 3 seconds. A paused file writer can still look
settled. Prefer an explicit resolution (`--size 1920x1080`); without one, the
scanner uses a strict majority of decoded dimensions, or withholds verification
if they disagree without a majority. A readable image of the wrong shot is
still readable: this is not a content-quality detector.

### Assemble a clean sequence

```sh
renderrescue doctor
renderrescue detect frames
renderrescue assemble frames frames/renderrescue-job-EXAMPLE/alternates exports --pattern "shot_####.png" --start 1 --end 240
```

Replace EXAMPLE with the job name. Use an existing output parent. Check the shot and list before adding `--apply`. This creates independent copies under a unique subdirectory, decodes the copies and compares SHA-256 digests. Only a completed set gets `verified.json`. Any missing replacement, held frame or resolution conflict blocks assembly. Use one reviewed alternate folder per assembly. Budget space for a full copy plus 512 MiB by default. To leave the source directory completely unchanged, work on a separate copy from the outset.

## Other things you can do

**See the finished portion.** The default preview includes consecutive valid
frames **starting at the requested first frame** and stops at the first gap.
Use a different `--start` for a later shot. `--skip-gaps` intentionally
concatenates all valid frames, shortening time. Alternatively, `--hold-gaps` repeats the last good frame to preserve duration. A good first frame is required. Repeated frames are only in the preview.

```sh
renderrescue preview frames preview.mp4 --pattern "shot_####.png" --start 1 --end 240 --fps 24
```

The output must be a **new** MP4. A preview is silent and for inspection, not
color-managed mastering. Use the project frame rate, including fractional
rates if needed (e.g. `--fps 23.976`).

**Combine renders from two machines.** Both folders must correspond to the very
same shot, naming scheme and settings. Plan first; copy only into empty slots:

```sh
renderrescue merge donor frames --pattern "shot_####.png" --start 1 --end 240 --size 1920x1080
renderrescue merge donor frames --pattern "shot_####.png" --start 1 --end 240 --size 1920x1080 --apply
```

Identical complete files need no copy. Competing files are reported; the tool
does not pick a winner. No automatic deletion, renumbering or source cleanup.

**Estimate disk and time.** Add `--seconds-per-frame 12` to `scan` for a
user-measured ETA. Otherwise the tool may estimate a per-frame time from
sequential modification times; copying or parallel rendering breaks that
assumption. Space uses the median good frame size times the repair count; it
**excludes** preview and staging overhead, backups, caches and new simulation
data. Treat unknowns as unknowns and leave free-space headroom.

During recovery, `--reserve-mib 512` checks the output volume before starting
and at frame boundaries, stopping if available space falls below 512 MiB.
Change the reserve for your workload: the dashboard defaults to 512 MiB, and
the CLI defaults to 0 (check disabled). This guard is not a quota or a guarantee
that a single large frame can be written. If recovery stops after some frames
were installed, those frames stay available; the recovery job directory records
its verified results so you can rescan and resume.

**Automate safely.** Append `--json` to any non-GUI command. Human diagnostics
go to stderr. Use `scan --check` to get exit code 3 when any expected frame
is not valid (0 = successful and complete; ordinary operational errors = 1,
argument syntax = 2). Standard `scan` reports gaps without a nonzero exit.

## Deliberate limits

- One filename, one `#` group, one frame per file. A non-sequence movie is not
  supported; neither are arbitrary globs, multiple naming schemes in one
  operation, or automatic discovery of the end of a render.
- Scan ranges are inclusive with a 200,000-frame cap. Standalone scans assume
  consecutive numbers. Recovery respects Blender's saved animation step.
- Ordinary scanline RGB(A)/Y EXR can be decoded with FFmpeg. Multilayer, deep,
  tiled and unsupported EXR variants are not treated as safely verified.
- Recovery is for standard single-view image output. It rejects unsupported
  render formats, multiview/cropped-border output, third-party engines and
  compositor File Output nodes rather than unexpectedly writing side files.
  Verify caches, linked assets, fonts and baked simulations yourself. Scripts
  embedded in the project are not run; setups depending on them may differ.
- Device override is for Cycles: `--device CPU`, `CUDA`, or `OPTIX`. Leaving it
  as `PROJECT` keeps the project choice; availability still depends on Blender
  and your machine. Mixing settings, hardware or color management across a
  shot can make noise/appearance change.
- No farm scheduling, cloud sync, lossless color-managed EXR preview, mid-frame
  checkpointing, or repair of the original MP4.
  A recovery scan is a snapshot, not a multi-workstation write lock.

## How this differs

[Blender Loom](https://github.com/p2or/blender-loom) already offers missing-frame
and sequence encoding workflows inside Blender. [Madi Render Tool](https://github.com/MadihsonNSFW/madi-render-tool) focuses on queue management and crash recovery. RenderRescue is a **standalone post-crash
inspection bench**: decode what is on disk, show ambiguous states, bring in
good donor frames without replacing existing files, and make a partial preview
with explicit handling of gaps. It complements a renderer or queue.

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

To reproduce the actual interrupted-render scenario, install Blender, FFmpeg
and FFprobe, then run the opt-in test on a **temporary copy**:

```sh
# macOS / Linux:
RENDERRESCUE_E2E=1 python -m unittest discover -s tests -v
```
```powershell
# Windows PowerShell:
$env:RENDERRESCUE_E2E = "1"
python -m unittest discover -s tests -v
```

This verifies dry-run selection, an actual Blender CPU recovery, a conflicting
corrupt original retained byte-for-byte, reconstruction into a new folder, and
decodable preview output. The CI matrix is configured for Windows, macOS and
Linux; that configuration is not a claim of GPU or native OS testing.

Optional: [run the DOM interaction test](docs/UI_TEST.md) with Node and jsdom; ordinary usage does not require them.

The UI uses the standard library's loopback HTTP server. The core verifies
images; the Blender bridge performs isolated, staged frame jobs. See
`renderrescue --help` and each subcommand's `--help`. For reporting bugs, see
[the contribution guide](CONTRIBUTING.md). Original project code is [MIT](LICENSE);
Blender, FFmpeg and Pillow retain their own licenses.
