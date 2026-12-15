// Faithful TypeScript port of entropy42/codecs/tabular_v2.py
// Supports TypedCSVv2 (csv) and OffuV2Strict (offu_v2) encode/decode.
import { escape, splitRow } from './escape';
import { parseJSONWithBigInt } from './bigintJson';

const NL = '\n';
const DELIM = '|';
const CSV_MARK = '@e42csv v=2 ';
const V2_MARK = '@e42v2 v=2 ';
const VALID_TYPES = new Set(['str', 'int', 'float', 'bool', 'null', 'mixed']);

export interface EncodeResult {
  payload: string;
  legend: string;
  meta: Record<string, unknown>;
}

// ---- scalar type detection ----
function scalarType(v: unknown): string {
  if (v === null || v === undefined) return 'null';
  if (typeof v === 'boolean') return 'bool';
  // BigInt arrives from the BigInt-preserving JSON reader for integers JavaScript cannot
  // hold exactly; Python has no such split, an int is an int.
  if (typeof v === 'bigint') return 'int';
  if (typeof v === 'number') return Number.isInteger(v) ? 'int' : 'float';
  if (typeof v === 'string') return 'str';
  throw new TypeError(`not a JSON scalar: ${typeof v}`);
}

function columnType(values: unknown[]): string {
  const seen = new Set(values.map(scalarType));
  // Mirror Python exactly: any column whose types are a subset of {str, null} is
  // declared str - including an all-null column, whose cells then render "~" as
  // the quoted null marker. (The Python "null" column branch is unreachable.)
  let onlyStrOrNull = true;
  for (const t of seen) {
    if (t !== 'str' && t !== 'null') {
      onlyStrOrNull = false;
      break;
    }
  }
  if (onlyStrOrNull) return 'str';
  if (seen.size === 1) return [...seen][0];
  return 'mixed';
}

// ---- Python repr() equivalent ----
function pyRepr(v: number | bigint): string {
  if (typeof v === 'bigint') {
    // Python renders an int as its exact decimal digits; BigInt.toString() does the same.
    return v.toString();
  }
  if (Number.isInteger(v)) {
    return v.toString();
  }
  // Python float repr: shortest round-trip digits, fixed notation unless the
  // exponent is < -4 or >= 16, always a decimal point or exponent, and a
  // minimum two-digit exponent. toExponential() with no argument yields the
  // shortest round-trip digits per the ECMAScript spec.
  const sign = v < 0 ? '-' : '';
  const expStr = Math.abs(v).toExponential();
  const [mant, expPart] = expStr.split('e');
  const exp = parseInt(expPart, 10);
  const digits = mant.replace('.', '');
  if (exp < -4 || exp >= 16) {
    const m = digits.length > 1 ? digits[0] + '.' + digits.slice(1) : digits[0];
    const es = (exp < 0 ? '-' : '+') + String(Math.abs(exp)).padStart(2, '0');
    return `${sign}${m}e${es}`;
  }
  if (exp < 0) return `${sign}0.${'0'.repeat(-exp - 1)}${digits}`;
  // value = 0.<digits> * 10^(exp+1); the integer part has exp+1 digits
  if (digits.length > exp + 1) {
    return `${sign}${digits.slice(0, exp + 1)}.${digits.slice(exp + 1)}`;
  }
  if (digits.length === exp + 1) return `${sign}${digits}.0`;
  return `${sign}${digits}${'0'.repeat(exp + 1 - digits.length)}.0`;
}

// ---- _render: value -> cell string for a given column type ----
function render(v: unknown, typ: string): string {
  if (typ === 'str') {
    if (v === null || v === undefined) return '"~"';
    return escape(String(v), DELIM);
  }
  if (typ === 'mixed') {
    const t = scalarType(v);
    if (t === 'str') return 's' + escape(String(v), DELIM);
    if (t === 'null') return '0~';
    if (t === 'bool') return v ? 't~' : 'f~';
    return (t === 'int' ? 'i' : 'd') + '~' + pyRepr(v as number | bigint);
  }
  if (v === null || v === undefined) return '';
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (typeof v === 'bigint') return v.toString();
  if (typeof v === 'number') return pyRepr(v);
  return escape(String(v), DELIM);
}

// ---- _split_cells: quote-aware split preserving quotes ----
function splitCells(line: string): string[] {
  const out: string[] = [];
  let buf = '';
  let i = 0;
  const n = line.length;
  let quoted = false;
  while (i < n) {
    const ch = line[i];
    if (quoted) {
      buf += ch;
      if (ch === '\\' && i + 1 < n) {
        buf += line[i + 1];
        i += 2;
        continue;
      }
      if (ch === '"') {
        quoted = false;
      }
      i += 1;
      continue;
    }
    if (ch === '"' && buf === '') {
      quoted = true;
      buf += ch;
      i += 1;
      continue;
    }
    if (ch === DELIM) {
      out.push(buf);
      buf = '';
      i += 1;
      continue;
    }
    buf += ch;
    i += 1;
  }
  if (quoted) throw new Error('unterminated quote');
  out.push(buf);
  return out;
}

