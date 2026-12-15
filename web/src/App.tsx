import { useState, useEffect, lazy, Suspense } from 'react';
import { Header, Footer } from './components/Layout';

// Each page is its own chunk: the Playground pulls in the Monaco editor (~1 MB), which
// should not be downloaded to read the docs or the benchmarks.
const HomePage = lazy(() => import('./pages/Home').then(m => ({ default: m.HomePage })));
const PlaygroundPage = lazy(() => import('./pages/Playground').then(m => ({ default: m.PlaygroundPage })));
const BenchmarksPage = lazy(() => import('./pages/Benchmarks').then(m => ({ default: m.BenchmarksPage })));
const DocsPage = lazy(() => import('./pages/Docs').then(m => ({ default: m.DocsPage })));

function useHashRoute() {
  const [route, setRoute] = useState(window.location.hash.slice(1) || '/');

  useEffect(() => {
    const handler = () => {
      setRoute(window.location.hash.slice(1) || '/');
    };
    window.addEventListener('hashchange', handler);
    return () => window.removeEventListener('hashchange', handler);
  }, []);

  return route;
}

function App() {
  const route = useHashRoute();

  const renderPage = () => {
    if (route.startsWith('/playground')) return <PlaygroundPage />;
    if (route.startsWith('/benchmarks')) return <BenchmarksPage />;
    if (route.startsWith('/docs')) return <DocsPage />;
    return <HomePage />;
  };

  return (
    // dvh, not vh: on a phone the browser chrome changes the viewport height as the
    // user scrolls, and a vh-sized shell leaves a strip of dead space behind.
    <div className="flex min-h-dvh flex-col bg-zinc-950 text-zinc-100">
      <Header route={route} />
      <div className="flex-1">
        <Suspense
          fallback={
            <div className="safe-px mx-auto max-w-7xl py-16 text-zinc-500">Loading…</div>
          }
        >
          {renderPage()}
        </Suspense>
      </div>
      <Footer />
    </div>
  );
}

export default App;