"""Local-only readiness checks. A device probe does not certify a GPU render."""

import platform
import shutil

from . import __version__
from .recovery import RecoveryError, _tool, inspect_project


def doctor(blend=None, blender="blender", scene=None):
    import PIL

    result = dict(
        version=__version__,
        os=platform.system(),
        machine=platform.machine(),
        python=platform.python_version(),
        pillow=PIL.__version__,
        ffmpeg=bool(shutil.which("ffmpeg")),
        ffprobe=bool(shutil.which("ffprobe")),
    )
    try:
        exe = _tool(blender)
    except RecoveryError:
        if blend:
            raise
        result["blender"] = False
        return result
    result["blender"] = True
    if blend:
        meta = inspect_project(blend, blender=exe, scene=scene)
        result.update(
            blender_version=meta["blender_version"],
            engine=meta["engine"],
            supported=meta["supported"],
            limitations=meta["limitations"],
        )
        if meta["engine"] == "CYCLES":
            probes = {}
            for device in ("CPU", "CUDA", "OPTIX"):
                try:
                    data = inspect_project(
                        blend, blender=exe, scene=scene, probe_device=device
                    )
                    probes[device] = data["device_selection"]
                except RecoveryError as exc:
                    probes[device] = "Probe failed: " + str(exc)[:300]
            result["device_probes"] = probes
    return result
