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
    className={`text-sm font-medium transition-colors duration-100 ${
      active
        ? 'text-zinc-50'
        : 'text-zinc-400 hover:text-zinc-200'
    }`}
    aria-current={active ? 'page' : undefined}
  >
    {children}
  </a>
);

export function Header({ route }: { route: string }) {
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    setMenuOpen(false);
  }, [route]);

  return (
    <header className="sticky top-0 z-50 border-b border-zinc-800 bg-zinc-950/90 backdrop-blur-sm">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3 sm:px-6">
        <a href="#/" className="flex items-center gap-2 text-zinc-100" aria-label="Entropy42 home">
          <LogoMark />
          <span className="text-lg font-semibold tracking-tight">Entropy42</span>
        </a>

        <nav className="hidden items-center gap-6 sm:flex" aria-label="Main navigation">
          <NavLink href="/" active={route === '/'}>Home</NavLink>
          <NavLink href="/playground" active={route === '/playground'}>Playground</NavLink>
          <NavLink href="/benchmarks" active={route === '/benchmarks'}>Benchmarks</NavLink>
          <NavLink href="/docs" active={route.startsWith('/docs')}>Docs</NavLink>
          <a
            href="https://github.com/nikhilpatidar/entropy42"
            className="text-sm text-zinc-400 hover:text-zinc-200 transition-colors duration-100"
            target="_blank"
            rel="noopener noreferrer"
          >
            GitHub
          </a>
        </nav>

        <button
          className="sm:hidden text-zinc-400 p-1"
          onClick={() => setMenuOpen(!menuOpen)}
          aria-label="Toggle menu"
          aria-expanded={menuOpen}
        >
          <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2">
            {menuOpen ? (
              <path d="M5 5l10 10M15 5L5 15" />
            ) : (
              <path d="M3 6h14M3 10h14M3 14h14" />
            )}
          </svg>
        </button>
      </div>

      {menuOpen && (
        <nav className="sm:hidden border-t border-zinc-800 px-4 pb-4 pt-2 flex flex-col gap-3" aria-label="Mobile navigation">
          <NavLink href="/" active={route === '/'}>Home</NavLink>
          <NavLink href="/playground" active={route === '/playground'}>Playground</NavLink>
          <NavLink href="/benchmarks" active={route === '/benchmarks'}>Benchmarks</NavLink>
          <NavLink href="/docs" active={route.startsWith('/docs')}>Docs</NavLink>
          <a
            href="https://github.com/nikhilpatidar/entropy42"
            className="text-sm text-zinc-400 hover:text-zinc-200"
            target="_blank"
            rel="noopener noreferrer"
          >
            GitHub
          </a>
        </nav>
      )}
    </header>
  );
}

export function Footer() {
  return (
    <footer className="border-t border-zinc-800 bg-zinc-950">
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2 text-zinc-500 text-sm">
            <LogoMark />
            <span>Entropy42 - MIT License</span>
          </div>
          <div className="flex gap-4 text-sm text-zinc-500">
            <a href="https://github.com/nikhilpatidar/entropy42" className="hover:text-zinc-300 transition-colors duration-100" target="_blank" rel="noopener noreferrer">Source</a>
            <a href="https://github.com/nikhilpatidar/entropy42/blob/main/docs/AUDIT.md" className="hover:text-zinc-300 transition-colors duration-100" target="_blank" rel="noopener noreferrer">Audit</a>
            <a href="https://github.com/nikhilpatidar/entropy42/blob/main/reports/RESEARCH_DECISION.md" className="hover:text-zinc-300 transition-colors duration-100" target="_blank" rel="noopener noreferrer">Research</a>
          </div>
        </div>
        <p className="mt-4 text-xs text-zinc-600">
          Benchmark numbers are generated from published trial stores. Relative price units per million tokens, not vendor prices.
          Model identity unverified (relay endpoints).
        </p>
      </div>
    </footer>
  );
}