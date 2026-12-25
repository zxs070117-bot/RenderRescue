from renderrescue.web import make_server
import threading
from playwright.sync_api import sync_playwright
from pathlib import Path
import shutil, tempfile, sys, os

with (
    make_server() as server,
    sync_playwright() as pw,
    tempfile.TemporaryDirectory(prefix="RenderRescue-") as td,
):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = pw.chromium.launch(executable_path=os.environ.get("RR_CHROMIUM"))
    page = browser.new_page(viewport={"width": 1340, "height": 1000}, locale="en-US")
    print("Chromium", browser.version, flush=True)
    page.set_default_timeout(25000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "response",
        lambda r: (
            print(r.status, r.url.split("/")[-1], flush=True)
            if r.status >= 400
            else None
        ),
    )
    page.goto(f"http://127.0.0.1:{server.server_port}/#token={server.state.token}")
    click = lambda x: page.locator("#" + x).click()
    fill = lambda k, v: page.fill("#" + k, str(v))

    def snap(n):
        page.wait_for_timeout(310)
        page.screenshot(
            path=str(Path(os.environ.get("RR_CAPTURE", td)) / (n + ".png")),
            full_page=True,
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        print(
            n,
            page.evaluate("document.documentElement.scrollWidth - innerWidth"),
            errors,
            flush=True,
        )

    p = Path(td) / "demo"
    shutil.copytree("examples/demo_project", p)

    def bilingual(n):
        snap(n)
        click("lang")
        snap(n + "-en")
        click("lang")

    snap("welcome")
    click("doctor")
    page.wait_for_selector("#health")
    click("doctor")
    page.wait_for_selector("#health", state="hidden")
    click("demo")
    page.wait_for_selector("#still")
    snap("sample")
    click("lang")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("mobile")
    page.set_viewport_size({"width": 1340, "height": 1000})
    fill("folder", p / "frames")
    click("detect")
    page.wait_for_selector("#patterns")
    fill("trusted", p / "recovery_demo.blend")
    click("readScene")
    page.wait_for_selector("#useScene")
    assert page.input_value("#end") == "250"
    assert "1–12" in page.inner_text("#sceneInfo")
    bilingual("read")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("reader-mobile")
    page.set_viewport_size({"width": 1340, "height": 1000})
    click("useScene")
    assert page.input_value("#end") == "12"
    assert page.input_value("#width") == "320"
    assert page.input_value("#fps") == "12"
    assert page.input_value("#project") == str(p / "recovery_demo.blend")
    assert page.inner_text("#fileExample") == "shot_0001.png → shot_0012.png"
    assert not page.is_visible("#inspection")
    fill("settle_seconds", 0)
    fill("seconds_per_frame", 12) if page.is_visible("#seconds_per_frame") else None
    page.locator("#advanced summary").click()
    click("scan")
    page.wait_for_selector("#still")
    bilingual("actual")
    click("embed")
    with page.expect_download() as pending:
        click("htmlReport")
    saved = pending.value.path()
    html = saved.read_text(encoding="utf-8")
    assert str(p) not in html and "shot_0001" not in html
    assert len(html) > 20000 and "__RR_DATA__" not in html
    click("issue")
    bilingual("issue")
    assert page.inner_text("#frameBadge") == "#4"
    click("hold")
    fill("fps", 12)
    fill("output", p / "提前.mp4")
    click("preview")
    page.wait_for_selector("#result")
    assert (p / "提前.mp4").exists()
    if len(sys.argv) > 1:

        def approve(name):
            page.wait_for_selector("#approveBox", timeout=60000)
            snap(name)
            click("ackPlan")
            click("apply")
            page.wait_for_selector("#jobBox")
            page.wait_for_selector("#stopJob", state="hidden", timeout=150000)
            print(page.inner_text("#jobDetail"), flush=True)

        click("tabMerge")
        fill("source", p / "from_other_machine")
        click("merge")
        approve("merge-plan")
        click("scan")
        page.wait_for_selector("#still")
        bilingual("merged")
        click("tabPlan")
        fill("project", p / "recovery_demo.blend")
        page.locator(".extras summary").click()
        page.select_option("#device", "CPU")
        click("plan")
        approve("render-plan")
        click("useFolder")
        page.wait_for_selector("#still")
        fill("parent", p)
        click("assemble")
        approve("copy-plan")
        click("useFolder")
        page.wait_for_selector("#still")
        click("verify")
        page.locator("#verified").filter(has_text="12/12").wait_for()
        snap("built")
        assert page.inner_text("#good") == "12"
        click("lang")
        snap("english")
        fill("output", p / "final.mp4")
        click("preview")
        page.wait_for_selector("#result")
        assert (p / "final.mp4").exists()
        drive = p / "destination"
        drive.mkdir()
        fill("folder", p / "frames")
        assert page.input_value("#width") == ""
        assert page.input_value("#project") == ""
        assert page.input_value("#fps") == "24"
        fill("pattern", "shot_####.png")
        fill("end", 12)
        page.locator("#advanced summary").click()
        fill("settle_seconds", 0)
        page.locator("#advanced summary").click()
        click("scan")
        page.wait_for_selector("#still")
        click("tabTransfer")
        fill("drive", drive)
        fill("diskFloor", 0)
        click("transfer")
        approve("drive-plan")
        click("useFolder")
        page.wait_for_selector("#still")
        assert page.input_value("#folder") == str(drive)
        assert page.inner_text("#good") == "11"
        assert page.inner_text("#ranges") == "4"
        snap("drive-scan")
    assert not errors, errors
    browser.close()
    server.shutdown()
