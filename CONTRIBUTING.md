# Contributing

Small reproducible cases are much more valuable than a huge folder of renders.
File a report with the OS, Python/Blender/FFmpeg versions, command or dashboard
action, expected result, observed result, sequence pattern, frame range, and
how many writers were active. **Remove private paths and scene content.**

1. Create a branch from a clean checkout.
2. Install the package in a virtual environment with `python -m pip install -e .`.
3. Add a small synthetic test under `tests/` that reproduces your case.
4. Run `python -m unittest discover -s tests -v` and try the exact user-facing
   command. State whether real Blender, FFmpeg and a GPU were actually tested.
5. When changing frame semantics, document the potential false positives.
   Preserve the no-overwrite contract; never use a destructive example.

Core checks must run without a GPU, network access or a running Blender GUI.
Please do not commit downloaded scenes, third-party textures, rendered client
work, API keys, large binary fixtures, or machine-specific absolute paths.
