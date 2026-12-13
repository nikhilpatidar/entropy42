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
import socket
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
TEMP_DIR = Path(tempfile.mkdtemp(prefix="e42-browser-inputs-"))


def free_port() -> int:
    """A port the OS has free right now.

    Hard-coding one means a second run of this script -- or anything else on the machine --
    fails to bind instead of running side by side, which is a miserable way to find out the
    test is broken.
    """
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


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

# Typed into the editor as one line: Monaco's EditContext applies its own indentation to a
# multi-line insertion, so the typed case stays single-line and the multi-line, file-shaped
# case goes through the picker instead.
JSON_INPUT = json.dumps(
    [{"id": 7, "name": "Nadia", "status": "active", "score": 12.5}],
    separators=(",", ":"),
)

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


def serve(port: int):
    handler = functools.partial(_Handler, directory=str(DIST))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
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
        # Scroll it into view first: at 390px wide the buttons sit below the fold, and a
        # click at an off-screen coordinate lands on nothing. The page asks for smooth
        # scrolling, so the scroll is asked for instantly and the position is waited for --
        # measuring mid-animation clicks a coordinate the button has already left.
        sel = json.dumps(selector)
        self.evaluate(
            f"(() => {{ const el = document.querySelector({sel});"
            f" if (!el) throw new Error('no element ' + {sel});"
            f" el.scrollIntoView({{block: 'center', behavior: 'instant'}}); return true; }})()"
        )
        box = self.wait_for_centre(sel)
        for kind in ("mousePressed", "mouseReleased"):
            self.send("Input.dispatchMouseEvent", {
                "type": kind, "x": box["x"], "y": box["y"],
                "button": "left", "clickCount": 1,
            })

    def wait_for_centre(self, selector: str, timeout: float = 2.0) -> dict:
        """The element's centre, once it has stopped moving."""
        expr = (
            f"(() => {{ const el = document.querySelector({selector});"
            " if (!el) throw new Error('no element " + selector + "');"
            " const r = el.getBoundingClientRect();"
            " return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()"
        )
        deadline = time.time() + timeout
        previous = None
        while time.time() < deadline:
            box = self.evaluate(expr)
            if previous is not None and box == previous:
                return box
            previous = box
            time.sleep(0.1)
        return box

    def focus_monaco(self):
        """Click into the editor so Monaco's own input target has the caret.

        Monaco 0.58 puts the caret in a native EditContext, not in a textarea: focusing the
        hidden textarea by hand leaves the editor deaf to key events, so the click is what
        makes typing work.
        """
        # Pick a point on the text itself. Monaco paints its line-number and decoration
        # margins inside .monaco-editor, and a click there scrolls without placing a caret,
        # so the point has to hit-test against .view-lines rather than the editor box.
        box = self.evaluate(
            "(() => { const v = document.querySelector('.monaco-editor .view-lines');"
            " if (!v) throw new Error('no editor view');"
            " v.scrollIntoView({block: 'center', behavior: 'instant'});"
            " const r = v.getBoundingClientRect();"
            " const pts = [[r.x + 12, r.y + 8], [r.x + r.width / 2, r.y + r.height / 2],"
            " [r.x + 12, r.y + 8 + 19], [r.x + r.width / 2, r.y + 40]];"
            " for (const [x, y] of pts) {"
            " if (x < 0 || y < 0 || x > window.innerWidth || y > window.innerHeight) continue;"
            " const hit = document.elementFromPoint(x, y);"
            " if (hit && v.contains(hit)) return { x: x, y: y }; }"
            " throw new Error('no clickable point on the editor text'); })()"
        )
        for kind in ("mousePressed", "mouseReleased"):
            self.send("Input.dispatchMouseEvent", {
                "type": kind, "x": box["x"], "y": box["y"],
                "button": "left", "clickCount": 1,
            })
        time.sleep(0.2)
        active = self.evaluate("document.activeElement ? document.activeElement.className : ''")
        if "edit-context" not in str(active):
            raise RuntimeError(f"editor did not take the caret (focus is on {active!r})")

    def select_all_in_monaco(self):
        """Ctrl+A (Cmd+A on macOS) inside the editor."""
        mod = 4 if _is_mac() else 2  # CDP modifier bits: 2 = Ctrl, 4 = Meta
        for kind in ("keyDown", "keyUp"):
            self.send("Input.dispatchKeyEvent", {
                "type": kind, "key": "a", "code": "KeyA",
                "windowsVirtualKeyCode": 65, "nativeVirtualKeyCode": 65,
                "modifiers": mod,
            })
        time.sleep(0.15)

    def type_into_monaco(self, text, select_all_first=True):
        """Focus the editor and type ``text`` through real input events.

        The buffer is cleared with a real Backspace keystroke and then filled by an
        insertion: `Input.insertText` inserts at the caret and leaves a standing
        selection alone, so clearing it first is what makes the result exact.
        """
        self.focus_monaco()
        if select_all_first:
            self.select_all_in_monaco()
            self.send("Input.dispatchKeyEvent", {
                "type": "keyDown", "key": "Backspace", "code": "Backspace",
                "windowsVirtualKeyCode": 8, "nativeVirtualKeyCode": 8,
            })
            self.send("Input.dispatchKeyEvent", {
                "type": "keyUp", "key": "Backspace", "code": "Backspace",
                "windowsVirtualKeyCode": 8, "nativeVirtualKeyCode": 8,
            })
            time.sleep(0.15)
        # One character goes through the keyboard, the rest is inserted: both paths are
        # exercised, and the buffer ends up holding exactly ``text``.
        head, rest = text[:1], text[1:]
        if head and head.isalnum():
            code = f"Key{head.upper()}" if head.isalpha() else f"Digit{head}"
            vk = ord(head.upper())
            self.send("Input.dispatchKeyEvent", {
                "type": "keyDown", "key": head, "code": code,
                "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk, "text": head,
            })
            self.send("Input.dispatchKeyEvent", {
                "type": "keyUp", "key": head, "code": code,
                "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk,
            })
        else:
            rest = text
        if rest:
            self.send("Input.insertText", {"text": rest})

    def upload_file(self, selector, path):
        """Choose a file through the real file input, without a file dialog."""
        doc = self.send("DOM.getDocument", {"depth": -1, "pierce": True})
        node = self.send("DOM.querySelector", {
            "nodeId": doc["root"]["nodeId"], "selector": selector,
        })
        node_id = node.get("nodeId")
        if not node_id:
            raise RuntimeError(f"no element for {selector}")
        self.send("DOM.setFileInputFiles", {"files": [path], "nodeId": node_id})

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


