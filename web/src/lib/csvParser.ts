// Quote-aware CSV/TSV reader.
//
// Fields are parsed by a state machine rather than by splitting on the delimiter, so a
// quoted field may contain the delimiter, an escaped (""") quote, or a newline. Values are
// typed by content: integers JavaScript can hold exactly become numbers, integers it cannot
// become BigInt (never a rounded double), true/false become booleans, empty cells become
// null. Anything ragged is reported, not skipped -- a silently dropped row is a wrong
// answer, and the engine downstream would never know.

export type CellValue = string | number | boolean | null | bigint;

export interface ParseResult {
  rows: Record<string, CellValue>[];
  columns: string[];
  error: string | null;
}

/** 1-based line number of the start of each parsed record, for error messages. */
interface RawRecord {
  cells: string[];
  line: number;
}

interface ScanResult {
  records: RawRecord[];
  error: string | null;
}

function scan(text: string, delimiter: string): ScanResult {
  const records: RawRecord[] = [];
  let cells: string[] = [];
  let field = '';
  let quoted = false;
  let line = 1;
  let lineStart = 1;
  let i = 0;
  const n = text.length;

  const endField = () => {
    cells.push(field);
    field = '';
  };
  const endRecord = () => {
    endField();
    records.push({ cells, line: lineStart });
    cells = [];
  };

  while (i < n) {
    const ch = text[i];

    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i += 2;
          continue;
        }
        quoted = false;
        i += 1;
        // RFC 4180: nothing may follow a closing quote but the delimiter or a line break.
        const next = text[i];
        if (next !== undefined && next !== delimiter && next !== '\n' && next !== '\r') {
          return {
            records,
            error: `line ${line}: unexpected ${JSON.stringify(next)} after a closing quote`,
          };
        }
        continue;
      }
      if (ch === '\n') line += 1;
      field += ch;
      i += 1;
      continue;
    }

    if (ch === '"' && field === '') {
      quoted = true;
      i += 1;
      continue;
    }

    if (ch === delimiter) {
      endField();
      i += 1;
      continue;
    }

    if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i += 1;
      endRecord();
      line += 1;
      lineStart = line;
      i += 1;
      continue;
    }

    field += ch;
    i += 1;
  }

  if (quoted) {
    return { records, error: `line ${lineStart}: unterminated quoted field` };
  }
  // A trailing newline leaves nothing behind; anything else is a final record.
  if (field !== '' || cells.length > 0) endRecord();

  return { records, error: null };
}

function inferType(raw: string): CellValue {
  if (raw === '' || raw === 'null' || raw === 'None') return null;
  if (raw === 'true' || raw === 'True') return true;
  if (raw === 'false' || raw === 'False') return false;

  // Integers: exact at any magnitude. JavaScript rounds anything past 2^53, so those stay
  // BigInt and the engine round-trips them unchanged.
  if (/^[+-]?[0-9]+$/.test(raw)) {
    const n = BigInt(raw);
    if (n > BigInt(Number.MAX_SAFE_INTEGER) || n < BigInt(Number.MIN_SAFE_INTEGER)) return n;
    return Number(n);
  }

  if (/^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?$/.test(raw)) {
    const num = Number(raw);
    if (Number.isFinite(num)) return num;
  }

  return raw;
}

export function parseDelimited(text: string, delimiter: string = ','): ParseResult {
  // A UTF-8 byte-order mark would otherwise become part of the first column's name.
  const body = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
  const { records, error } = scan(body, delimiter);
  if (error) return { rows: [], columns: [], error };

  // Blank lines carry no data; drop them before the header is chosen.
  const kept = records.filter(r => !(r.cells.length === 1 && r.cells[0] === ''));
  if (kept.length < 2) {
    return { rows: [], columns: [], error: 'Need at least a header row and one data row' };
  }

  const columns = kept[0].cells.map(c => c.trim());
  if (columns.some(c => c === '')) {
    return { rows: [], columns: [], error: 'Invalid header: empty column names' };
  }
  const seen = new Set<string>();
  for (const c of columns) {
    if (seen.has(c)) {
      return { rows: [], columns: [], error: `duplicate column name ${JSON.stringify(c)}` };
    }
    seen.add(c);
  }

  const rows: Record<string, CellValue>[] = [];
  for (let k = 1; k < kept.length; k++) {
    const rec = kept[k];
    if (rec.cells.length !== columns.length) {
      return {
        rows: [],
        columns: [],
        error: `line ${rec.line}: row has ${rec.cells.length} fields, but the header has ${columns.length}`,
      };
    }
    const row: Record<string, CellValue> = {};
    columns.forEach((col, j) => {
      row[col] = inferType(rec.cells[j].trim());
    });
    rows.push(row);
  }

  return { rows, columns, error: null };
}