// Quote-aware CSV/TSV parser that preserves large integers.
// Does NOT split on commas naively; handles quoted fields with embedded delimiters,
// newlines, and escaped quotes.

export interface ParseResult {
  rows: Record<string, string | number | boolean | null>[];
  columns: string[];
  error: string | null;
}

export function parseDelimited(text: string, delimiter: string = ','): ParseResult {
  const lines = splitLines(text);
  if (lines.length < 2) {
    return { rows: [], columns: [], error: 'Need at least a header row and one data row' };
  }

  const headerLine = lines[0];
  const columns = parseRow(headerLine, delimiter);
  if (columns.length === 0 || columns.some(c => c === '')) {
    return { rows: [], columns: [], error: 'Invalid header: empty column names' };
  }

  const rows: Record<string, string | number | boolean | null>[] = [];
  for (let i = 1; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue; // skip empty lines
    const cells = parseRow(line, delimiter);
    if (cells.length !== columns.length) continue; // skip malformed rows
    const row: Record<string, string | number | boolean | null> = {};
    columns.forEach((col, j) => {
      const raw = cells[j];
      row[col] = inferType(raw);
    });
    rows.push(row);
  }

  return { rows, columns, error: rows.length === 0 ? 'No valid data rows parsed' : null };
}

function splitLines(text: string): string[] {
  // Need to handle quoted fields that span multiple lines
  const lines: string[] = [];
  let current = '';
  let inQuote = false;
  let i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (ch === '"' && !inQuote) {
      inQuote = true;
      current += ch;
    } else if (ch === '"' && inQuote) {
      // Check for escaped quote
      if (i + 1 < text.length && text[i + 1] === '"') {
        current += '""';
        i += 2;
        continue;
      }
      inQuote = false;
      current += ch;
    } else if ((ch === '\n' || ch === '\r') && !inQuote) {
      if (ch === '\r' && i + 1 < text.length && text[i + 1] === '\n') i++;
      if (current.trim()) lines.push(current.trim());
      current = '';
    } else {
      current += ch;
    }
    i++;
  }
  if (current.trim()) lines.push(current.trim());
  return lines;
}

function parseRow(line: string, delimiter: string): string[] {
  const result: string[] = [];
  let i = 0;
  const n = line.length;

  while (i < n) {
    if (line[i] === '"') {
      // Quoted field
      i++; // skip opening quote
      let field = '';
      while (i < n) {
        if (line[i] === '"') {
          if (i + 1 < n && line[i + 1] === '"') {
            field += '"';
            i += 2;
          } else {
            i++; // skip closing quote
            break;
          }
        } else {
          field += line[i];
          i++;
        }
      }
      result.push(field);
      // Skip delimiter after closing quote
      if (i < n && line[i] === delimiter) i++;
    } else {
      // Unquoted field
      let field = '';
      while (i < n && line[i] !== delimiter) {
        field += line[i];
        i++;
      }
      result.push(field.trim());
      if (i < n && line[i] === delimiter) i++;
    }
  }

  return result;
}

function inferType(raw: string): string | number | boolean | null {
  if (raw === '' || raw === 'null' || raw === 'None') return null;
  if (raw === 'true' || raw === 'True') return true;
  if (raw === 'false' || raw === 'False') return false;

  // Check for large integers that exceed MAX_SAFE_INTEGER
  if (/^-?\d+$/.test(raw)) {
    const num = Number(raw);
    if (Number.isSafeInteger(num)) return num;
    // Large integer: store as string to preserve exact value
    return raw;
  }

  // Floats
  if (/^-?\d+\.?\d*([eE][+-]?\d+)?$/.test(raw) || /^-?\.\d+([eE][+-]?\d+)?$/.test(raw)) {
    const num = parseFloat(raw);
    if (isFinite(num)) return num;
  }

  // Default: string
  return raw;
}