import { useState, useEffect } from 'react';

const LogoMark = () => (
  <svg viewBox="0 0 32 32" className="h-7 w-7" fill="none" xmlns="http://www.w3.org/2000/svg">
    <rect x="2" y="2" width="28" height="28" rx="6" stroke="currentColor" strokeWidth="2" />
    <path d="M8 16h4l2-6 4 12 2-6h4" stroke="var(--color-teal-500)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

const NavLink = ({ href, children, active }: { href: string; children: React.ReactNode; active?: boolean }) => (
  <a
    href={`#${href}`}
    className={`tap inline-flex items-center text-sm font-medium transition-colors duration-100 ${
      active
        ? 'text-zinc-50'
        : 'text-zinc-400 hover:text-zinc-200'
    }`}
    aria-current={active ? 'page' : undefined}
  >
    {children}
  </a>
);

const ExternalLink = ({ href, children }: { href: string; children: React.ReactNode }) => (
  <a
    href={href}
    className="tap inline-flex items-center text-sm text-zinc-400 transition-colors duration-100 hover:text-zinc-200"
    target="_blank"
    rel="noopener noreferrer"
  >
    {children}
  </a>
);

export function Header({ route }: { route: string }) {
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    setMenuOpen(false);
  }, [route]);

  // Escape closes the menu, so a keyboard user is never trapped inside it.
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [menuOpen]);

  return (
    <header className="sticky top-0 z-50 border-b border-zinc-800 bg-zinc-950/90 backdrop-blur-sm">
      <div className="safe-px safe-pt mx-auto flex max-w-6xl items-center justify-between gap-2 pb-2">
        <a
          href="#/"
          className="tap inline-flex items-center gap-2 rounded-lg text-zinc-100"
          aria-label="Entropy42 home"
        >
          <LogoMark />
          <span className="text-lg font-semibold tracking-tight">Entropy42</span>
        </a>

        <nav className="hidden items-center gap-6 sm:flex" aria-label="Main navigation">
          <NavLink href="/" active={route === '/'}>Home</NavLink>
          <NavLink href="/playground" active={route === '/playground'}>Playground</NavLink>
          <NavLink href="/benchmarks" active={route === '/benchmarks'}>Benchmarks</NavLink>
          <NavLink href="/docs" active={route.startsWith('/docs')}>Docs</NavLink>
          <ExternalLink href="https://github.com/nikhilpatidar/entropy42">GitHub</ExternalLink>
        </nav>

        <button
          type="button"
          className="tap -mr-2 inline-flex items-center justify-center rounded-lg text-zinc-300 transition-colors hover:bg-zinc-900 hover:text-zinc-100 sm:hidden"
          onClick={() => setMenuOpen(open => !open)}
          aria-label={menuOpen ? 'Close menu' : 'Open menu'}
          aria-expanded={menuOpen}
          aria-controls="mobile-nav"
          data-testid="menu-toggle"
        >
          <svg
            width="20"
            height="20"
            viewBox="0 0 20 20"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            aria-hidden="true"
          >
            {menuOpen ? (
              <path d="M5 5l10 10M15 5L5 15" />
            ) : (
              <path d="M3 6h14M3 10h14M3 14h14" />
            )}
          </svg>
        </button>
      </div>

      {menuOpen && (
        <nav
          id="mobile-nav"
          className="safe-px flex flex-col border-t border-zinc-800 pb-3 pt-1 sm:hidden"
          aria-label="Mobile navigation"
          data-testid="mobile-nav"
        >
          <NavLink href="/" active={route === '/'}>Home</NavLink>
          <NavLink href="/playground" active={route === '/playground'}>Playground</NavLink>
          <NavLink href="/benchmarks" active={route === '/benchmarks'}>Benchmarks</NavLink>
          <NavLink href="/docs" active={route.startsWith('/docs')}>Docs</NavLink>
          <ExternalLink href="https://github.com/nikhilpatidar/entropy42">GitHub</ExternalLink>
        </nav>
      )}
    </header>
  );
}

export function Footer() {
  return (
    <footer className="safe-px safe-pb border-t border-zinc-800 bg-zinc-950">
      <div className="mx-auto max-w-6xl py-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2 text-zinc-500 text-sm">
            <LogoMark />
            <span>Entropy42 - MIT License</span>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-zinc-500">
            <a
              href="https://github.com/nikhilpatidar/entropy42"
              className="tap inline-flex items-center hover:text-zinc-300 transition-colors duration-100"
              target="_blank"
              rel="noopener noreferrer"
            >
              Source
            </a>
            <a
              href="https://github.com/nikhilpatidar/entropy42/blob/main/docs/AUDIT.md"
              className="tap inline-flex items-center hover:text-zinc-300 transition-colors duration-100"
              target="_blank"
              rel="noopener noreferrer"
            >
              Audit
            </a>
            <a
              href="https://github.com/nikhilpatidar/entropy42/blob/main/reports/RESEARCH_DECISION.md"
              className="tap inline-flex items-center hover:text-zinc-300 transition-colors duration-100"
              target="_blank"
              rel="noopener noreferrer"
            >
              Research
            </a>
          </div>
        </div>
        <p className="mt-2 text-xs text-zinc-600">
          Benchmark numbers are generated from published trial stores. Relative price units per million tokens, not vendor prices.
          Model identity unverified (relay endpoints).
        </p>
      </div>
    </footer>
  );
}
