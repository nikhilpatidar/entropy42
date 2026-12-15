"""Layout and usability assertions for the Entropy42 website.

These are the checks the mobile redesign has to keep passing: no horizontal
overflow, no touch target under 44x44 CSS px, no form field small enough to make
iOS Safari zoom the viewport, and every key control actually reachable by a
finger.

The module holds the JavaScript probes and the pass/fail rules; `scripts/browser_test.py`
drives them over the DevTools Protocol at every viewport and writes the evidence.
It has no dependency beyond the standard library, so it can also be imported
directly from a pytest module.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# --- the viewports under test ------------------------------------------------------------

# Every width a phone or tablet in the wild actually reports, plus one desktop.
# 320 is the narrowest device still in use; 430 is the widest current iPhone.
VIEWPORTS: list[tuple[str, int, int]] = [
    ("w320", 320, 568),
    ("w360", 360, 740),
    ("w375", 375, 667),
    ("w390", 390, 844),
    ("w412", 412, 915),
    ("w430", 430, 932),
    ("w768", 768, 1024),
    ("w1440", 1440, 900),
]

PAGES: list[tuple[str, str]] = [
    ("home", "/#/"),
    ("playground", "/#/playground"),
    ("benchmarks", "/#/benchmarks"),
    ("docs", "/#/docs"),
]

# The minimum comfortable touch target. WCAG 2.5.5 asks for 44x44 CSS px, and
# both iOS and Android ship with roughly that as their guidance.
MIN_TAP = 44.0
# A hair under the limit so a 43.6px box (a rounded border eaten by a subpixel)
# is not reported as a failure.
TAP_EPSILON = 0.5
# Below this, iOS Safari zooms the whole page when the field is focused.
MIN_INPUT_FONT_PX = 16.0

# --- the probes --------------------------------------------------------------------------

# A single expression that reports the document's horizontal overflow.
#
# The document element's scrollWidth is the widest thing the page can be scrolled
# to; if it is wider than the visible width, the page scrolls sideways, which on a
# phone means the right-hand column is off-screen.
PROBE_OVERFLOW = """
(() => {
  const de = document.documentElement;
  const body = document.body;
  const offenders = [];
  const vw = de.clientWidth;
  document.querySelectorAll('body *').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) return;
    // An element inside a scroll container is clipped by that container, so it is
    // not an overflow of the page.
    if (el.closest('.code-scroll, .overflow-x-auto, [data-overflow-ok]')) return;
    if (r.right > vw + 1) {
      const cn = (el.className && el.className.baseVal !== undefined)
        ? el.className.baseVal : String(el.className || '');
      offenders.push({
        tag: el.tagName,
        cls: cn.slice(0, 90),
        left: Math.round(r.left),
        right: Math.round(r.right),
      });
    }
  });
  return {
    scrollWidth: de.scrollWidth,
    clientWidth: de.clientWidth,
    bodyScrollWidth: body ? body.scrollWidth : 0,
    offenders: offenders.slice(0, 10),
  };
})()
"""

# Every standalone interactive control, with its measured box.
#
# Monaco owns its own accessibility tree and lays out its own widgets, so its
# internals are not page controls and are skipped. A link that sits inside a run
# of prose is exempt: WCAG 2.5.8 excludes inline targets, because the sentence
# around them is the target.
PROBE_TAP_TARGETS = """
(() => {
  const bad = [];
  const SEL = 'a[href], button, input:not([type="hidden"]), select, textarea, '
    + '[role="button"], [role="tab"], [role="switch"]';
  document.querySelectorAll(SEL).forEach(el => {
    if (el.closest('.monaco-editor')) return;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return;
    if (r.width === 0 && r.height === 0) return;
    if (el.tagName === 'A'
        && cs.display.startsWith('inline')
        && el.closest('p, li, dd, td, figcaption')) return;
    bad.push({
      tag: el.tagName,
      id: el.id || '',
      testid: el.getAttribute('data-testid') || '',
      label: (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 40),
      width: Math.round(r.width * 10) / 10,
      height: Math.round(r.height * 10) / 10,
    });
  });
  return bad;
})()
"""

# Every text field, with the font size it will render at.
PROBE_INPUT_FONT = """
(() => {
  const out = [];
  const SEL = 'input:not([type="hidden"]):not([type="range"]):not([type="checkbox"])'
    + ':not([type="radio"]):not([type="submit"]), select, textarea';
  document.querySelectorAll(SEL).forEach(el => {
    if (el.closest('.monaco-editor')) return;
    const cs = getComputedStyle(el);
    out.push({
      tag: el.tagName,
      id: el.id || '',
      testid: el.getAttribute('data-testid') || '',
      fontSize: Math.round(parseFloat(cs.fontSize) * 100) / 100,
    });
  });
  return out;
})()
"""

# Is a selector on screen, with a real size, and not covered by anything?
PROBE_VISIBLE = """
(sel) => {
  const el = document.querySelector(sel);
  if (!el) return false;
  const r = el.getBoundingClientRect();
  if (r.width <= 0 || r.height <= 0) return false;
  const cs = getComputedStyle(el);
  if (cs.display === 'none' || cs.visibility === 'hidden') return false;
  return true;
}
"""

# Would a click on the element's centre actually land on it?
PROBE_HIT_TEST = """
(sel) => {
  const el = document.querySelector(sel);
  if (!el) return { ok: false, why: 'missing' };
  const r = el.getBoundingClientRect();
  if (r.width <= 0 || r.height <= 0) return { ok: false, why: 'zero size' };
  const x = r.x + r.width / 2;
  const y = r.y + r.height / 2;
  if (x < 0 || y < 0 || x > window.innerWidth || y > window.innerHeight) {
    return { ok: false, why: 'off screen' };
  }
  const hit = document.elementFromPoint(x, y);
  if (!hit) return { ok: false, why: 'nothing at the centre' };
  if (hit === el || el.contains(hit) || hit.contains(el)) return { ok: true };
  return { ok: false, why: 'covered by ' + hit.tagName };
}
"""

# A panel whose content is taller than the panel and cannot be scrolled: the
# content is unreachable, which is the "fixed-height panel that traps content"
# defect.
PROBE_TRAPPED = """
(() => {
  const bad = [];
  document.querySelectorAll('body *').forEach(el => {
    // Monaco's own scroll containers are not page panels.
    if (el.closest('.monaco-editor')) return;
    const cs = getComputedStyle(el);
    if (cs.overflowY !== 'hidden' && cs.overflowY !== 'clip') return;
    if (cs.overflowX !== 'hidden' && cs.overflowX !== 'clip' && cs.overflowX !== 'auto'
        && cs.overflowX !== 'scroll') return;
    if (el.clientHeight <= 0) return;
    // A visually hidden label (an `sr-only` caption) is one or two pixels tall by
    // design; it is not a panel that traps content.
    if (el.clientHeight <= 2 || el.clientWidth <= 2) return;
    if (el.scrollHeight > el.clientHeight + 4) {
      bad.push({
        tag: el.tagName,
        clientHeight: el.clientHeight,
        scrollHeight: el.scrollHeight,
        text: (el.textContent || '').trim().slice(0, 50),
      });
    }
  });
  return bad;
})()
"""


@dataclass
class Check:
    """One assertion and its outcome."""

    viewport: str
    page: str
    name: str
    passed: bool
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "viewport": self.viewport,
            "page": self.page,
            "check": self.name,
            "passed": self.passed,
            "detail": self.detail[:300],
        }


@dataclass
class CheckList:
    checks: list[Check] = field(default_factory=list)

    def add(self, viewport: str, page: str, name: str, passed: bool, detail: str = "") -> bool:
        self.checks.append(Check(viewport, page, name, bool(passed), str(detail)))
        return bool(passed)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]

    def as_dicts(self) -> list[dict[str, Any]]:
        return [c.as_dict() for c in self.checks]


def check_no_horizontal_overflow(results: Any, viewport: str, page: str, out: CheckList) -> None:
    """The page must not scroll sideways."""
    scroll = results.get("scrollWidth", 0)
    client = results.get("clientWidth", 0)
    ok = scroll <= client + 1
    detail = f"scrollWidth={scroll} clientWidth={client}"
    if not ok:
        offenders = results.get("offenders") or []
        if offenders:
            first = offenders[0]
            detail += f" (widest: {first['tag']} {first['cls']} right={first['right']})"
    out.add(viewport, page, "no-horizontal-overflow", ok, detail)


def check_tap_targets(targets: list[dict[str, Any]], viewport: str, page: str, out: CheckList) -> None:
    """Every standalone control must be at least 44x44 CSS px."""
    small = [
        t for t in targets
        if t["height"] < MIN_TAP - TAP_EPSILON or t["width"] < MIN_TAP - TAP_EPSILON
    ]
    detail = ""
    if small:
        parts = [
            f"{t['tag']}{'#' + t['id'] if t['id'] else ''}"
            f"{'[' + t['testid'] + ']' if t['testid'] else ''}"
            f" {t['width']}x{t['height']}"
            for t in small[:5]
        ]
        detail = "; ".join(parts)
    out.add(viewport, page, "tap-targets-44px", not small, detail or f"{len(targets)} controls checked")


def check_input_font_sizes(
    fields: list[dict[str, Any]], viewport: str, page: str, out: CheckList
) -> None:
    """No text field may render below 16px, or iOS zooms the page on focus."""
    small = [f for f in fields if f["fontSize"] < MIN_INPUT_FONT_PX]
    detail = ""
    if small:
        detail = "; ".join(
            f"{f['tag']}{'#' + f['id'] if f['id'] else ''} {f['fontSize']}px" for f in small[:5]
        )
    out.add(
        viewport, page, "input-font-size-16px", not small,
        detail or f"{len(fields)} fields checked",
    )


def check_no_trapped_content(trapped: list[dict[str, Any]], viewport: str, page: str, out: CheckList) -> None:
    """A fixed-height panel must not hide content it cannot scroll to."""
    detail = ""
    if trapped:
        detail = "; ".join(
            f"{t['tag']} {t['clientHeight']}<{t['scrollHeight']}" for t in trapped[:5]
        )
    out.add(viewport, page, "no-trapped-content", not trapped, detail or "no clipped panels")


def check_control_reachable(
    cdp: Any,
    selector: "str | list[str]",
    viewport: str,
    page: str,
    out: CheckList,
    label: str = "",
) -> None:
    """A key control must be on screen and actually clickable.

    Several selectors may be given: the same control is rendered twice on some pages
    (a table and a card list, for instance) and only one of the two is on screen at a
    given width. The check passes when any of them is visible and clickable.
    """
    candidates = [selector] if isinstance(selector, str) else list(selector)
    name = label or candidates[0]
    visible_any = False
    for cand in candidates:
        quoted = json.dumps(cand)
        try:
            visible = cdp.evaluate(f"({PROBE_VISIBLE})({quoted})")
        except RuntimeError as exc:
            out.add(viewport, page, f"reachable:{name}", False, str(exc))
            return
        if not visible:
            continue
        visible_any = True
        try:
            cdp.evaluate(
                f"(() => {{ const el = document.querySelector({quoted});"
                " if (el) el.scrollIntoView({block: 'center', behavior: 'instant'}); return true; })()"
            )
            hit = cdp.evaluate(f"({PROBE_HIT_TEST})({quoted})")
        except RuntimeError as exc:
            out.add(viewport, page, f"reachable:{name}", False, str(exc))
            return
        if hit.get("ok"):
            out.add(viewport, page, f"reachable:{name}", True)
            return
        last = str(hit.get("why"))
    out.add(
        viewport, page, f"reachable:{name}", False,
        last if visible_any else "not present or has no size",
    )


# The controls that must be reachable on each page. These are the ones a reader
# needs to actually use the site, not every link in the footer.
KEY_CONTROLS: dict[str, list[tuple["str | list[str]", str]]] = {
    "home": [
        ("#home-input", "input editor"),
        ("button[data-testid=\"copy-code\"]", "copy code"),
        ("[data-testid=\"explore-playground\"]", "playground link"),
        ("[data-testid=\"explore-benchmarks\"]", "benchmarks link"),
        ("[data-testid=\"explore-docs\"]", "docs link"),
    ],
    "playground": [
        ("#input-format-json", "input format"),
        ("#example-users", "example data"),
        ("#upload-input", "upload"),
        ("#output-format", "output format"),
        ("#question", "question"),
        (".monaco-editor", "editor"),
    ],
    "benchmarks": [
        ("#experiment", "experiment select"),
        ("#model", "model select"),
        ("#ratio", "ratio slider"),
        ("[data-testid=\"token-accounting\"]", "token accounting"),
        (
            [
                "[data-testid=\"condition-cards\"] [data-testid=\"cost-per-correct\"]",
                "[data-testid=\"benchmark-table\"] [data-testid=\"cost-per-correct\"]",
            ],
            "cost per correct",
        ),
    ],
    "docs": [
        ("#docs-search", "search"),
    ],
}