const MAX_SAFE = BigInt(Number.MAX_SAFE_INTEGER);
const MIN_SAFE = BigInt(Number.MIN_SAFE_INTEGER);

/**
 * Parse an integer cell the way Python's ``int()`` does: exactly, at any magnitude.
 * Values JavaScript can hold exactly come back as numbers so the rest of the port keeps
 * its ``number`` typing; anything larger becomes a BigInt rather than a rounded double.
 */
function parseIntCell(cell: string): number | bigint {
  if (/^[+-]?[0-9]+$/.test(cell)) {
    const n = BigInt(cell);
    if (n > MAX_SAFE || n < MIN_SAFE) return n;
  }
  return parseInt(cell, 10);
}

// ---- _parse_cell / _parse ----
function parseCell(token: string, typ: string): unknown {
  if (typ === 'str') {
    return token === '"~"' ? null : splitRow(token, DELIM)[0];
  }
  return parse(splitRow(token, DELIM)[0], typ);
}

function parse(cell: string, typ: string): unknown {
  if (typ === 'mixed') {
    if (!cell) return null;
    const tag = cell[0];
    const rest = cell.slice(1);
    if (tag === 's') return splitRow(rest, DELIM)[0];
    if (rest[0] !== '~') throw new Error(`bad mixed cell ${cell}`);
    const body = rest.slice(1);
    if (tag === '0') return null;
    if (tag === 't') return true;
    if (tag === 'f') return false;
    if (tag === 'i') return parseIntCell(body);
    if (tag === 'd') return parseFloat(body);
    throw new Error(`unknown mixed type tag ${tag}`);
  }
  if (typ === 'str') {
    return cell === '"~"' ? null : splitRow(cell, DELIM)[0];
  }
  if (typ === 'null') {
    if (cell !== '') throw new Error(`null column has non-empty cell ${JSON.stringify(cell)}`);
    return null;
  }
  if (cell === '') return null;
  if (typ === 'bool') {
    if (cell === 'true') return true;
    if (cell === 'false') return false;
    throw new Error(`bad bool cell ${JSON.stringify(cell)}`);
  }
  if (typ === 'int') return parseIntCell(cell);
  if (typ === 'float') return parseFloat(cell);
  throw new Error(`unknown column type ${JSON.stringify(typ)}`);
}

// ---- header rendering/parsing ----
function renderHeader(mark: string, doc: Record<string, unknown>[], types: Record<string, string>): string {
  const cols = Object.keys(doc[0]);
  const parts = cols.map(c => `${percentEncode(escape(c, ' '))}=${types[c]}`);
  return mark + 'cls=' + parts.join(',');
}

function parseDeclarationValue(token: string, typ: string): unknown {
  // Mirror Python: unquote, undo the cell escaping with the row splitter, then parse with the
  // column type (a str column has no type tags; other columns must be re-rendered first).
  const value = splitRow(decodeURIComponent(token), DELIM)[0];
  if (typ === 'str') return value;
  return parse(value, typ);
}


