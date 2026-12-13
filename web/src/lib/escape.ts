// Faithful TypeScript port of entropy42/codecs/tabular.py escape/split_row
const ESCAPE_MAP: Record<string, string> = {
  '\\': '\\\\', '"': '\\"', '\n': '\\n', '\r': '\\r', '\t': '\\t',
};
const UNESCAPE_MAP: Record<string, string> = {
  'n': '\n', 'r': '\r', 't': '\t', '\\': '\\', '"': '"',
};

export function escape(s: string, delim: string = ','): string {
  if (s === '') return '""';
  const need = s.includes(delim) || s.includes('"') || s.includes('\\') ||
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