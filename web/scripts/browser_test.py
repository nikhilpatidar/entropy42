#!/usr/bin/env python3
"""Browser automation evidence for the Entropy42 website.

Serves web/dist over local HTTP, drives headless Chrome via the DevTools
Protocol, and for every page at three viewports (390x844, 834x1112, 1440x900):

* saves a screenshot to web/screenshots/<viewport>-<page>.png
* records console errors and uncaught page exceptions

Writes the console-error tally to web/screenshots/console_errors.json and
exits non-zero if any page logged an error or failed to load.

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

    def send(self, method, params=None, timeout=15):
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

        report = {"console_errors": [], "pages_checked": 0, "screenshots": []}
        base = f"http://127.0.0.1:{PORT}"

        for vp_name, width, height in VIEWPORTS:
            cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": height, "deviceScaleFactor": 1,
                "mobile": width < 500,
            })
            for page_name, route in PAGES:
                url = base + route
                cdp.events.clear()
                cdp.send("Page.navigate", {"url": url})
                cdp.drain(seconds=1.2)
                # give hash-routed React a moment to settle, then drain again
                time.sleep(0.3)
                cdp.drain(seconds=0.3)

                errors = []
                for event in cdp.events:
                    method = event.get("method", "")
                    if method == "Runtime.exceptionThrown":
                        exc = event["params"]["exceptionDetails"]
                        text = exc.get("exception", {}).get("description") or exc.get("text", "")
                        errors.append({"page": page_name, "viewport": vp_name, "kind": "exception", "text": str(text)[:300]})
                    elif method == "Runtime.consoleAPICalled" and event["params"].get("type") == "error":
                        args = event["params"].get("args", [])
                        text = " ".join(str(a.get("value", a.get("description", ""))) for a in args)
                        errors.append({"page": page_name, "viewport": vp_name, "kind": "console.error", "text": text[:300]})
                    elif method == "Log.entryAdded":
                        entry = event["params"]["entry"]
                        if entry.get("level") == "error":
                            errors.append({"page": page_name, "viewport": vp_name, "kind": "log", "text": str(entry.get("text", ""))[:300]})

                shot = SHOTS / f"{vp_name}-{page_name}.png"
                result = cdp.send("Page.captureScreenshot", {"format": "png"})
                shot.write_bytes(base64.b64decode(result["data"]))
                report["screenshots"].append(str(shot.relative_to(WEB.parent)))
                report["pages_checked"] += 1
                if errors:
                    report["console_errors"].extend(errors)
                print(f"  {vp_name:8s} {page_name:11s} errors={len(errors)} -> {shot.name}")

        ws.close()
        summary = SHOTS / "console_errors.json"
        summary.write_text(json.dumps(report, indent=1) + "\n")
        total = len(report["console_errors"])
        print(f"\n{report['pages_checked']} page loads, {total} console/page errors, "
              f"{len(report['screenshots'])} screenshots in {SHOTS}")
        if total:
            for err in report["console_errors"]:
                print(f"  ERROR [{err['viewport']}/{err['page']}] {err['kind']}: {err['text']}")
        return 1 if total else 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        httpd.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())