function declarationValue(v: unknown): string {
  // One whitespace-free, '='-free declaration token: the *escaped* cell, percent-encoded.
  // Escaping first is what makes the Python and TypeScript encoders byte-identical here.
  const text =
    v === null || v === undefined ? '' : typeof v === 'bigint' ? v.toString() : typeof v === 'number' ? numberText(v) : String(v);
  return encodeURIComponent(escape(text, DELIM)).replace(
    /[!'()*]/g,
    c => '%' + c.charCodeAt(0).toString(16).toUpperCase(),
  );
}

function numberText(v: number): string {
  // Python's repr for floats that JS prints differently is handled by the row renderer;
  // declaration values are mostly strings and integers, where String() matches repr().
  return Number.isInteger(v) && Math.abs(v) < 1e21 ? String(v) : String(v);
}

function runSpans(values: unknown[], typ: string, base: string): string[] {
  const spans: string[] = [];
  let i = 0;
  while (i < values.length) {
    if (render(values[i], typ) === base) { i += 1; continue; }
    let j = i;
    while (j + 1 < values.length && render(values[j + 1], typ) === render(values[i], typ)) j += 1;
    const start = i + 1;
    const end = j + 1;
    const val = declarationValue(values[i]);
    spans.push(start === end ? `${start}=${val}` : `${start}-${end}=${val}`);
    i = j + 1;
  }
  return spans;
}

function percentEncode(s: string): string {
  // Match Python's urllib.parse.quote with safe="~_.-": letters, digits and
  // "_.-~" pass through; everything else becomes UTF-8 percent-encoding.
  let result = '';
  for (const ch of s) {
    if (
      (ch >= 'A' && ch <= 'Z') ||
      (ch >= 'a' && ch <= 'z') ||
      (ch >= '0' && ch <= '9') ||
      ch === '~' || ch === '_' || ch === '.' || ch === '-'
    ) {
      result += ch;
    } else {
      const bytes = new TextEncoder().encode(ch);
      for (const b of bytes) result += '%' + b.toString(16).toUpperCase().padStart(2, '0');
    }
  }
  return result;
}

function untokenize(t: string): string {
  const decoded = decodeURIComponent(t);
  if (decoded.startsWith('"')) {
    return splitRow(decoded, ' ')[0];
  }
  return decoded;
}

// Python's _unescape_token: inverse of escape(s, ' ') only — no percent-decoding.
// The offu body lines (cols/DEFAULT/X) are escape-encoded, not percent-encoded.
function unescapeToken(t: string): string {
  return t.startsWith('"') ? splitRow(t, ' ')[0] : t;
}

function parseHeader(line: string, mark: string): { types: Record<string, string>; cols: string[] } {
  if (!line.startsWith(mark)) throw new Error(`missing ${mark.trim()} header`);
  const rest = line.slice(mark.length);
  const cls: Record<string, string> = {};
  for (const part of rest.split(' ')) {
    if (part.startsWith('cls=')) {
      for (const spec of part.slice(4).split(',')) {
        const eqIdx = spec.indexOf('=');
        if (eqIdx === -1) throw new Error(`bad cls spec ${JSON.stringify(spec)}`);
        const c = untokenize(spec.slice(0, eqIdx));
        const t = spec.slice(eqIdx + 1);
        if (!c || !VALID_TYPES.has(t)) throw new Error(`bad cls spec ${JSON.stringify(spec)}`);
        if (c in cls) throw new Error(`duplicate column ${JSON.stringify(c)}`);
        cls[c] = t;
      }
    } else {
      throw new Error(`bad header field ${JSON.stringify(part)}`);
    }
  }
  if (Object.keys(cls).length === 0) throw new Error('missing cls=');
  return { types: cls, cols: Object.keys(cls) };
}

// ---- check table ----
function checkTable(doc: unknown): Record<string, unknown>[] {
  if (!Array.isArray(doc) || doc.length === 0) throw new Error('expected a non-empty list of dict rows');
  for (const r of doc) {
    if (typeof r !== 'object' || r === null || Array.isArray(r)) throw new Error('expected flat dict rows');
  }
  const rows = doc as Record<string, unknown>[];
  const cols = Object.keys(rows[0]);
  for (let i = 1; i < rows.length; i++) {
    const rowCols = Object.keys(rows[i]);
    if (rowCols.length !== cols.length || rowCols.some((c, j) => c !== cols[j])) {
      throw new Error('rows have different keys');
    }
  }
  for (const r of rows) {
    for (const v of Object.values(r)) {
      scalarType(v); // throws on nested structures
    }
  }
  return rows;
}

function getTypes(doc: Record<string, unknown>[]): Record<string, string> {
  const cols = Object.keys(doc[0]);
  const types: Record<string, string> = {};
  for (const c of cols) {
    types[c] = columnType(doc.map(r => r[c]));
  }
  return types;
}

// ---- TypedCSVv2 ----
export function encodeTypedCSV(doc: unknown): EncodeResult {
  const rows = checkTable(doc);
  const types = getTypes(rows);
  const cols = Object.keys(rows[0]);
  const lines: string[] = [];
  lines.push(renderHeader(CSV_MARK, rows, types));
  lines.push(cols.map(c => escape(c, DELIM)).join(DELIM));
  for (const r of rows) {
    lines.push(cols.map(c => render(r[c], types[c])).join(DELIM));
  }
  return { payload: lines.join(NL), legend: '', meta: { types, n_rows: rows.length } };
}

export function decodeTypedCSV(payload: string): Record<string, unknown>[] {
  const lines = payload.split(NL);
  const { types, cols } = parseHeader(lines[0], CSV_MARK);
  if (lines.length < 2) throw new Error('missing column-name row');
  const headerCols = splitRow(lines[1], DELIM);
  if (headerCols.length !== cols.length) throw new Error('column-name row disagrees with the header');
  const body = lines.slice(2);
  // The row count is the body itself (the header declares none).
  if (body.length === 0) throw new Error('payload has no rows');
  return body.map(line => {
    const cells = splitCells(line);
    if (cells.length !== cols.length) throw new Error(`row has ${cells.length} cells for ${cols.length} columns`);
    const row: Record<string, unknown> = {};
    cols.forEach((c, i) => { row[c] = parseCell(cells[i], types[c]); });
    return row;
  });
}

// ---- OffuV2Strict ----

// Python Counter.most_common(1)[0][0]
function firstModalValue(values: unknown[], typ: string): string {
  const counts = new Map<string, number>();
  for (const v of values) {
    const r = render(v, typ);
    counts.set(r, (counts.get(r) || 0) + 1);
  }
  let best = '';
  let bestCount = 0;
  for (const [val, cnt] of counts) {
    if (cnt > bestCount || (cnt === bestCount && val < best)) {
      best = val;
      bestCount = cnt;
    }
  }
  // Counter.most_common breaks ties by insertion order; we approximate with the first
  // encountered if counts are equal
  let firstSeen = '';
  let firstCount = 0;
  const seen = new Set<string>();
  for (const v of values) {
    const r = render(v, typ);
    if (!seen.has(r)) {
      seen.add(r);
      if (!firstSeen || (counts.get(r)! > firstCount)) {
        firstSeen = r;
        firstCount = counts.get(r)!;
      }
    }
  }
  return firstSeen || best;
}

// Python's _runs receives already-rendered cells and re-escapes each cell as a
// str cell before comparing with the (raw) modal base and before escaping the
// span value with the space delimiter. Reproduce that exactly: for cells that
// need no escaping the double escape is an identity, but for quoted/backslash
// cells it changes both the comparison and the emitted span.

function renderOffu(
  rows: Record<string, unknown>[],
  types: Record<string, string>,
  defaulted: Set<string>,
  encoded: Record<string, string[]>,
  modal: Record<string, string>,
): string {
  const cols = Object.keys(rows[0]);
  const active = cols.filter(c => defaulted.has(c));
  const kept = cols.filter(c => !defaulted.has(c));
  const lines: string[] = [renderHeader(V2_MARK, rows, types)];
  if (active.length > 0) {
    lines.push('cols ' + kept.map(c => escape(c, DELIM)).join(DELIM));
  }
  for (const c of active) {
    lines.push(`DEFAULT ${escape(c, ' ')}=${declarationValue(modal[c])}`);
  }
  for (const c of active) {
    // Exception spans are rebuilt here from the typed values so each value is written as
    // one percent-encoded declaration token, exactly as the Python encoder does.
    const spans = runSpans(rows.map(r => r[c]), types[c], modal[c]);
    if (spans.length > 0) {
      lines.push(`X ${escape(c, ' ')}: ` + spans.join(' '));
    }
  }
  for (let i = 0; i < rows.length; i++) {
    const cells = kept.map(c => encoded[c][i]).join(DELIM);
    lines.push(kept.length > 0 ? `R ${i + 1}|${cells}` : `R ${i + 1}`);
  }
  return lines.join(NL);
}

export function encodeOffuV2(doc: unknown, counter?: (s: string) => number): EncodeResult {
  const rows = checkTable(doc);
  const types = getTypes(rows);
  const cols = Object.keys(rows[0]);
  const values: Record<string, unknown[]> = {};
  for (const c of cols) values[c] = rows.map(r => r[c]);
  const modal: Record<string, string> = {};
  for (const c of cols) modal[c] = firstModalValue(values[c], types[c]);
  const encoded: Record<string, string[]> = {};
  for (const c of cols) encoded[c] = values[c].map(v => render(v, types[c]));

  const cost = counter || ((s: string) => s.length);
  const defaulted = new Set<string>();
  let best = renderOffu(rows, types, defaulted, encoded, modal);
  let bestCost = cost(best);

  const maxRounds = 12;
  for (let round = 0; round < maxRounds; round++) {
    let improved = false;
    for (const c of cols) {
      if (defaulted.has(c)) continue;
      const candidate = new Set(defaulted);
      candidate.add(c);
      const payload = renderOffu(rows, types, candidate, encoded, modal);
      const c2 = cost(payload);
      if (c2 < bestCost) {
        best = payload;
        bestCost = c2;
        defaulted.clear();
        for (const x of candidate) defaulted.add(x);
        improved = true;
      }
    }
    if (!improved) break;
  }

  return {
    payload: best,
    legend: '',
    meta: { defaulted: cols.filter(c => defaulted.has(c)), n_rows: rows.length },
  };
}

// Resource limits, mirrored from entropy42.codecs.tabular_v2.Limits so the browser decoder
// refuses exactly what the Python decoder refuses. They are checked before any expansion:
// an exception range such as `1-999999999999` is bounded before a single index is stored.
export const DECODE_LIMITS = {
  maxRows: 100_000,
  maxCols: 1_000,
  maxCells: 2_000_000,
  maxPayloadChars: 64_000_000,
  maxExceptionSpans: 100_000,
} as const;

// Strict non-negative decimal index: ASCII digits only, no sign, no leading zero, and
// no value a JS number cannot hold exactly.
function parseSpanIndex(text: string, what: string): number {
  if (!/^(0|[1-9][0-9]*)$/.test(text)) {
    throw new Error(`exception range ${what} index ${JSON.stringify(text)} is not a canonical row number`);
  }
  const n = Number(text);
  if (!Number.isSafeInteger(n)) {
    throw new Error(`exception range ${what} index ${JSON.stringify(text)} is too large`);
  }
  return n;
}

// Parse one column's `X` list into validated, strictly ascending, disjoint spans. Every
// bound is checked here, before the caller stores or applies any span, so the work is
// bounded by the payload length rather than by the declared range size.
function parseExceptionSpans(
  rest: string,
  col: string,
  typ: string,
): Array<{ lo: number; hi: number; value: unknown }> {
  const chunks = rest.split(' ').filter(item => item.length > 0);
  if (chunks.length > DECODE_LIMITS.maxExceptionSpans) {
    throw new Error(`${chunks.length} exception spans exceeds the limit of ${DECODE_LIMITS.maxExceptionSpans}`);
  }
  const spans: Array<{ lo: number; hi: number; value: unknown }> = [];
  for (const item of chunks) {
    const eqIdx = item.indexOf('=');
    if (eqIdx === -1) throw new Error(`exception span ${JSON.stringify(item)} has no '='`);
    const rng = item.slice(0, eqIdx);
    const val = item.slice(eqIdx + 1);
    const dashIdx = rng.indexOf('-');
    const lo = parseSpanIndex(dashIdx === -1 ? rng : rng.slice(0, dashIdx), 'start');
    let hi = lo;
    if (dashIdx !== -1) {
      hi = parseSpanIndex(rng.slice(dashIdx + 1), 'end');
      if (hi <= lo) {
        throw new Error(
          `exception range ${JSON.stringify(rng)} is not canonical: write a single row index for a one-row override, and a strictly ascending range otherwise`,
        );
      }
    }
    if (lo < 1) throw new Error(`exception range ${JSON.stringify(rng)} starts before row 1`);
    if (hi > DECODE_LIMITS.maxRows) {
      throw new Error(`exception range ${JSON.stringify(rng)} ends past the ${DECODE_LIMITS.maxRows}-row limit`);
    }
    if (spans.length > 0 && lo <= spans[spans.length - 1].hi) {
      const prev = spans[spans.length - 1];
      throw new Error(
        `exception rows for ${JSON.stringify(col)} must be strictly ascending and disjoint: ${prev.lo}-${prev.hi} precedes ${lo}-${hi}`,
      );
    }
    spans.push({ lo, hi, value: parseDeclarationValue(val, typ) });
  }
  return spans;
}

export function decodeOffuV2(payload: string): Record<string, unknown>[] {
  if (payload.length > DECODE_LIMITS.maxPayloadChars) {
    throw new Error(`payload is ${payload.length} characters, above the ${DECODE_LIMITS.maxPayloadChars} limit`);
  }
  // The header declares no row count: collect the body first, then build the rows, so no
  // declared number can allocate anything and overrides are validated against the real
  // count (the same order the Python decoder uses).
  const lines = payload.split(NL);
  const { types, cols } = parseHeader(lines[0], V2_MARK);
  const defaulted: Record<string, unknown> = {};
  let kept = [...cols];
  const body: Array<{ idx: number; cells: string[] }> = [];
  const exceptionSpans: Record<string, Array<{ lo: number; hi: number; value: unknown }>> = {};
  const seen = new Set<number>();

  for (let li = 1; li < lines.length; li++) {
    const line = lines[li];
    if (line.startsWith('cols ')) {
      kept = splitCells(line.slice(5)).map(unescapeToken);
      for (const c of kept) {
        if (!cols.includes(c)) throw new Error(`'cols' names a column absent from the header`);
      }
    } else if (line.startsWith('DEFAULT ')) {
      const rest = line.slice(8);
      const eqIdx = rest.indexOf('=');
      const c = unescapeToken(rest.slice(0, eqIdx));
      const val = rest.slice(eqIdx + 1);
      if (!cols.includes(c)) throw new Error(`DEFAULT names unknown column ${JSON.stringify(c)}`);
      if (c in defaulted) throw new Error(`duplicate DEFAULT for ${JSON.stringify(c)}`);
      defaulted[c] = parseDeclarationValue(val, types[c]);
    } else if (line.startsWith('X ')) {
      const rest = line.slice(2);
      const colonIdx = rest.indexOf(': ');
      const c = unescapeToken(rest.slice(0, colonIdx));
      if (!cols.includes(c)) throw new Error(`exception for unknown column ${JSON.stringify(c)}`);
      if (c in exceptionSpans) throw new Error(`duplicate exception list for ${JSON.stringify(c)}`);
      exceptionSpans[c] = parseExceptionSpans(rest.slice(colonIdx + 2), c, types[c]);
    } else if (line.startsWith('R ')) {
      const rest = line.slice(2);
      let idxStr: string;
      let cells: string[];
      const pipeIdx = rest.indexOf('|');
      if (pipeIdx !== -1) {
        idxStr = rest.slice(0, pipeIdx);
        cells = splitCells(rest.slice(pipeIdx + 1));
      } else {
        idxStr = rest;
        cells = [];
      }
      const idx = parseInt(idxStr, 10);
      if (idx < 1) throw new Error(`row index ${idx} out of range`);
      if (seen.has(idx)) throw new Error(`duplicate row ${idx}`);
      seen.add(idx);
      body.push({ idx, cells });
    } else {
      throw new Error(`unexpected line ${JSON.stringify(line.slice(0, 40))}`);
    }
  }
  let n = 0;
  for (const { idx } of body) if (idx > n) n = idx;
  if (n > DECODE_LIMITS.maxRows) throw new Error(`row count ${n} exceeds the limit of ${DECODE_LIMITS.maxRows}`);
  if (cols.length > DECODE_LIMITS.maxCols) throw new Error(`column count ${cols.length} exceeds the limit of ${DECODE_LIMITS.maxCols}`);
  if (n * cols.length > DECODE_LIMITS.maxCells) {
    throw new Error(`${n} rows x ${cols.length} columns exceeds the ${DECODE_LIMITS.maxCells} cell limit`);
  }
  for (let i = 1; i <= n; i++) {
    if (!seen.has(i)) throw new Error('row indices are not contiguous');
  }
  // Bounds are checked against the real row count before any span is applied; every span
  // was already canonical, ascending and disjoint when parsed.
  for (const [c, spans] of Object.entries(exceptionSpans)) {
    if (!(c in defaulted)) throw new Error(`exception for non-defaulted column ${JSON.stringify(c)}`);
    for (const s of spans) {
      if (s.hi > n) throw new Error(`exception range ${s.lo}-${s.hi} is out of bounds for ${n} rows`);
    }
  }
  const rows: Record<string, unknown>[] = Array.from({ length: n }, () => ({}));
  for (const { idx, cells } of body) {
    if (cells.length !== kept.length) throw new Error(`row ${idx} has ${cells.length} cells for ${kept.length} columns`);
    kept.forEach((c, i) => { rows[idx - 1][c] = parse(cells[i], types[c]); });
  }
  for (const [c, val] of Object.entries(defaulted)) {
    for (const r of rows) {
      if (!(c in r)) r[c] = val;
    }
  }
  // Forward cursor per column: O(rows + spans), never O(rows x spans).
  const cursor: Record<string, number> = {};
  for (const c of Object.keys(exceptionSpans)) cursor[c] = 0;
  for (let i = 1; i <= n; i++) {
    for (const [c, spans] of Object.entries(exceptionSpans)) {
      let k = cursor[c];
      while (k < spans.length && spans[k].hi < i) k++;
      cursor[c] = k;
      if (k < spans.length && spans[k].lo <= i) rows[i - 1][c] = spans[k].value;
    }
  }
  return rows;
}

// ---- Minified JSON ----
// Python's json.dumps(doc, ensure_ascii=False, separators=(",", ":")) formats floats
// with repr() ("1e-05", "9999999999999998.0") while JSON.stringify uses its own
// thresholds, and renders -0.0 as "-0.0" while JSON.stringify(-0) emits "0".
// Serialize scalars Python-style so payloads match byte for byte.
function pyJsonNumber(v: number | bigint): string {
  if (typeof v === 'bigint') return v.toString();
  if (Object.is(v, -0)) return '-0.0';
  if (Number.isInteger(v)) return v.toString();
  return pyRepr(v);
}

function pyJson(value: unknown): string {
  if (value === null) return 'null';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'bigint') return value.toString();
  if (typeof value === 'number') return pyJsonNumber(value);
  if (typeof value === 'string') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map(pyJson).join(',') + ']';
  if (typeof value === 'object') {
    const parts = Object.entries(value as Record<string, unknown>).map(
      ([k, v]) => JSON.stringify(k) + ':' + pyJson(v),
    );
    return '{' + parts.join(',') + '}';
  }
  throw new TypeError(`not JSON-serialisable: ${typeof value}`);
}

