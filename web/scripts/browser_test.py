#!/usr/bin/env python3
"""Browser automation evidence for the Entropy42 website.

Serves web/dist over local HTTP, drives headless Chrome via the DevTools Protocol, and
for every page at three viewports (390x844, 834x1112, 1440x900):

* saves a screenshot to web/screenshots/<viewport>-<page>.png
* records console errors and uncaught page exceptions

On the Playground it additionally *drives the real UI* -- typing into the Monaco editor,
pasting a file-shaped CSV with quoted fields, switching the output format, reading the
token panels, the round-trip verdict, large integers and the copy-full-prompt button --
and records a screenshot of each interaction.

Writes the tally to web/screenshots/console_errors.json and exits non-zero if any page
logged an error, failed to load, or failed an interaction assertion.

Requires: google-chrome (or chromium), the `websocket-client` package.
"""
from __future__ import annotations

import base64
import functools
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import websocket

WEB = Path(__file__).resolve().parents[1]
DIST = WEB / "dist"
SHOTS = WEB / "screenshots"
PORT = 8768

VIEWPORTS = [
    ("mobile", 390, 844),
    ("tablet", 834, 1112),
    ("desktop", 1440, 900),
]
PAGES = [
    ("home", "/#/"),
    ("playground", "/#/playground"),
    ("benchmarks", "/#/benchmarks"),
    ("docs", "/#/docs"),
]

# --- inputs driven through the real UI -------------------------------------------------

JSON_INPUT = json.dumps([
    {"id": 1, "name": "Alice", "status": "active", "score": 92.5},
    {"id": 2, "name": "Bob", "status": "inactive", "score": 67.3},
    {"id": 3, "name": "Carol", "status": "active", "score": 88.1},
], indent=2)

# A file-shaped paste: quoted fields containing the delimiter, an escaped quote, an empty
# field and a trailing newline.
QUOTED_CSV = (
    'id,name,note,score\r\n'
    '1,"Alice, the admin","she said ""hi""",92.5\r\n'
    '2,Bob,,67.3\r\n'
    '3,"Carol, Jr.","line one\nline two",88.1\r\n'
)

BIG_INT_INPUT = json.dumps([
    {"id": 9007199254740993},
    {"id": 18446744073709551615},
    {"id": -9007199254740993},
])

# Setting a React-controlled input needs the native setter, or React ignores the change.
SET_VALUE_JS = """
(sel, value) => {
  const el = document.querySelector(sel);
  if (!el) throw new Error('no element ' + sel);
  const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype
    : el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
    : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
  return true;
}
"""


class _Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # silence request logging
        pass


