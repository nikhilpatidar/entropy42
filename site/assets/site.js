// Entropy42 — shared nav, footer, and utilities
// Injects #site-nav and #site-footer into every page.

const NAV_LINKS = [
  { href: 'index.html', label: 'Home' },
  { href: 'playground.html', label: 'Playground' },
  { href: 'benchmarks.html', label: 'Benchmarks' },
  { href: 'cost.html', label: 'Cost' },
  { href: 'research.html', label: 'Research' },
  { href: 'docs.html', label: 'Docs' },
];

const LOGO_SVG = `<svg width="22" height="22" viewBox="0 0 22 22" fill="none" aria-hidden="true">
  <polygon points="11,1 21,6.5 21,15.5 11,21 1,15.5 1,6.5" stroke="#2dd4bf" stroke-width="1.5" fill="none"/>
  <polygon points="11,5 17,8.25 17,13.75 11,17 5,13.75 5,8.25" fill="#0f766e" stroke="none" opacity="0.6"/>
  <line x1="11" y1="1" x2="11" y2="21" stroke="#2dd4bf" stroke-width="0.75" opacity="0.4"/>
  <line x1="1" y1="6.5" x2="21" y2="15.5" stroke="#2dd4bf" stroke-width="0.75" opacity="0.4"/>
  <line x1="21" y1="6.5" x2="1" y2="15.5" stroke="#2dd4bf" stroke-width="0.75" opacity="0.4"/>
</svg>`;

function getCurrentPage() {
  const path = window.location.pathname;
  const filename = path.split('/').pop() || 'index.html';
  return filename;
}

function buildNav() {
  const current = getCurrentPage();
  const nav = document.createElement('nav');
  nav.id = 'site-nav';
  nav.setAttribute('aria-label', 'Main navigation');

  const inner = document.createElement('div');
  inner.className = 'nav-inner';

  const brand = document.createElement('a');
  brand.className = 'nav-brand';
  brand.href = 'index.html';
  brand.innerHTML = LOGO_SVG + '<span>Entropy42</span>';

  const ul = document.createElement('ul');
  ul.className = 'nav-links';
  ul.setAttribute('role', 'list');

  NAV_LINKS.forEach(({ href, label }) => {
    const li = document.createElement('li');
    const a = document.createElement('a');
    a.href = href;
    a.textContent = label;
    if (href === current || (href === 'index.html' && (current === '' || current === 'index.html'))) {
      a.setAttribute('aria-current', 'page');
    }
    li.appendChild(a);
    ul.appendChild(li);
  });

  inner.appendChild(brand);
  inner.appendChild(ul);
  nav.appendChild(inner);
  document.body.insertBefore(nav, document.body.firstChild);
}

function buildFooter() {
  const footer = document.createElement('footer');
  footer.id = 'site-footer';
  footer.setAttribute('role', 'contentinfo');
  footer.innerHTML = `
    <p>Entropy42 — open-source research on LLM information optimisation.
    <a href="https://github.com/nikhilpatidar/entropy42" rel="noopener">Source on GitHub</a>.
    MIT licensed.</p>
  `;
  document.body.appendChild(footer);
}

/**
 * Load a JSON file relative to the site root and return parsed data.
 * Throws on HTTP or parse error.
 */
export async function loadJSON(relPath) {
  const res = await fetch(relPath, { cache: 'no-cache' });
  if (!res.ok) throw new Error(`Failed to load ${relPath}: HTTP ${res.status}`);
  return res.json();
}

/**
 * Format a number for display.
 */
export function fmtNum(v, decimals = 2) {
  if (v === null || v === undefined) return '—';
  if (typeof v !== 'number') return String(v);
  if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(1) + 'M';
  if (Math.abs(v) >= 1000) return (v / 1000).toFixed(1) + 'k';
  return v.toFixed(decimals);
}

/**
 * Format a percentage.
 */
export function fmtPct(v, decimals = 1) {
  if (v === null || v === undefined) return '—';
  return (v * 100).toFixed(decimals) + '%';
}

/**
 * Format a CI range.
 */
export function fmtCI(ci, decimals = 3) {
  if (!ci || ci.length !== 2) return '';
  return `[${ci[0].toFixed(decimals)}, ${ci[1].toFixed(decimals)}]`;
}

/** Init nav and footer. Call once per page. */
export function initChrome() {
  buildNav();
  buildFooter();
}

/**
 * Show an error message in a container element.
 */
export function showError(container, message) {
  container.innerHTML = '';
  const div = document.createElement('div');
  div.className = 'alert alert-danger';
  div.setAttribute('role', 'alert');
  div.innerHTML = `<strong>Error:</strong> ${message}`;
  container.appendChild(div);
}

/**
 * Set loading status in a container.
 */
export function setLoading(container, message = 'Loading...') {
  container.innerHTML = '';
  const p = document.createElement('p');
  p.className = 'status';
  p.setAttribute('aria-live', 'polite');
  p.innerHTML = `<span class="spinner" aria-hidden="true"></span>${message}`;
  container.appendChild(p);
}