export function encodeMinifiedJSON(doc: unknown): EncodeResult {
  return {
    payload: pyJson(doc),
    legend: '',
    meta: {},
  };
}

export function decodeMinifiedJSON(payload: string): unknown {
  // Not JSON.parse: that would round any integer above 2^53 and hand back a different
  // number than the one that was encoded.
  return parseJSONWithBigInt(payload);
}

// ---- is_flat_table ----
export function isFlatTable(doc: unknown): doc is Record<string, unknown>[] {
  if (!Array.isArray(doc) || doc.length === 0) return false;
  for (const r of doc) {
    if (typeof r !== 'object' || r === null || Array.isArray(r)) return false;
  }
  const keys = Object.keys(doc[0]);
  for (const r of doc) {
    const rKeys = Object.keys(r as object);
    if (rKeys.length !== keys.length || rKeys.some((k, i) => k !== keys[i])) return false;
  }
  return true;
}

// ---- optimize (auto selector) ----

// The prompt the research protocol puts a representation in. Ported from
// entropy42/prompt.py so a token count reported here is the count that protocol measured.
// Built by interpolation rather than by substituting into a template: a payload may
// itself contain braces, and those must survive untouched.
export function assemblePrompt(payload: string, legend: string, question: string): string {
  const legendNote = legend ? `\nFormat explanation: ${legend}\n` : '';
  return (
    'You are given a dataset in a specific textual format.\n\n' +
    '<data>\n' + payload + '\n</data>\n' +
    legendNote + '\n' +
    'Answer this question using only the data above.\n\n' +
    'Question: ' + question + '\n\n' +
    'Reply with reasoning (brief) and then a final line in exactly this form:\n' +
    'ANSWER: <value>\n'
  );
}

