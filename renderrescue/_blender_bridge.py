"""Private bridge, executed by Blender's embedded Python (not normal Python).

Use trusted local projects. Do not run arbitrary Python provided by .blend files.
The only output files this module requests from Blender are staged image frames.
"""

import json
import shutil
import sys
import time
from pathlib import Path

import bpy


_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "TIFF": ".tif", "OPEN_EXR": ".exr"}


def inspect_scene(scene):
    rd = scene.render
    problems = []
    fmt = rd.image_settings.file_format
    if fmt not in _FORMATS:
        problems.append(
            "Unsupported output format %s. Save a copy with PNG, JPEG, TIFF, or ordinary OPEN_EXR output."
            % fmt
        )
    if rd.use_multiview:
        problems.append(
            "Multiple-view/stereo outputs are outside the single-file-per-frame contract."
        )
    if rd.use_border and rd.use_crop_to_border:
        problems.append("Cropped render borders are not supported by this version.")
    if rd.engine not in {
        "CYCLES",
        "BLENDER_EEVEE",
        "BLENDER_EEVEE_NEXT",
        "BLENDER_WORKBENCH",
    }:
        problems.append(
            "Third-party render engines are not supported by the recovery bridge."
        )
    # File Output nodes can write to arbitrary paths. Reject rather than
    # mutating/muting a graph in a way that might change the intended image.
    visited = set()

    def find_file_node(tree):
        if tree is None or tree.as_pointer() in visited:
            return None
        visited.add(tree.as_pointer())
        for n in tree.nodes:
            if n.type == "OUTPUT_FILE" or n.bl_idname == "CompositorNodeOutputFile":
                return n.name
            if n.type == "GROUP":
                found = find_file_node(getattr(n, "node_tree", None))
                if found:
                    return found
        return None

    for other_scene in bpy.data.scenes:
        tree = getattr(other_scene, "compositing_node_group", None) or getattr(
            other_scene, "node_tree", None
        )
        found = find_file_node(tree)
        if found:
            problems.append(
                "Compositor File Output node found in scene %r (%r). Remove it in a separate project copy to avoid writing side outputs."
                % (other_scene.name, found)
            )
            break
    if fmt == "OPEN_EXR" and getattr(rd.image_settings, "exr_codec", "") in {
        "DWAA",
        "DWAB",
    }:
        problems.append("Lossy DWA EXR is not supported by this recovery workflow.")
    return {
        "scene": scene.name,
        "scenes": [s.name for s in bpy.data.scenes],
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "frame_step": scene.frame_step,
        "fps": rd.fps / rd.fps_base,
        "width": max(1, rd.resolution_x * rd.resolution_percentage // 100),
        "height": max(1, rd.resolution_y * rd.resolution_percentage // 100),
        "file_format": fmt,
        "extension": _FORMATS.get(fmt, rd.file_extension),
        "filepath": rd.filepath,
        "resolved_filepath": bpy.path.abspath(rd.filepath),
        "engine": rd.engine,
        "supported": not problems,
        "limitations": problems,
        "blender_version": bpy.app.version_string,
    }


def select_device(scene, mode):
    if mode == "PROJECT":
        return "project setting; Blender determines the available device"
    if scene.render.engine != "CYCLES":
        raise RuntimeError(
            "Explicit CPU/CUDA/OPTIX selection requires a Cycles scene. Use PROJECT for other engines."
        )
    if mode == "CPU":
        scene.cycles.device = "CPU"
        return "Cycles CPU"
    if mode not in {"CUDA", "OPTIX"}:
        raise ValueError("Unknown device selection: %s" % mode)
    addon = bpy.context.preferences.addons.get("cycles")
    if not addon:
        raise RuntimeError("Cycles preferences unavailable")
    prefs = addon.preferences
    try:
        prefs.compute_device_type = mode
        prefs.refresh_devices()
    except (RuntimeError, ValueError, TypeError) as exc:
        raise RuntimeError("%s is unavailable in this Blender build: %s" % (mode, exc))
    selected = []
    for dev in prefs.devices:
        dev.use = dev.type == mode
        if dev.use:
            selected.append(dev.name)
    if not selected:
        raise RuntimeError(
            "No %s device was found by Blender; refusing silent CPU fallback." % mode
        )
    scene.cycles.device = "GPU"
    return "%s: %s" % (mode, ", ".join(selected))


def main():
    request_path = Path(sys.argv[sys.argv.index("--") + 1]).resolve(strict=True)
    config = json.loads(request_path.read_text(encoding="utf-8"))

    def event(kind, **values):
        print(
            "RR-EVENT:%s:%s"
            % (
                config["token"],
                json.dumps({"kind": kind, **values}, ensure_ascii=True),
            ),
            flush=True,
        )

    try:
        bpy.context.preferences.filepaths.use_auto_save_temporary_files = False
        result = bpy.ops.wm.open_mainfile(
            filepath=config["blend"], load_ui=False, use_scripts=False
        )
        if result != {"FINISHED"}:
            raise RuntimeError("Unable to open project")
        name = config.get("scene")
        scene = bpy.data.scenes.get(name) if name else bpy.context.scene
        if not scene:
            raise RuntimeError(
                "No such scene %r. Available: %s"
                % (name, ", ".join(s.name for s in bpy.data.scenes))
            )
        meta = inspect_scene(scene)
        if config.get("probe_device"):
            meta["device_selection"] = select_device(scene, config["probe_device"])
        event("meta", data=meta)
        if config["operation"] == "inspect":
            return
        if not meta["supported"]:
            raise RuntimeError(" ".join(meta["limitations"]))
        expected = config["meta"]
        keys = (
            "scene",
            "width",
            "height",
            "file_format",
            "frame_start",
            "frame_end",
            "frame_step",
            "engine",
        )
        if any(meta[k] != expected[k] for k in keys):
            raise RuntimeError("Project settings changed after inspection. Scan again.")
        selected = select_device(scene, config["device"])
        event("device", selection=selected)
        rd = scene.render
        # Never run the animation writer against the user's frame directory.
        # Still rendering keeps the animation curves/camera markers at frame N.
        rd.use_file_extension = False
        rd.use_placeholder = False
        # All stage file paths are new names in a job-private directory.
        rd.use_overwrite = False
        reserve = config.get("min_free_bytes", 0)
        if type(reserve) is not int or reserve < 0:
            raise ValueError("Invalid disk reserve")
        for frame, name in config["tasks"]:
            if Path(name).name != name or "/" in name or "\\" in name:
                raise RuntimeError("Invalid stage file name")
            path = request_path.parent / "pending" / name
            if path.exists() or path.is_symlink():
                raise RuntimeError("Refusing to replace an existing staged file")
            # Check inside the actual render process. A parent-only callback
            # could lag behind Blender's next frame because console events are
            # asynchronous. Pending and final frames share this filesystem.
            try:
                free = shutil.disk_usage(path.parent).free
            except OSError:
                free = None
            event("space", frame=frame, free_bytes=free)
            if reserve and free is None:
                raise RuntimeError(
                    "Cannot check available output disk space; stopping before frame %d."
                    % frame
                )
            if reserve and free < reserve:
                raise RuntimeError(
                    "Disk reserve reached before frame %d: %s bytes free; %s bytes required. "
                    "No additional frames started."
                    % (frame, format(free, ","), format(reserve, ","))
                )
            scene.frame_set(frame)
            # Blender has a fixed-size filepath field. A truncated path could
            # point outside our stage. Reject template tokens as well.
            if "#" in str(path) or "{" in str(path) or "}" in str(path):
                raise RuntimeError("Choose a staging folder without # or braces.")
            rd.filepath = str(path)
            if rd.filepath != str(path):
                raise RuntimeError(
                    "Blender shortened the output path. Use a shorter directory."
                )
            started = time.monotonic()
            event("start", frame=frame)
            result = bpy.ops.render.render(write_still=True, scene=scene.name)
            if result != {"FINISHED"} or not path.is_file() or path.stat().st_size == 0:
                raise RuntimeError("Blender did not finish frame %d" % frame)
            event("ready", frame=frame, seconds=time.monotonic() - started)
    except Exception as exc:
        event("error", message=str(exc))
        raise


if __name__ == "__main__":
    main()