def serve():
    handler = functools.partial(_Handler, directory=str(DIST))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.next_id = 0
        self.events: list[dict] = []

    def send(self, method, params=None, timeout=20):
        self.next_id += 1
        cmd_id = self.next_id
        self.ws.send(json.dumps({"id": cmd_id, "method": method, "params": params or {}}))
        self.ws.settimeout(timeout)
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == cmd_id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)

    def drain(self, seconds=0.4):
        """Collect any events queued during the wait window."""
        self.ws.settimeout(seconds)
        try:
            while True:
                self.events.append(json.loads(self.ws.recv()))
        except (websocket.WebSocketTimeoutException, TimeoutError):
            pass

    def evaluate(self, expr, await_promise=False):
        res = self.send("Runtime.evaluate", {
            "expression": expr,
            "returnByValue": True,
            "awaitPromise": await_promise,
        })
        if "exceptionDetails" in res:
            details = res["exceptionDetails"]
            text = details.get("exception", {}).get("description") or details.get("text", "")
            raise RuntimeError(f"evaluate failed: {text}")
        return res.get("result", {}).get("value")

    def click(self, selector):
        """A real mouse click, so buttons that need user activation work."""
        box = self.evaluate(
            f"(() => {{ const el = document.querySelector({json.dumps(selector)});"
            " if (!el) throw new Error('no element ' + " + json.dumps(selector) + ");"
            " const r = el.getBoundingClientRect();"
            " return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()"
        )
        for kind in ("mousePressed", "mouseReleased"):
            self.send("Input.dispatchMouseEvent", {
                "type": kind, "x": box["x"], "y": box["y"],
                "button": "left", "clickCount": 1,
            })

    def type_into_monaco(self, text, select_all_first=True):
        """Focus the editor and type/paste ``text`` through real input events."""
        focused = self.evaluate(
            "(() => { const ta = document.querySelector('.monaco-editor textarea.inputarea');"
            " if (!ta) return false; ta.focus(); return document.activeElement === ta; })()"
        )
        if not focused:
            raise RuntimeError("Monaco input area not focusable")
        if select_all_first:
            mod = 2 if _is_mac() else 4  # Meta on macOS, Control elsewhere
            for kind in ("keyDown", "keyUp"):
                self.send("Input.dispatchKeyEvent", {
                    "type": kind, "key": "a", "code": "KeyA",
                    "windowsVirtualKeyCode": 65, "nativeVirtualKeyCode": 65,
                    "modifiers": mod,
                })
        # A few literal keystrokes first: this proves the editor accepts typed keys, not
        # just a synthetic paste.
        self.send("Input.dispatchKeyEvent", {
            "type": "keyDown", "key": "x", "code": "KeyX",
            "windowsVirtualKeyCode": 88, "nativeVirtualKeyCode": 88, "text": "x",
        })
        self.send("Input.dispatchKeyEvent", {
            "type": "keyUp", "key": "x", "code": "KeyX",
            "windowsVirtualKeyCode": 88, "nativeVirtualKeyCode": 88,
        })
        self.send("Input.insertText", {"text": text})

    def errors_since(self, events):
        errors = []
        for event in events:
            method = event.get("method", "")
            if method == "Runtime.exceptionThrown":
                exc = event["params"]["exceptionDetails"]
                text = exc.get("exception", {}).get("description") or exc.get("text", "")
                errors.append({"kind": "exception", "text": str(text)[:300]})
            elif method == "Runtime.consoleAPICalled" and event["params"].get("type") == "error":
                args = event["params"].get("args", [])
                text = " ".join(str(a.get("value", a.get("description", ""))) for a in args)
                errors.append({"kind": "console.error", "text": text[:300]})
            elif method == "Log.entryAdded":
                entry = event["params"]["entry"]
                if entry.get("level") == "error":
                    errors.append({"kind": "log", "text": str(entry.get("text", ""))[:300]})
        return errors


def _is_mac():
    import sys
    return sys.platform == "darwin"


def find_page_target(port):
    for _ in range(20):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as resp:
                targets = json.loads(resp.read().decode())
            for target in targets:
                if target.get("type") == "page":
                    return target["webSocketDebuggerUrl"]
        except Exception:
            pass
        time.sleep(0.5)
    return None


