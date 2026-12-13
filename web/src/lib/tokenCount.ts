// Pure decision logic for in-browser cl100k token counting, kept free of any
// js-tiktoken import so it can be compiled and checked on its own.
//
// js-tiktoken is a faithful port of the cl100k_base ranks (verified against the Python
// tiktoken package by scripts/token_parity_check.cjs), but its byte-pair merge is
// quadratic in the length of a single regex piece: a 1,000-character run of one letter
// costs ~80 ms, a 6,000-character run ~2.4 s. Real payloads tokenize in milliseconds;
// only long low-entropy stretches are slow. Rather than hang the worker on those, the
// counter refuses and the UI labels the figure unavailable -- a refusal is honest, a
// guessed number is not.
//
// The budget is the sum over every non-whitespace stretch of (length^2). Measured cost
// is roughly 0.08 ms per unit of budget, so MAX_BUDGET keeps the worst case near a second.

/** Refuse anything longer than this, whatever its shape. */
export const MAX_TOKENIZE_CHARS = 200_000;

/** Sum of (non-whitespace run length)^2 the counter is willing to process. */
export const MAX_BUDGET = 15_000_000;

export type Refusal = 'too-long' | 'too-repetitive' | null;

/** Why ``text`` cannot be tokenised faithfully in the browser, or ``null`` if it can. */
export function tokenizeRefusal(text: string): Refusal {
  if (text.length > MAX_TOKENIZE_CHARS) return 'too-long';
  let budget = 0;
  let run = 0;
  for (let i = 0; i < text.length; i++) {
    const code = text.charCodeAt(i);
    // \s as the tokenizer's regex sees it: space, tab, newline and the other ASCII
    // whitespace plus the Unicode space separators. A conservative ASCII-only test is
    // enough here -- it only ever over-counts the budget, never under-counts it for the
    // shapes that are actually slow.
    const isSpace =
      code === 0x20 ||
      (code >= 0x09 && code <= 0x0d) ||
      code === 0x85 ||
      code === 0xa0 ||
      code === 0x1680 ||
      (code >= 0x2000 && code <= 0x200a) ||
      code === 0x2028 ||
      code === 0x2029 ||
      code === 0x202f ||
      code === 0x205f ||
      code === 0x3000;
    if (isSpace) {
      budget += run * run;
      run = 0;
      if (budget > MAX_BUDGET) return 'too-repetitive';
    } else {
      run += 1;
      if (run * run > MAX_BUDGET) return 'too-repetitive';
    }
  }
  budget += run * run;
  return budget > MAX_BUDGET ? 'too-repetitive' : null;
}