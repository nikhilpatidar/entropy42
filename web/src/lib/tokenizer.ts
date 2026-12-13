// Real cl100k token counting in the browser, on top of js-tiktoken.
//
// js-tiktoken ships the cl100k_base BPE ranks as its own module. Importing it eagerly
// would put ~1 MB of base64 into the page bundle, so the worker loads it with a dynamic
// import the first time a count is actually needed and reports "loading" until then.
// The ranks module is the same file the production bundle contains, and the counts it
// produces are checked against the Python tiktoken package by
// scripts/token_parity_check.cjs (fixture: scripts/fixtures/token_parity.json).
import { tokenizeRefusal } from './tokenCount';

interface Ranks {
  explicit_n_vocab: number;
  pat_str: string;
  special_tokens: Record<string, number>;
  bpe_ranks: string;
}

interface Encoder {
  encode(text: string, allowedSpecial?: unknown, disallowedSpecial?: unknown): number[];
}

export type TokenizerStatus = 'idle' | 'loading' | 'ready' | 'unavailable';

let encoder: Encoder | null = null;
let loadError: string | null = null;
let loading: Promise<Encoder | null> | null = null;

async function load(): Promise<Encoder | null> {
  const [{ Tiktoken }, ranksModule] = await Promise.all([
    import('js-tiktoken/lite'),
    import('js-tiktoken/ranks/cl100k_base'),
  ]);
  const ranks = (ranksModule.default ?? ranksModule) as unknown as Ranks;
  return new Tiktoken(ranks) as unknown as Encoder;
}

/**
 * Load (once) the cl100k encoder. Resolves to ``null`` if the ranks cannot be loaded,
 * which the caller reports as "unavailable" rather than substituting an estimate.
 */
export function ensureTokenizer(): Promise<Encoder | null> {
  if (encoder) return Promise.resolve(encoder);
  if (loadError) return Promise.resolve(null);
  if (!loading) {
    loading = load().then(
      (enc) => {
        encoder = enc;
        return enc;
      },
      (err: unknown) => {
        loadError = err instanceof Error ? err.message : String(err);
        loading = null;
        return null;
      },
    );
  }
  return loading;
}

export function tokenizerStatus(): TokenizerStatus {
  if (encoder) return 'ready';
  if (loadError) return 'unavailable';
  return loading ? 'loading' : 'idle';
}

export function tokenizerLoadError(): string | null {
  return loadError;
}

/**
 * Build the counter the worker hands to ``optimize``. The encoder is already loaded by
 * the time this is called (the worker awaits ``ensureTokenizer`` first).
 */
export function makeCounter(): (text: string) => number | null {
  return (text: string): number | null => {
    if (!encoder) return null;
    if (tokenizeRefusal(text)) return null;
    try {
      // 'all' allowed special tokens with none disallowed reproduces the Python SDK's
      // encode(text, disallowed_special=()), which is what every recorded figure uses.
      return encoder.encode(text, 'all', []).length;
    } catch {
      return null;
    }
  };
}