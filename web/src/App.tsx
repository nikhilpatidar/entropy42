import { useState, useEffect } from 'react';
import { Header, Footer } from './components/Layout';
import { HomePage } from './pages/Home';
import { PlaygroundPage } from './pages/Playground';
import { BenchmarksPage } from './pages/Benchmarks';
import { DocsPage } from './pages/Docs';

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
    <div className="min-h-screen bg-zinc-950 text-zinc-100">
      <Header route={route} />
      {renderPage()}
      <Footer />
    </div>
  );
}

export default App;