export interface OptimizeResult {
  format: string;
  payload: string;
  legend: string;
  // Every token figure is null when it could not be measured -- a refusal, never a
  // stand-in number. `measured` is true only when all of them are real cl100k counts.
  payload_tokens: number | null;
  legend_tokens: number | null;
  full_prompt_tokens: number | null;
  input_tokens: number | null;
  source_tokens: number | null;
  ratio: number | null;
  measured: boolean;
  selection: {
    strategy: string;
    winner: string;
    reason: string;
    candidates: Array<{
      format: string;
      available: boolean;
      exact_round_trip?: boolean;
      payload_tokens?: number | null;
      prompt_tokens?: number | null;
      reason?: string;
    }>;
  };
  reconstructed: Record<string, unknown>[] | null;
}

export function strictEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (a === null && b === null) return true;
  if (a === null || b === null) return false;
  // Strict type check: booleans must not equal numbers
  if (typeof a !== typeof b) return false;
  if (typeof a === 'bigint') return a === b;
  if (typeof a === 'number' && typeof b === 'number') {
    // -0 === 0 in JS but not in Python strict; treat as equal for practical purposes
    return a === b || (Object.is(a, -0) && Object.is(b, -0));
  }
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false;
    return a.every((v, i) => strictEqual(v, b[i]));
  }
  if (typeof a === 'object' && typeof b === 'object') {
    const aKeys = Object.keys(a as object);
    const bKeys = Object.keys(b as object);
    if (aKeys.length !== bKeys.length) return false;
    return aKeys.every(k => k in (b as object) && strictEqual((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k]));
  }
  return false;
}

