#!/usr/bin/env python3
"""Browser automation evidence for the Entropy42 website.

Serves web/dist over local HTTP, drives headless Chrome via the DevTools Protocol, and
for every page at eight viewports (320, 360, 375, 390, 412, 430, 768 and 1440 CSS px):

* saves a screenshot to web/screenshots/<viewport>-<page>.png
* records console errors and uncaught page exceptions
* asserts the layout rules from web/tests/layout_checks.py: no horizontal overflow, no
  touch target under 44x44 CSS px, no text field below 16px (iOS zoom), no panel that
  hides content it cannot scroll to, and every key control present and clickable
* exercises the mobile navigation drawer on the narrow viewports

On the Playground it additionally *drives the real UI* -- typing into the Monaco editor,
pasting a file-shaped CSV with quoted fields, switching the output format, reading the
token panels, the round-trip verdict, large integers and the copy-full-prompt button --
and records a screenshot of each interaction. On a narrow screen the editor and its
result are two tabs, and the test drives the tabs the way a reader would.

Writes the tally to web/screenshots/console_errors.json and exits non-zero if any page
logged an error, failed to load, or failed an assertion.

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
import sys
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

sys.path.insert(0, str(WEB / "tests"))
from layout_checks import (  # noqa: E402  (the path is set up above)
    KEY_CONTROLS,
    PAGES,
    PROBE_INPUT_FONT,
    PROBE_OVERFLOW,
    PROBE_TAP_TARGETS,
    PROBE_TRAPPED,
    VIEWPORTS,
    CheckList,
    check_control_reachable,
    check_input_font_sizes,
    check_no_horizontal_overflow,
    check_no_trapped_content,
    check_tap_targets,
)


def free_port() -> int:
    """A port the OS has free right now.

    Hard-coding one means a second run of this script -- or anything else on the machine --
    fails to bind instead of running side by side, which is a miserable way to find out the
    test is broken.
    """
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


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


def wait_for_scroll_settle(cdp, timeout: float = 4.0) -> None:
    """Wait until the page has stopped scrolling.

    The tab switch scrolls the result into view with a smooth animation, so a capture
    taken straight afterwards can land mid-animation: the same run then produces two
    different screenshots for the same state. Waiting for the scroll to come to rest
    makes the evidence reproducible.
    """
    deadline = time.time() + timeout
    last = None
    stable = 0
    while time.time() < deadline:
        try:
            y = cdp.evaluate("Math.round(window.scrollY)")
        except RuntimeError:
            return
        if y == last:
            stable += 1
            if stable >= 3:
                return
        else:
            stable = 0
            last = y
        time.sleep(0.1)


def scroll_to(cdp, selector: str) -> None:
    """Put an element at a known place in the viewport.

    The layout checks scroll the page around to reach each control, so where the page
    happens to rest when the capture is taken depends on the order they ran in. Asking
    for a specific element to be at the top of the viewport makes the capture the same
    every run. The element's own `scroll-margin-top` keeps the sticky header and the
    tab bar from covering it.
    """
    sel = json.dumps(selector)
    try:
        cdp.evaluate(
            f"(() => {{ const el = document.querySelector({sel});"
            " if (el) el.scrollIntoView({block: 'start', behavior: 'instant'}); return true; })()"
        )
    except RuntimeError:
        return
    wait_for_scroll_settle(cdp)


def scroll_to_top(cdp) -> None:
    """Put the page back at the top, the way a reader first meets it.

    The layout checks scroll the page around to reach each control, and the mobile-nav
    check opens and closes the drawer, so the page does not stay where it started. A
    capture of a page half-scrolled is not the evidence anybody wants.

    Scroll anchoring is switched off for the move: with it on, content that settles
    after the scroll nudges the page by a fraction of a pixel, and the text then renders
    at a different sub-pixel offset from one run to the next.
    """
    try:
        cdp.evaluate(
            "(() => { document.documentElement.style.overflowAnchor = 'none';"
            " window.scrollTo({top: 0, left: 0, behavior: 'instant'}); return true; })()"
        )
    except RuntimeError:
        return
    wait_for_scroll_settle(cdp)


# --- layout assertions ------------------------------------------------------------------

VISIBLE_JS = """
(sel) => {
  const el = document.querySelector(sel);
  if (!el) return false;
  const r = el.getBoundingClientRect();
  if (r.width <= 0 || r.height <= 0) return false;
  const cs = getComputedStyle(el);
  return !(cs.display === 'none' || cs.visibility === 'hidden');
}
"""


def run_layout_checks(cdp, viewport: str, page: str, out: CheckList, controls: bool = True) -> None:
    """Every layout rule, at one viewport, on one page.

    ``controls`` is turned off for a second pass over a panel that is hidden at the
    time: the "is this control reachable" rule can only be asked of a panel that is on
    screen, while the overflow and tap-target rules still apply to whatever is
    currently rendered.
    """
    overflow = cdp.evaluate(PROBE_OVERFLOW) or {}
    check_no_horizontal_overflow(overflow, viewport, page, out)

    targets = cdp.evaluate(PROBE_TAP_TARGETS) or []
    check_tap_targets(targets, viewport, page, out)

    fields = cdp.evaluate(PROBE_INPUT_FONT) or []
    check_input_font_sizes(fields, viewport, page, out)

    trapped = cdp.evaluate(PROBE_TRAPPED) or []
    check_no_trapped_content(trapped, viewport, page, out)

    if controls:
        for selector, label in KEY_CONTROLS.get(page, []):
            check_control_reachable(cdp, selector, viewport, page, out, label)


def drive_mobile_nav(cdp, viewport: str, out: CheckList) -> None:
    """The navigation drawer must open, be usable, and close again.

    Only the narrow viewports have the drawer; on a wide screen the links are
    in the header and the toggle is not rendered.
    """
    toggle = "[data-testid=\"menu-toggle\"]"
    has_toggle = bool(cdp.evaluate(f"({VISIBLE_JS})({json.dumps(toggle)})"))
    if not has_toggle:
        out.add(viewport, "navigation", "mobile-nav-toggle", True,
                "no drawer on this viewport (links are in the header)")
        return
    try:
        cdp.click(toggle)
    except RuntimeError as exc:
        out.add(viewport, "navigation", "mobile-nav-opens", False, str(exc))
        return
    opened = wait_for(cdp, f"({VISIBLE_JS})('[data-testid=\"mobile-nav\"]')", timeout=4)
    out.add(viewport, "navigation", "mobile-nav-opens", opened,
            "" if opened else "the drawer did not appear")
    if not opened:
        return
    # A link inside the drawer must be big enough to hit.
    check_control_reachable(
        cdp, "[data-testid=\"mobile-nav\"] a[href=\"#/docs\"]", viewport, "navigation",
        out, "drawer link",
    )
    # The drawer must close again: a menu that cannot be dismissed is a trap.
    try:
        cdp.click(toggle)
    except RuntimeError as exc:
        out.add(viewport, "navigation", "mobile-nav-closes", False, str(exc))
        return
    closed = wait_for(
        cdp, f"!({VISIBLE_JS})('[data-testid=\"mobile-nav\"]')", timeout=4
    )
    out.add(viewport, "navigation", "mobile-nav-closes", closed,
            "" if closed else "the drawer stayed open")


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


def switch_pane(cdp, pane: str) -> bool:
    """On a narrow screen the editor and the result are two tabs.

    Returns True when the pane is on screen afterwards. On a wide screen both
    panes are always on screen and this is a no-op.
    """
    tab = f"[data-testid=\"tab-{pane}\"]"
    if not cdp.evaluate(f"({VISIBLE_JS})({json.dumps(tab)})"):
        return bool(cdp.evaluate(f"({VISIBLE_JS})('[data-testid=\"pane-{pane}\"]')"))
    try:
        cdp.click(tab)
    except RuntimeError:
        return False
    visible = wait_for(
        cdp, f"({VISIBLE_JS})('[data-testid=\"pane-{pane}\"]')", timeout=5
    )
    # The tab scrolls its pane into view; let that finish before anything is measured
    # or captured, or the position differs from run to run.
    wait_for_scroll_settle(cdp)
    return visible


def drive_playground(cdp, vp_name, base, report, checks: CheckList):
    """Exercise the Playground UI; appends checks to report['interaction'] and returns errors."""
    interaction: list[dict] = []

    def check(name, passed, detail=""):
        interaction.append({
            "viewport": vp_name, "check": name, "passed": bool(passed), "detail": str(detail)[:200],
        })

    def finish():
        report["interaction"].extend(interaction)
        return cdp.errors_since(cdp.events[errors_before:])

    errors_before = len(cdp.events)

    # A blank page first: the second viewport would otherwise re-navigate to a URL that
    # differs only in its hash, and drive a Playground left over from the previous round.
    cdp.send("Page.navigate", {"url": "about:blank"})
    cdp.drain(seconds=0.2)
    cdp.send("Page.navigate", {"url": base + "/#/playground"})
    if not wait_for(cdp, "!!document.querySelector('.monaco-editor')"):
        check("monaco-rendered", False, "no .monaco-editor within 15 s")
        checks.add(vp_name, "playground", "monaco-rendered", False, "no editor within 15 s")
        return finish()
    check("monaco-rendered", True)
    checks.add(vp_name, "playground", "monaco-rendered", True)

    # The editor must be the visible pane before anything is typed into it.
    input_visible = switch_pane(cdp, "input")
    check("input-pane-visible", input_visible, "the input pane was not on screen")
    checks.add(vp_name, "playground", "input-pane-visible", input_visible)

    if not wait_for(cdp, "!!document.querySelector('[data-testid=\"token-panel\"]')", timeout=25):
        check("auto-optimise", False, "no result panel within 25 s")
        err = cdp.evaluate("((document.querySelector('[data-testid=\"encode-error\"]') || {}).textContent || '')")
        busy = cdp.evaluate("((document.querySelector('[data-testid=\"busy\"]') || {}).textContent || '')")
        errs = cdp.errors_since(cdp.events[errors_before:])
        errs.append({"kind": "interaction", "text": f"no result panel; error={err!r} busy={busy!r}"})
        report["interaction"].extend(interaction)
        checks.add(vp_name, "playground", "auto-optimise", False, "no result panel within 25 s")
        return errs
    check("auto-optimise", True)
    checks.add(vp_name, "playground", "auto-optimise", True)
    cdp.drain(seconds=0.6)

    # The layout rules, with the input pane on screen.
    run_layout_checks(cdp, vp_name, "playground", checks)

    # The checks left the page wherever they last reached a control. Show the page as
    # it opens, so the screenshot is the same on every run.
    scroll_to_top(cdp)
    shot(cdp, f"{vp_name}-playground.png")

    # --- token panels show real counts, not "unavailable" ---
    tok = read_tokens(cdp)
    for key in ("payload", "source", "prompt"):
        value = tok.get(key)
        # toLocaleString('en-US') separates thousands with U+2009, not a comma, and the
        # separator has changed between browsers; keep only the digits.
        digits = "".join(ch for ch in (value or "") if ch.isdigit())
        real = digits.isdigit() and int(digits) > 0
        check(f"tokens-{key}", real, f"panel reads {value!r}")
        checks.add(vp_name, "playground", f"tokens-{key}", real, f"panel reads {value!r}")
    check("ratio", (tok.get("ratio") or "").endswith("x"), f"ratio reads {tok.get('ratio')!r}")
    checks.add(vp_name, "playground", "ratio", (tok.get("ratio") or "").endswith("x"))
    check("round-trip-exact", "exactly" in (tok.get("roundTrip") or ""), tok.get("roundTrip"))
    checks.add(vp_name, "playground", "round-trip-exact", "exactly" in (tok.get("roundTrip") or ""))

    # --- Monaco typing: the buffer must hold exactly what was typed, not the old text ---
    try:
        cdp.type_into_monaco(JSON_INPUT)
    except RuntimeError as exc:
        check("monaco-typing", False, str(exc))
        checks.add(vp_name, "playground", "monaco-typing", False, str(exc))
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
        ok = typed_ok and "Alice" not in body
        check("monaco-typing", ok, body[:160])
        checks.add(vp_name, "playground", "monaco-typing", ok, body[:160])
    cdp.drain(seconds=0.5)
    shot(cdp, f"{vp_name}-playground-typed.png")

    # --- the result must be reachable on a narrow screen: the tabs switch to it ---
    output_visible = switch_pane(cdp, "output")
    check("output-pane-visible", output_visible, "the output pane was not on screen")
    checks.add(vp_name, "playground", "output-pane-visible", output_visible)
    if output_visible:
        check_control_reachable(
            cdp, "[data-testid=\"copy-full-prompt\"]", vp_name, "playground", checks,
            "copy full prompt",
        )
        check_control_reachable(
            cdp, "[data-testid=\"download-payload\"]", vp_name, "playground", checks,
            "download",
        )
    # The layout rules again, with the result pane on screen: a long payload must not
    # widen the page once it is rendered.
    run_layout_checks(cdp, vp_name, "playground", checks, controls=False)
    # The layout checks leave the page wherever they last reached a control. Put the
    # result pane back at a known place so the capture is the same on every run.
    scroll_to(cdp, "[data-testid=\"pane-output\"]")
    cdp.drain(seconds=0.3)
    shot(cdp, f"{vp_name}-playground-output.png")

    # --- question, then the assembled prompt ---
    before = cdp.evaluate(
        "((document.querySelector('[data-testid=\"prompt-tokens\"]') || {}).textContent || '')"
    )
    try:
        cdp.evaluate(f"({SET_VALUE_JS})('#question', 'How many users are active?')")
    except RuntimeError as exc:
        check("question-input", False, str(exc))
        checks.add(vp_name, "playground", "question-input", False, str(exc))
    else:
        changed = wait_for(
            cdp,
            "((document.querySelector('[data-testid=\"prompt-tokens\"]') || {}).textContent || '') !== "
            + json.dumps(before),
            timeout=12,
        )
        check("question-input", changed, "the prompt token count did not move after a question was asked")
        checks.add(vp_name, "playground", "question-input", changed,
                   "the prompt token count did not move after a question was asked")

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
        ok = wanted and len(clip) > 20
        check("copy-full-prompt", ok,
              f"{len(clip)} chars copied, payload={'@e42csv' in clip} answer={'ANSWER:' in clip}")
        checks.add(vp_name, "playground", "copy-full-prompt", ok, f"{len(clip)} chars copied")
    except RuntimeError as exc:
        check("copy-full-prompt", False, str(exc))
        checks.add(vp_name, "playground", "copy-full-prompt", False, str(exc))

    # --- format selection ---
    try:
        cdp.send("Runtime.evaluate", {
            "expression": f"({SET_VALUE_JS})('#output-format', 'csv')",
            "returnByValue": True,
        })
    except RuntimeError as exc:
        check("format-selection", False, str(exc))
        checks.add(vp_name, "playground", "format-selection", False, str(exc))
    else:
        ok = wait_for(cdp, "(document.querySelector('[data-testid=\"chosen-format\"]') || {}).textContent === 'csv'",
                      timeout=12)
        check("format-selection", ok, "output format did not change to csv")
        checks.add(vp_name, "playground", "format-selection", ok, "output format did not change to csv")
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
        checks.add(vp_name, "playground", "csv-file-upload", False, str(exc))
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
        else:
            detail = "the quoted CSV did not parse into the expected rows"
        check("csv-file-upload", ok, detail)
        checks.add(vp_name, "playground", "csv-file-upload", ok, detail)
    cdp.drain(seconds=0.5)
    shot(cdp, f"{vp_name}-playground-csv.png")

    # --- ragged rows are reported, not guessed ---
    ragged_path = write_temp("ragged.csv", "a,b,c\n1,2\n")
    try:
        cdp.upload_file("input[type=file]", ragged_path)
        ok = wait_for(cdp, "!!document.querySelector('[data-testid=\"encode-error\"]')", timeout=12)
        text = cdp.evaluate("((document.querySelector('[data-testid=\"encode-error\"]') || {}).textContent || '')")
        ok = ok and "fields" in text
        check("ragged-csv-error", ok, text or "no error shown")
        checks.add(vp_name, "playground", "ragged-csv-error", ok, text or "no error shown")
    except RuntimeError as exc:
        check("ragged-csv-error", False, str(exc))
        checks.add(vp_name, "playground", "ragged-csv-error", False, str(exc))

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
        ok = ok and "9007199254740993" in body and "-9007199254740993" in body and "exactly" in verdict
        check("large-integers", ok, body[:160])
        checks.add(vp_name, "playground", "large-integers", ok, body[:160])
    except RuntimeError as exc:
        check("large-integers", False, str(exc))
        checks.add(vp_name, "playground", "large-integers", False, str(exc))
    cdp.drain(seconds=0.5)
    shot(cdp, f"{vp_name}-playground-bigint.png")

    report["interaction"].extend(interaction)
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
        checks = CheckList()

        for vp_name, width, height in VIEWPORTS:
            cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": height, "deviceScaleFactor": 1,
                "mobile": width < 500,
            })
            for page_name, route in PAGES:
                if page_name == "playground":
                    cdp.events.clear()
                    errs = drive_playground(cdp, vp_name, base, report, checks)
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
                run_layout_checks(cdp, vp_name, page_name, checks)
                if page_name == "home":
                    drive_mobile_nav(cdp, vp_name, checks)
                # The checks and the drawer left the page scrolled; capture the page as
                # it opens.
                scroll_to_top(cdp)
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
        report["layout_checks"] = checks.as_dicts()
        report["viewports"] = [{"name": n, "width": w, "height": h} for n, w, h in VIEWPORTS]
        summary.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
        total = len(report["console_errors"])
        failed = [c for c in report["interaction"] if not c["passed"]]
        layout_failed = checks.failures
        print(f"\n{report['pages_checked']} page loads, {total} console/page errors, "
              f"{len(report['screenshots'])} screenshots in {SHOTS}")
        print(f"{len(report['interaction'])} interaction checks, {len(failed)} failed")
        print(f"{len(checks.checks)} layout checks, {len(layout_failed)} failed")
        for err in report["console_errors"]:
            print(f"  ERROR [{err['viewport']}/{err['page']}] {err['kind']}: {err['text']}")
        for c in failed:
            print(f"  FAILED [{c['viewport']}] {c['check']}: {c['detail']}")
        for c in layout_failed:
            print(f"  FAILED [{c.viewport}/{c.page}] {c.name}: {c.detail}")
        return 1 if (total or failed or layout_failed) else 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        httpd.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
