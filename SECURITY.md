# Safe operation

RenderRescue is an offline tool for **your own trusted local projects**. A Blender
file and its linked media are complex inputs. Disabling script auto-execution
reduces risk; it does **not** turn Blender or FFmpeg into a sandbox. Do not
inspect or render projects from untrusted sources. Use current maintained
versions of your OS, Python, Pillow, Blender, and FFmpeg.

- Use an account with ordinary user privileges and a separate output folder.
- Quiesce all render workers before applying a recovery or merge. A scan is not
  a distributed lock. Do not share a live output path between writing workers.
- Keep backups and verify the scene, camera, view layer, resolution, sampling,
  color pipeline and asset versions. Decodable pixels do not prove an image is
  the correct frame or even from the correct scene.
- Keep the local dashboard on loopback. Do not forward its port, distribute its
  session link/token, or expose it via a reverse proxy.
- This is file/sequence integrity tooling, not scene authenticity validation.

For a vulnerability, use the repository's private vulnerability reporting **if
the maintainer has enabled it**. Otherwise request a private reporting channel
without posting details, private paths or files in a public issue.

For assembly, keep the target parent outside any disposable sample directory.
An incomplete assembly may contain partial files. Only accept a folder with a
complete verified.json and a fresh scan. The portable Windows distribution
includes CPython and Pillow. Update these with the package. Do not share
unredacted job manifests, scan reports or the dashboard URL. A filesystem
snapshot can become stale. Use private, trusted paths without competing writers.
