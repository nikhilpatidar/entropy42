// Web Worker for running compression in a background thread.
import { optimize } from '../lib/engine';

self.onmessage = (e: MessageEvent) => {
  const { data, format, question } = e.data;
  try {
    const result = optimize(data, { format, question });
    (self as unknown as Worker).postMessage({ type: 'result', data: result });
  } catch (err) {
    (self as unknown as Worker).postMessage({
      type: 'error',
      error: err instanceof Error ? err.message : String(err),
    });
  }
};