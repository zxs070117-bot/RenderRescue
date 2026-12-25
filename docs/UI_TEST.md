# Optional dashboard interaction test

The normal Python test suite checks the local HTTP API, token and origin
protection, safe job plans, static asset wiring, and core behavior. To exercise
the actual front-end DOM event handlers against the real local server without
a visual browser, use the optional jsdom harness. It is **not** a visual layout,
accessibility, native file-dialog, or real-browser compatibility test.

Prerequisites: Python package installed, Node.js 22+ (tested on Node 24),
Blender, and FFmpeg on PATH. From the source checkout:

```sh
npm install --no-save --no-package-lock jsdom@28.1.0
python tests/run_ui_smoke.py
```

The npm dependency is test-only, not bundled and not required by RenderRescue.
The harness runs on a copied disposable demo, compares the actual app's DOM
state after operations, and closes the loopback server when finished. It
accelerates the 30-second watch timer for the test, simulates the optional native
picker returning a path, and verifies that the pending old plan becomes
invalid. No actual user project or external service is used during the test.

For visual review, start the actual dashboard with `renderrescue gui` inside a
normal desktop environment and use the sample sequence. Check desktop/mobile
layout, keyboard operation, language toggle, native picker and long-running
watch/recovery behavior. Record the browser and version tested.

## Headless Chromium integration

Install Playwright in a development environment, run `python -m playwright install chromium`, install the project, then run `python tests/browser_flow.py full` from the root. Optionally set RR_CHROMIUM to a specific installed executable and RR_CAPTURE to a **new empty disposable directory** for screenshots. The test uses a temporary scene copy, desktop and narrow views, real form submission, donor copy, CPU rendering, assembly and preview. Native dialogs are outside this test.

Run `python tests/mobile_report_flow.py` with Playwright to test the packaged HTML at a 390 × 844 emulated touch viewport with networking disabled. This is a browser simulation. Android and iOS hardware remain unverified.