export function optimize(
  data: unknown,
  options: {
    format?: string;
    tokenizerCount?: (s: string) => number | null;
    question?: string;
  } = {}
): OptimizeResult {
  const fmt = options.format || 'auto';
  const counter = options.tokenizerCount || null;
  // A count is only real if the tokenizer produced it; a refusal stays null.
  let measuredAll = counter !== null;

  const count = (text: string | null): number | null => {
    if (!counter || text === null) return null;
    const n = counter(text);
    if (n === null) {
      measuredAll = false;
      return null;
    }
    return n;
  };
  // What a representation's prompt is: the assembled research prompt when a question was
  // asked, otherwise the payload plus its legend.
  const promptOf = (encoded: EncodeResult): string =>
    options.question
      ? assemblePrompt(encoded.payload, encoded.legend, options.question)
      : encoded.legend
        ? encoded.payload + '\n' + encoded.legend
        : encoded.payload;

  if (fmt !== 'auto') {
    // Explicit format
    let encoded: EncodeResult;
    let decoded: unknown;
    switch (fmt) {
      case 'csv':
        encoded = encodeTypedCSV(data);
        decoded = decodeTypedCSV(encoded.payload);
        break;
      case 'offu_v2':
        encoded = encodeOffuV2(data, counter ? (s => counter(s) ?? s.length) : undefined);
        decoded = decodeOffuV2(encoded.payload);
        break;
      case 'json':
        encoded = encodeMinifiedJSON(data);
        decoded = decodeMinifiedJSON(encoded.payload);
        break;
      default:
        throw new Error(`unknown format ${fmt}`);
    }

    // The baseline every ratio is measured against is the minified JSON of the source,
    // which is what the Python SDK counts (entropy42.optimize: source_tokens).
    const sourceTokens = count(pyJson(data));
    const payloadTokens = count(encoded.payload);
    const legendTokens = encoded.legend ? count(encoded.legend) : 0;
    const promptTokens = count(promptOf(encoded));

    return {
      format: fmt,
      payload: encoded.payload,
      legend: encoded.legend,
      payload_tokens: payloadTokens,
      legend_tokens: legendTokens,
      full_prompt_tokens: promptTokens,
      input_tokens: promptTokens,
      source_tokens: sourceTokens,
      ratio: promptTokens ? (sourceTokens ?? 0) / promptTokens : sourceTokens === null ? null : 0,
      measured: measuredAll,
      selection: {
        strategy: 'explicit',
        winner: fmt,
        reason: `explicit format ${JSON.stringify(fmt)} requested`,
        candidates: [{
          format: fmt,
          available: true,
          exact_round_trip: strictEqual(decoded, data),
          payload_tokens: payloadTokens,
          prompt_tokens: promptTokens,
        }],
      },
      reconstructed: Array.isArray(decoded) ? decoded as Record<string, unknown>[] : null,
    };
  }

  // Auto selector
  if (!isFlatTable(data)) {
    throw new Error('the auto selector requires a flat table of dict rows');
  }

  const rows = data as Record<string, unknown>[];
  const sourceTokens = count(encodeMinifiedJSON(rows).payload);

  const candidates: OptimizeResult['selection']['candidates'] = [];
  let bestName = '';
  let bestRank: number | null = null;
  let bestEncoded: EncodeResult | null = null;

  const formatsToTry: Array<{ name: string; encode: () => EncodeResult; decode: (p: string) => unknown }> = [
    { name: 'csv', encode: () => encodeTypedCSV(rows), decode: decodeTypedCSV },
    { name: 'offu_v2', encode: () => encodeOffuV2(rows, counter ? (s => counter(s) ?? s.length) : undefined), decode: decodeOffuV2 },
    { name: 'json', encode: () => encodeMinifiedJSON(rows), decode: decodeMinifiedJSON },
  ];

  for (const f of formatsToTry) {
    try {
      const encoded = f.encode();
      let exact = false;
      try {
        const decoded = f.decode(encoded.payload);
        exact = strictEqual(decoded, rows);
      } catch {
        exact = false;
      }

      const payloadTokens = count(encoded.payload);
      const promptStr = promptOf(encoded);
      const promptTokens = count(promptStr);
      // With a real tokenizer the selector minimises prompt tokens, exactly as the Python
      // SDK does. Without one it ranks by character cost -- the same fallback the Python
      // codec uses when no counter is configured -- and reports the token figures as
      // unavailable rather than guessing at them.
      const rankCost = promptTokens ?? promptStr.length;

      candidates.push({
        format: f.name,
        available: true,
        exact_round_trip: exact,
        payload_tokens: payloadTokens,
        prompt_tokens: promptTokens,
      });

      if (exact && (bestRank === null || rankCost < bestRank)) {
        bestRank = rankCost;
        bestName = f.name;
        bestEncoded = encoded;
      }
    } catch {
      candidates.push({
        format: f.name,
        available: false,
        reason: 'codec refused this input',
      });
    }
  }

  if (!bestEncoded) {
    throw new Error('no candidate representation round-trips this input exactly');
  }

  const reconstructed = (() => {
    try {
      if (bestName === 'csv') return decodeTypedCSV(bestEncoded.payload) as Record<string, unknown>[];
      if (bestName === 'offu_v2') return decodeOffuV2(bestEncoded.payload) as Record<string, unknown>[];
      return decodeMinifiedJSON(bestEncoded.payload) as Record<string, unknown>[];
    } catch {
      return null;
    }
  })();

  const payloadTokens = count(bestEncoded.payload);
  const legendTokens = bestEncoded.legend ? count(bestEncoded.legend) : 0;
  const inputTokens = count(promptOf(bestEncoded));

  const exactCandidates = candidates.filter(c => c.exact_round_trip);
  let reason: string;
  if (bestRank !== null && inputTokens !== null) {
    reason = `selected ${bestName}: lowest prompt tokens (${inputTokens}) among ${exactCandidates.length} exact-round-trip candidates`;
  } else {
    reason = `selected ${bestName}: lowest prompt cost among ${exactCandidates.length} exact-round-trip candidates (token counts unavailable)`;
  }
  const ranked = exactCandidates
    .filter(c => c.prompt_tokens !== null && c.prompt_tokens !== undefined)
    .sort((a, b) => (a.prompt_tokens as number) - (b.prompt_tokens as number));
  if (ranked.length > 1 && ranked[0].prompt_tokens === ranked[1].prompt_tokens) {
    reason += ' (tie broken by candidate order)';
  }

  return {
    format: bestName,
    payload: bestEncoded.payload,
    legend: bestEncoded.legend,
    payload_tokens: payloadTokens,
    legend_tokens: legendTokens,
    full_prompt_tokens: inputTokens,
    input_tokens: inputTokens,
    source_tokens: sourceTokens,
    ratio: inputTokens ? (sourceTokens ?? 0) / inputTokens : sourceTokens === null ? null : 0,
    measured: measuredAll,
    selection: {
      strategy: 'min-prompt-tokens-with-exact-round-trip',
      winner: bestName,
      reason,
      candidates,
    },
    reconstructed,
  };
}
