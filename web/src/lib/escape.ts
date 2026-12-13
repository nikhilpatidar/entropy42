// Faithful TypeScript port of entropy42/codecs/tabular.py escape/split_row
const ESCAPE_MAP: Record<string, string> = {
  '\\': '\\\\', '"': '\\"', '\n': '\\n', '\r': '\\r', '\t': '\\t',
};
const UNESCAPE_MAP: Record<string, string> = {
  'n': '\n', 'r': '\r', 't': '\t', '\\': '\\', '"': '"',
};

export function escape(s: string, delim: string = ','): string {
  if (s === '') return '""';
  const need = delim.includes(s) || s.includes('"') || s.includes('\\') ||
    s.includes('\n') || s.includes('\r') || s.includes('\t') || s !== s.trim();
  if (!need) return s;
  let out = '';
  for (const ch of s) {
    out += ESCAPE_MAP[ch] ?? ch;
  }
  return '"' + out + '"';
}

export function splitRow(line: string, delim: string = ','): string[] {
  const out: string[] = [];
  let buf = '';
  let i = 0;
  const n = line.length;
  let quoted = false;
  while (i < n) {
    const c = line[i];
    if (quoted) {
      if (c === '\\' && i + 1 < n) {
        buf += UNESCAPE_MAP[line[i + 1]] ?? line[i + 1];
        i += 2;
        continue;
      }
      if (c === '"') {
        quoted = false;
        i += 1;
        continue;
      }
      buf += c;
      i += 1;
      continue;
    }
    if (c === '"' && buf === '') {
      quoted = true;
      i += 1;
      continue;
    }
    if (c === delim) {
      out.push(buf);
      buf = '';
      i += 1;
      continue;
    }
    buf += c;
    i += 1;
  }
  if (quoted) throw new Error('unterminated quote');
  out.push(buf);
  return out;
}

// Header token encoding (percent-encode for col:type in header)
const SAFE_CHARS = new Set(['~', '_', '.', '-']);

function percentEncode(s: string): string {
  let result = '';
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    const code = ch.charCodeAt(0);
    if (
      (code >= 65 && code <= 90) || // A-Z
      (code >= 97 && code <= 122) || // a-z
      (code >= 48 && code <= 57) || // 0-9
      SAFE_CHARS.has(ch)
    ) {
      result += ch;
    } else {
      const encoded = encodeURIComponent(ch);
      result += encoded.toUpperCase();
    }
  }
  return result;
}

function percentDecode(s: string): string {
  return decodeURIComponent(s);
}

// Python quote(escape(c, " "), safe="~_.-")
// Python urllib.parse.quote replaces non-safe chars with %XX
function tokenEncode(c: string): string {
  const escaped = escape(c, ' ');
  return percentEncode(escaped);
}

function untokenEncode(t: string): string {
  const decoded = percentDecode(t);
  if (decoded.startsWith('"')) {
    return splitRow(decoded, ' ')[0];
  }
  return decoded;
}