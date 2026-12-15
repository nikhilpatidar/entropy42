import { useEffect, useState } from 'react';

/**
 * Track a CSS media query from React.
 *
 * The initial value is read synchronously so the first paint already matches the
 * viewport: a phone must never render the desktop layout and then swap it out.
 */
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(
    () => typeof window !== 'undefined' && window.matchMedia(query).matches,
  );

  useEffect(() => {
    const mq = window.matchMedia(query);
    const update = () => setMatches(mq.matches);
    update();
    mq.addEventListener('change', update);
    return () => mq.removeEventListener('change', update);
  }, [query]);

  return matches;
}