def wait_for(cdp, expr, timeout=15.0, interval=0.15):
    """Poll a JS predicate until it is truthy."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if cdp.evaluate(expr):
                return True
        except RuntimeError:
            pass
        time.sleep(interval)
    return False


def shot(cdp, name):
    SHOTS.mkdir(exist_ok=True)
    result = cdp.send("Page.captureScreenshot", {"format": "png"})
    path = SHOTS / name
    path.write_bytes(base64.b64decode(result["data"]))
    return path


# --- Playground interaction -------------------------------------------------------------

def read_tokens(cdp):
    """The three token figures and the ratio, straight off the page."""
    return cdp.evaluate(
        "(() => { const t = (id) => { const el = document.querySelector(`[data-testid=\"${id}\"]`);"
        " return el ? el.textContent.trim() : null; };"
        " return { payload: t('payload-tokens'), source: t('source-tokens'),"
        " prompt: t('prompt-tokens'), ratio: t('ratio'), format: t('chosen-format'),"
        " roundTrip: t('round-trip'), output: (document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent };"
        " })()"
    )


def drive_playground(cdp, vp_name, base, report):
    """Exercise the Playground UI; appends to report['interaction'] and returns errors."""
    checks: list[dict] = []

    def check(name, passed, detail=""):
        checks.append({"viewport": vp_name, "check": name, "passed": bool(passed), "detail": str(detail)[:200]})

    errors_before = len(cdp.events)

    cdp.send("Page.navigate", {"url": base + "/#/playground"})
    if not wait_for(cdp, "!!document.querySelector('.monaco-editor')"):
        check("monaco-rendered", False, "no .monaco-editor within 15 s")
    else:
        check("monaco-rendered", True)
    if not wait_for(cdp, "!!document.querySelector('[data-testid=\"token-panel\"]')"):
        check("auto-optimise", False, "no result panel within 20 s")
        return checks
    check("auto-optimise", True)
    cdp.drain(seconds=0.6)
    shot(cdp, f"{vp_name}-playground.png")

    # --- token panels show real counts, not "unavailable" ---
    tok = read_tokens(cdp)
    for key in ("payload", "source", "prompt"):
        value = tok.get(key)
        real = value is not None and value.isdigit() and int(value.replace(",", "")) > 0
        check(f"tokens-{key}", real, f"panel reads {value!r}")
    check("ratio", (tok.get("ratio") or "").endswith("x"), f"ratio reads {tok.get('ratio')!r}")
    check("round-trip-exact", "exactly" in (tok.get("roundTrip") or ""), tok.get("roundTrip"))

    # --- Monaco typing ---
    try:
        cdp.type_into_monaco(JSON_INPUT)
    except RuntimeError as exc:
        check("monaco-typing", False, str(exc))
    else:
        typed_ok = wait_for(
            cdp,
            "(document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent || ''"
            ".includes('@e42csv v=2')",
            timeout=12,
        )
        check("monaco-typing", typed_ok, "editor did not accept typed input")
    cdp.drain(seconds=0.5)
    shot(cdp, f"{vp_name}-playground-typed.png")

    # --- copy full prompt ---
    try:
        cdp.click("[data-testid=\"copy-full-prompt\"]")
        time.sleep(0.3)
        clip = cdp.evaluate("navigator.clipboard.readText()", await_promise=True)
        check("copy-full-prompt", bool(clip) and "<data>" not in clip and len(clip) > 20,
              f"clipboard holds {len(clip or '')} chars")
    except RuntimeError as exc:
        check("copy-full-prompt", False, str(exc))

    # --- format selection ---
    try:
        cdp.send("Runtime.evaluate", {
            "expression": f"({SET_VALUE_JS})('#output-format', 'csv')",
            "returnByValue": True,
        })
    except RuntimeError as exc:
        check("format-selection", False, str(exc))
    else:
        ok = wait_for(cdp, "(document.querySelector('[data-testid=\"chosen-format\"]') || {}).textContent === 'csv'",
                      timeout=12)
        check("format-selection", ok, "output format did not change to csv")
    cdp.drain(seconds=0.4)
    shot(cdp, f"{vp_name}-playground-format.png")

    # back to auto for the remaining checks
    cdp.send("Runtime.evaluate", {
        "expression": f"({SET_VALUE_JS})('#output-format', 'auto')",
        "returnByValue": True,
    })
    time.sleep(0.4)

    # --- a file-shaped quoted CSV paste ---
    try:
        cdp.evaluate(
            "(() => { const btns = [...document.querySelectorAll('[aria-labelledby=\"input-format-label\"] button')];"
            " const b = btns.find(x => x.textContent.trim() === 'CSV'); if (!b) throw new Error('no CSV button');"
            " b.click(); return true; })()"
        )
    except RuntimeError as exc:
        check("csv-format-button", False, str(exc))
    else:
        check("csv-format-button", True)
    time.sleep(0.3)
    try:
        cdp.type_into_monaco(QUOTED_CSV)
    except RuntimeError as exc:
        check("quoted-csv", False, str(exc))
    else:
        tok2 = wait_for(cdp, "((document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent || '').includes('Alice, the admin')", timeout=12)
        check("quoted-csv", tok2, "quoted field with a comma did not survive the round trip")
    cdp.drain(seconds=0.5)
    shot(cdp, f"{vp_name}-playground-csv.png")

    # --- ragged rows are reported, not guessed ---
    try:
        cdp.type_into_monaco("a,b,c\n1,2\n")
        ok = wait_for(cdp, "!!document.querySelector('[data-testid=\"encode-error\"]')", timeout=12)
        text = cdp.evaluate("((document.querySelector('[data-testid=\"encode-error\"]') || {}).textContent || '')")
        check("ragged-csv-error", ok and "fields" in text, text or "no error shown")
    except RuntimeError as exc:
        check("ragged-csv-error", False, str(exc))

    # --- large integers survive exactly ---
    try:
        cdp.evaluate(
            "(() => { const btns = [...document.querySelectorAll('[aria-labelledby=\"input-format-label\"] button')];"
            " const b = btns.find(x => x.textContent.trim() === 'JSON'); if (!b) throw new Error('no JSON button');"
            " b.click(); return true; })()"
        )
        time.sleep(0.3)
        cdp.type_into_monaco(BIG_INT_INPUT)
        ok = wait_for(
            cdp,
            "((document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent || '')"
            ".includes('18446744073709551615')",
            timeout=12,
        )
        body = cdp.evaluate("((document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent || '')")
        check("large-integers", ok and "9007199254740993" in body and "-9007199254740993" in body,
              body[:160])
    except RuntimeError as exc:
        check("large-integers", False, str(exc))
    cdp.drain(seconds=0.5)
    shot(cdp, f"{vp_name}-playground-bigint.png")

    report["interaction"].extend(checks)
    return cdp.errors_since(cdp.events[errors_before:])


def main():
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not chrome:
        raise SystemExit("no chrome/chromium binary found")
    if not DIST.joinpath("index.html").exists():
        raise SystemExit("web/dist is missing; run `cd web && npm run build` first")

    SHOTS.mkdir(exist_ok=True)
    httpd = serve()
    user_data = tempfile.mkdtemp(prefix="e42-chrome-")
    port = 9222
    proc = subprocess.Popen(
        [
            chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--disable-dev-shm-usage", f"--remote-debugging-port={port}",
            f"--user-data-dir={user_data}", "--window-size=1440,900", "about:blank",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = find_page_target(port)
        if not ws_url:
            raise SystemExit("chrome did not expose the DevTools endpoint")
        ws = websocket.create_connection(ws_url, suppress_origin=True)
        cdp = CDP(ws)
        cdp.send("Page.enable")
        cdp.send("Runtime.enable")
        cdp.send("Log.enable")
        base = f"http://127.0.0.1:{PORT}"
        try:
            cdp.send("Browser.grantPermissions", {
                "origin": base,
                "permissions": ["clipboard-read", "clipboard-write", "clipboard-sanitized-write"],
            })
        except RuntimeError:
            pass  # clipboard assertions then report what they could read

        report = {"console_errors": [], "pages_checked": 0, "screenshots": [], "interaction": []}

        for vp_name, width, height in VIEWPORTS:
            cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": height, "deviceScaleFactor": 1,
                "mobile": width < 500,
            })
            for page_name, route in PAGES:
                if page_name == "playground":
                    cdp.events.clear()
                    errs = drive_playground(cdp, vp_name, base, report)
                    for err in errs:
                        err.update({"page": "playground", "viewport": vp_name})
                    report["console_errors"].extend(errs)
                    report["pages_checked"] += 1
                    report["screenshots"].append(f"screenshots/{vp_name}-playground.png")
                    print(f"  {vp_name:8s} {page_name:11s} errors={len(errs)} -> {vp_name}-playground*.png")
                    continue

                url = base + route
                cdp.events.clear()
                cdp.send("Page.navigate", {"url": url})
                cdp.drain(seconds=1.2)
                # give hash-routed React a moment to settle, then drain again
                time.sleep(0.3)
                cdp.drain(seconds=0.3)

                errors = cdp.errors_since(list(cdp.events))
                shot_path = shot(cdp, f"{vp_name}-{page_name}.png")
                report["screenshots"].append(str(shot_path.relative_to(WEB.parent)))
                report["pages_checked"] += 1
                if errors:
                    for err in errors:
                        err.update({"page": page_name, "viewport": vp_name})
                    report["console_errors"].extend(errors)
                print(f"  {vp_name:8s} {page_name:11s} errors={len(errors)} -> {shot_path.name}")

        ws.close()
        summary = SHOTS / "console_errors.json"
        summary.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
        total = len(report["console_errors"])
        failed = [c for c in report["interaction"] if not c["passed"]]
        print(f"\n{report['pages_checked']} page loads, {total} console/page errors, "
              f"{len(report['screenshots'])} screenshots in {SHOTS}")
        print(f"{len(report['interaction'])} interaction checks, {len(failed)} failed")
        for err in report["console_errors"]:
            print(f"  ERROR [{err['viewport']}/{err['page']}] {err['kind']}: {err['text']}")
        for c in failed:
            print(f"  FAILED [{c['viewport']}] {c['check']}: {c['detail']}")
        return 1 if (total or failed) else 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        httpd.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())