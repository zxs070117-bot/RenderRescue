"""Optional Chromium test for the bundled offline comparison, no web server."""

from pathlib import Path
import os
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.getenv("RR_CHROMIUM"))
    p = b.new_page(
        viewport={"width": 390, "height": 844},
        is_mobile=True,
        has_touch=True,
        offline=True,
    )
    p.set_default_timeout(10000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))

    def capture(n):
        p.wait_for_timeout(400)
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if os.getenv("RR_CAPTURE"):
            p.screenshot(
                path=str(Path(os.environ["RR_CAPTURE"]) / f"mobile{n}.png"),
                full_page=True,
            )

    p.goto(Path("docs/RenderRescue-Review.html").resolve().as_uri())
    assert p.inner_text("#total") == "7 / 12"
    capture(1)
    p.tap("#nextIssue")
    assert p.inner_text("#tag") == "#4"
    capture(2)
    p.tap("#after")
    assert p.inner_text("#total") == "12 / 12" and p.inner_text("#tag") == "#4"
    capture(3)
    assert p.evaluate('document.getElementById("image").naturalWidth') == 320
    p.tap("#before")
    p.tap("#nextIssue")
    assert p.inner_text("#tag") == "#7"
    capture(4)
    p.tap("#after")
    capture(5)
    p.tap("#lang")
    assert "Frame review" in p.inner_text("h1")
    capture(6)
    assert not errors, errors
    print(
        "Offline Chromium",
        b.version,
        "390x844, no overflow, 7/12 to 12/12, #4 and #7, EN/ZH PASS",
    )
    b.close()
