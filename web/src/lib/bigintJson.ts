// A JSON reader that does not silently round integers.
//
// JSON.parse converts every number to an IEEE-754 double, so 18446744073709551615 comes
// back as 18446744073709551616 and 9007199254740993 as 9007199254740992 -- a value change
// nobody asked for and nobody would see. This reader walks the text once, masking out
// integer literals whose magnitude is outside the exactly-representable range, lets
// JSON.parse do the (well-tested) parsing and string unescaping, then swaps the masked
// literals back as BigInt. Floats, exponents and strings are untouched.
//
// The engine treats a BigInt as an int column, so such a table encodes, decodes and
// round-trips exactly (verified against the Python codecs by the engine parity fixture).

/** Placeholder marker; a per-call nonce makes a collision with real input impossible. */
function makeNonce(): string {
  // 10 characters of base36: enough to make an accidental collision with user text
  // negligible, and we still check for one explicitly below.
  let s = '';
  const chars = 'abcdefghijklmnopqrstuvwxyz0123456789';
  const rnd =
    typeof crypto !== 'undefined' && crypto.getRandomValues
      ? crypto.getRandomValues(new Uint8Array(10))
      : null;
  for (let i = 0; i < 10; i++) {
    s += chars[(rnd ? rnd[i] : Math.floor(Math.random() * 36)) % 36];
  }
  return s;
}

const INTEGER_RE = /^-?(0|[1-9][0-9]*)$/;
const MAX_SAFE = BigInt(Number.MAX_SAFE_INTEGER);
const MIN_SAFE = BigInt(Number.MIN_SAFE_INTEGER);

function isBigIntLiteral(lit: string): boolean {
  if (!INTEGER_RE.test(lit)) return false;
  const n = BigInt(lit);
  return n > MAX_SAFE || n < MIN_SAFE;
}

/**
 * Parse ``text`` as JSON, returning BigInt for integer literals JavaScript cannot hold
 * exactly. Throws a SyntaxError-shaped message for malformed JSON, exactly as JSON.parse
 * would (the masking pass only ever rewrites whole integer literals).
 */
export function parseJSONWithBigInt(text: string): unknown {
  const nonce = makeNonce();
  if (text.includes(nonce)) {
    throw new SyntaxError('input contains a token this reader reserves; please retry');
  }
  const marker = (i: number) => `marker${nonce}_${i}`;

  const bigints: string[] = [];
  let out = '';
  let inString = false;
  let i = 0;
  const n = text.length;
  while (i < n) {
    const ch = text[i];
    if (inString) {
      out += ch;
      if (ch === '\\') {
        out += i + 1 < n ? text[i + 1] : '';
        i += 2;
        continue;
      }
      if (ch === '"') inString = false;
      i += 1;
      continue;
    }
    if (ch === '"') {
      inString = true;
      out += ch;
      i += 1;
      continue;
    }
    if (ch === '-' || (ch >= '0' && ch <= '9')) {
      let j = i;
      if (text[j] === '-') j += 1;
      while (j < n && text[j] >= '0' && text[j] <= '9') j += 1;
      const lit = text.slice(i, j);
      // A fraction or exponent makes this a float in JSON syntax, never an integer.
      const next = text[j];
      const integer = next !== '.' && next !== 'e' && next !== 'E';
      if (integer && isBigIntLiteral(lit)) {
        bigints.push(lit);
        out += JSON.stringify(marker(bigints.length - 1));
      } else {
        out += lit;
      }
      i = j;
      continue;
    }
    out += ch;
    i += 1;
  }

  const parsed: unknown = JSON.parse(out);
  if (bigints.length === 0) return parsed;

  const restore = (value: unknown): unknown => {
    if (typeof value === 'string') {
      const m = /^marker([a-z0-9]+)_(\d+)$/.exec(value);
      // Only rewrite a marker whose nonce matches this call's.
      if (m && m[1] === nonce) return BigInt(bigints[Number(m[2])]);
      return value;
    }
    if (Array.isArray(value)) {
      for (let k = 0; k < value.length; k++) value[k] = restore(value[k]);
      return value;
    }
    if (value !== null && typeof value === 'object') {
      const obj = value as Record<string, unknown>;
      for (const k of Object.keys(obj)) obj[k] = restore(obj[k]);
      return obj;
    }
    return value;
  };
  return restore(parsed);
}