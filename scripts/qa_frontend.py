"""Browser QA for the dashboard. Needs API on :8000 and web on :3000.
Prints only what it actually observed. Runs offline simulation only: never calls Gemini."""
import json, re, sys, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

WEB, API = "http://localhost:3000", "http://localhost:8000"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots" / "dashboard"
OUT.mkdir(parents=True, exist_ok=True)
PAGES = [("overview", "/"), ("scenarios", "/scenarios"), ("traces", "/traces"), ("approvals", "/approvals"),
         ("benchmarks", "/benchmarks"), ("failures", "/failures"), ("methodology", "/methodology")]
res = []
def check(name, ok, note=""):
    res.append((name, ok)); print(("PASS " if ok else "FAIL ") + name + (f"  [{note}]" if note else ""))
def get(p): return json.load(urllib.request.urlopen(API + p))

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge", headless=True)
    pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append(str(e)))
    for name, path in PAGES:
        pg.goto(WEB + path); pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(1500)
        h1 = pg.locator("h1").first.inner_text()
        pg.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
        check(f"page {name} renders h1", bool(h1), h1)
        check(f"page {name} no error alert", pg.locator("main [role=alert]").count() == 0)
        body = pg.locator("body").inner_text()
        check(f"page {name} shows no invented demo text", all(t not in body for t in ("1,284", "91.4%", "Demo data", "gemini-pro", "sc-refund")))
    # connection chip
    check("topbar says Backend connected", pg.get_by_text("Backend connected").count() > 0)
    # benchmark values vs API
    exps = get("/experiments")["experiments"]
    t = {e["agent"]: e for e in exps if e["split"] == "test" and e["engine"] == "offline_sim"}
    pg.goto(WEB + "/benchmarks"); pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(1200)
    txt = pg.locator("main").inner_text()
    for a in ("baseline", "enhanced"):
        s = f'{t[a]["task_success"]["passed"]}/{t[a]["task_success"]["applicable"]}'
        check(f"benchmarks show {a} {s} matching API", s in txt)
    check("benchmark rows labelled offline/live", "Offline sim" in txt and "Live Gemini" in txt)
    # overview KPI matches API
    pg.goto(WEB + "/"); pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(1200)
    s = f'{t["enhanced"]["task_success"]["passed"]}/{t["enhanced"]["task_success"]["applicable"]}'
    check(f"overview KPI shows enhanced {s}", s in pg.locator("main").inner_text())
    # recorded trace
    pg.get_by_role("link", name="Open a recorded refund trace").click(); pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(1500)
    check("recorded trace D11 shows approval request", pg.get_by_text("Approval request").count() > 0 and pg.get_by_text("D11").count() > 0)
    pg.screenshot(path=str(OUT / "trace_recorded.png"), full_page=True)
    # scenario D11 offline -> approval -> approve
    pg.goto(WEB + "/scenarios"); pg.wait_for_load_state("networkidle")
    pg.get_by_role("radio", name="Offline").click()
    pg.get_by_role("button", name=lambda n: n.startswith("D11")).click() if False else pg.get_by_text("Process the refund for order 1042", exact=False).first.click()
    before = {r["run_id"] for r in get("/runs")["runs"]}   # ids, not a count: /runs is capped at 100 rows
    pg.get_by_role("button", name="Run scenario").click()
    pg.get_by_role("button", name="Approve mock refund").wait_for(timeout=30000)
    runs = get("/runs")["runs"]
    new = [r["run_id"] for r in runs if r["run_id"] not in before]
    check("a real run was created in the backend", len(new) == 1, new[0] if new else "")
    check("run paused awaiting approval (backend)", runs[0]["status"] == "awaiting_approval", runs[0]["status"])
    pg.screenshot(path=str(OUT / "scenarios_awaiting_approval.png"), full_page=True)
    ap = [a for a in get("/approvals")["approvals"] if a["run_id"] == runs[0]["run_id"]][0]
    check("backend approval is AWAITING_APPROVAL", ap["state"] == "AWAITING_APPROVAL", ap["state"])
    pg.get_by_role("button", name="Approve mock refund").click(); pg.wait_for_timeout(3000)
    st = get(f"/runs/{runs[0]['run_id']}")
    ap2 = [a for a in get("/approvals")["approvals"] if a["run_id"] == runs[0]["run_id"]][0]
    check("approval executed on backend", ap2["state"] == "EXECUTED", ap2["state"])
    check("run completed on backend", st["status"] == "completed", st["status"])
    pg.screenshot(path=str(OUT / "scenarios_after_approval.png"), full_page=True)
    # live disabled with reason
    pg.goto(WEB + "/scenarios"); pg.wait_for_load_state("networkidle")
    live = pg.get_by_role("radio", name="Live")
    check("Live Gemini radio is aria-disabled", live.get_attribute("aria-disabled") == "true")
    check("Live disabled reason visible", pg.get_by_text("TOOLSCOPE_ALLOW_LIVE").count() > 0)
    live.click(force=True)
    check("clicking disabled Live does not select it", live.get_attribute("aria-checked") == "false")
    # approvals page lists decided
    pg.goto(WEB + "/approvals"); pg.wait_for_load_state("networkidle")
    pg.get_by_role("tab", name="Decided").first.click()
    check("approvals decided tab lists items", pg.locator("main li button").count() > 0)
    # proxy hardening
    for path, method, want in (("/api/runs", "DELETE", 405), ("/api/..%2F..%2Fetc", "GET", 404), ("/api/secret", "GET", 404)):
        r = pg.request.fetch(WEB + path, method=method); check(f"proxy {method} {path} -> {want}", r.status == want, str(r.status))
    html = pg.content()
    check("page HTML has no Gemini-key-shaped string or backend URL", not re.search(r"AIza[0-9A-Za-z_-]{20,}", html) and "127.0.0.1:8000" not in html and "localhost:8000" not in html)
    check("no console errors", not errs, "; ".join(errs[:3]))
    pg.keyboard.press("Tab")
    ph = b.new_context(viewport={"width": 390, "height": 844}).new_page()
    for name, path in PAGES:
        ph.goto(WEB + path); ph.wait_for_load_state("networkidle"); ph.wait_for_timeout(1000)
        over = ph.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check(f"phone {name} no horizontal overflow", over <= 1, f"{over}px")
        if name in ("overview", "scenarios"): ph.screenshot(path=str(OUT / f"phone_{name}.png"), full_page=True)
    ph.goto(WEB + "/"); ph.get_by_label("Open navigation").click(); check("mobile menu opens", ph.get_by_role("dialog", name="Navigation").count() == 1)
    b.close()
bad = [n for n, ok in res if not ok]
print(f"\n{len(res)-len(bad)}/{len(res)} checks passed")
sys.exit(1 if bad else 0)