def wait_devtools_port(user_data: str, timeout: float = 20.0) -> int:
    """The port Chrome picked for itself.

    Started with `--remote-debugging-port=0`, Chrome chooses a free port and writes it to
    the first line of `DevToolsActivePort` in its profile directory.
    """
    path = Path(user_data) / "DevToolsActivePort"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            return int(path.read_text().splitlines()[0])
        except (OSError, ValueError, IndexError):
            time.sleep(0.2)
    raise SystemExit("chrome never wrote DevToolsActivePort")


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


def write_temp(name, text):
    """A file to choose through the picker, written with the exact bytes given."""
    path = TEMP_DIR / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def drive_playground(cdp, vp_name, base, report):
    """Exercise the Playground UI; appends checks to report['interaction'] and returns errors."""
    checks: list[dict] = []

    def check(name, passed, detail=""):
        checks.append({"viewport": vp_name, "check": name, "passed": bool(passed), "detail": str(detail)[:200]})

    def finish():
        report["interaction"].extend(checks)
        return cdp.errors_since(cdp.events[errors_before:])

    errors_before = len(cdp.events)

    # A blank page first: the second viewport would otherwise re-navigate to a URL that
    # differs only in its hash, and drive a Playground left over from the previous round.
    cdp.send("Page.navigate", {"url": "about:blank"})
    cdp.drain(seconds=0.2)
    cdp.send("Page.navigate", {"url": base + "/#/playground"})
    if not wait_for(cdp, "!!document.querySelector('.monaco-editor')"):
        check("monaco-rendered", False, "no .monaco-editor within 15 s")
        return finish()
    check("monaco-rendered", True)
    if not wait_for(cdp, "!!document.querySelector('[data-testid=\"token-panel\"]')", timeout=25):
        check("auto-optimise", False, "no result panel within 25 s")
        err = cdp.evaluate("((document.querySelector('[data-testid=\"encode-error\"]') || {}).textContent || '')")
        busy = cdp.evaluate("((document.querySelector('[data-testid=\"busy\"]') || {}).textContent || '')")
        errs = cdp.errors_since(cdp.events[errors_before:])
        errs.append({"kind": "interaction", "text": f"no result panel; error={err!r} busy={busy!r}"})
        report["interaction"].extend(checks)
        return errs
    check("auto-optimise", True)
    cdp.drain(seconds=0.6)
    shot(cdp, f"{vp_name}-playground.png")

    # --- token panels show real counts, not "unavailable" ---
    tok = read_tokens(cdp)
    for key in ("payload", "source", "prompt"):
        value = tok.get(key)
        # toLocaleString('en-US') separates thousands with U+2009, not a comma.
        digits = (value or "").replace(",", "").replace("\u2009", "")
        real = digits.isdigit() and int(digits) > 0
        check(f"tokens-{key}", real, f"panel reads {value!r}")
    check("ratio", (tok.get("ratio") or "").endswith("x"), f"ratio reads {tok.get('ratio')!r}")
    check("round-trip-exact", "exactly" in (tok.get("roundTrip") or ""), tok.get("roundTrip"))

    # --- Monaco typing: the buffer must hold exactly what was typed, not the old text ---
    try:
        cdp.type_into_monaco(JSON_INPUT)
    except RuntimeError as exc:
        check("monaco-typing", False, str(exc))
    else:
        typed_ok = wait_for(
            cdp,
            "((document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent || '')"
            ".includes('Nadia')",
            timeout=12,
        )
        body = cdp.evaluate("((document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent || '')")
        # 'Alice' was in the buffer before typing: if it is still there, the typing
        # appended instead of replacing.
        check("monaco-typing", typed_ok and "Alice" not in body, body[:160])
    cdp.drain(seconds=0.5)
    shot(cdp, f"{vp_name}-playground-typed.png")

    # --- question, then the assembled prompt ---
    before = cdp.evaluate(
        "((document.querySelector('[data-testid=\"prompt-tokens\"]') || {}).textContent || '')"
    )
    try:
        cdp.evaluate(f"({SET_VALUE_JS})('#question', 'How many users are active?')")
    except RuntimeError as exc:
        check("question-input", False, str(exc))
    else:
        changed = wait_for(
            cdp,
            "((document.querySelector('[data-testid=\"prompt-tokens\"]') || {}).textContent || '') !== "
            + json.dumps(before),
            timeout=12,
        )
        check("question-input", changed, "the prompt token count did not move after a question was asked")

    # --- copy full prompt: payload, legend and question in one clipboard read ---
    try:
        cdp.click("[data-testid=\"copy-full-prompt\"]")
        # The write is asynchronous and refused outright while the document is not focused,
        # so wait for the clipboard to hold the prompt rather than sampling it once.
        clip = ""
        deadline = time.time() + 3
        while time.time() < deadline:
            time.sleep(0.2)
            clip = cdp.evaluate("navigator.clipboard.readText()", await_promise=True) or ""
            if "How many users are active?" in clip:
                break
        wanted = ("@e42csv" in clip or "ANSWER:" in clip) and "How many users are active?" in clip
        check("copy-full-prompt", wanted and len(clip) > 20,
              f"{len(clip)} chars copied, payload={'@e42csv' in clip} answer={'ANSWER:' in clip}")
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

    # --- a file-shaped CSV, chosen through the file picker ---
    # Minified JSON is requested first so the payload can be parsed back in the page and
    # every field checked, rather than eyeballed as text.
    cdp.evaluate(f"({SET_VALUE_JS})('#output-format', 'json')")
    time.sleep(0.4)
    csv_path = write_temp("people.csv", QUOTED_CSV)
    try:
        cdp.upload_file("input[type=file]", csv_path)
    except RuntimeError as exc:
        check("csv-file-upload", False, str(exc))
    else:
        parsed = wait_for(
            cdp,
            "(() => { const el = document.querySelector('[data-testid=\"payload-output\"]');"
            " return !!el && el.textContent.includes('Alice, the admin'); })()",
            timeout=12,
        )
        rows = None
        if parsed:
            rows = cdp.evaluate(
                "(() => { const el = document.querySelector('[data-testid=\"payload-output\"]');"
                " try { return JSON.parse(el.textContent); } catch { return null; } })()"
            )
        expected_note = rows[2]["note"] if rows else None
        ok = bool(rows) and len(rows) == 3
        if ok:
            ok = rows[0]["name"] == "Alice, the admin" and rows[0]["note"] == 'she said "hi"'
            ok = ok and rows[1]["note"] is None and rows[1]["score"] == 67.3
            # An embedded newline inside a quoted field must survive as the file had it.
            ok = ok and expected_note == "line one\nline two"
            ok = ok and rows[0]["id"] == 1 and isinstance(rows[0]["score"], float)
            detail = json.dumps(rows, ensure_ascii=False)[:180]
        check("csv-file-upload", ok, detail or "the quoted CSV did not parse into the expected rows")
    cdp.drain(seconds=0.5)
    shot(cdp, f"{vp_name}-playground-csv.png")

    # --- ragged rows are reported, not guessed ---
    ragged_path = write_temp("ragged.csv", "a,b,c\n1,2\n")
    try:
        cdp.upload_file("input[type=file]", ragged_path)
        ok = wait_for(cdp, "!!document.querySelector('[data-testid=\"encode-error\"]')", timeout=12)
        text = cdp.evaluate("((document.querySelector('[data-testid=\"encode-error\"]') || {}).textContent || '')")
        check("ragged-csv-error", ok and "fields" in text, text or "no error shown")
    except RuntimeError as exc:
        check("ragged-csv-error", False, str(exc))

    # --- large integers survive exactly ---
    big_path = write_temp("bigints.json", BIG_INT_INPUT)
    try:
        cdp.upload_file("input[type=file]", big_path)
        ok = wait_for(
            cdp,
            "((document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent || '')"
            ".includes('18446744073709551615')",
            timeout=12,
        )
        body = cdp.evaluate("((document.querySelector('[data-testid=\"payload-output\"]') || {}).textContent || '')")
        verdict = cdp.evaluate("((document.querySelector('[data-testid=\"round-trip\"]') || {}).textContent || '')")
        check("large-integers",
              ok and "9007199254740993" in body and "-9007199254740993" in body and "exactly" in verdict,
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
    http_port = free_port()
    httpd = serve(http_port)
    user_data = tempfile.mkdtemp(prefix="e42-chrome-")
    proc = subprocess.Popen(
        [
            chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--disable-dev-shm-usage", "--remote-debugging-port=0",
            f"--user-data-dir={user_data}", "--window-size=1440,900", "about:blank",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = find_page_target(wait_devtools_port(user_data))
        if not ws_url:
            raise SystemExit("chrome did not expose the DevTools endpoint")
        ws = websocket.create_connection(ws_url, suppress_origin=True)
        cdp = CDP(ws)
        cdp.send("Page.enable")
        cdp.send("Runtime.enable")
        cdp.send("Log.enable")
        base = f"http://127.0.0.1:{http_port}"
        try:
            cdp.send("Browser.grantPermissions", {
                "origin": base,
                "permissions": ["clipboardReadWrite", "clipboardSanitizedWrite"],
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
