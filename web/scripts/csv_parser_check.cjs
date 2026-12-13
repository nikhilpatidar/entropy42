#!/usr/bin/env node
// Cases the quote-aware CSV reader has to get right, checked directly against the
// TypeScript source rather than through a browser.
//
// tests/test_web_data.py compiles web/src/lib to CommonJS and then runs this file:
//
//   node scripts/csv_parser_check.cjs
'use strict';

const { parseDelimited } = require('../.parity-build/csvParser.js');

let passed = 0;
const failures = [];

function check(name, condition, detail) {
  if (condition) {
    passed += 1;
  } else {
    failures.push(`${name}${detail ? `: ${detail}` : ''}`);
  }
}

function eq(name, actual, expected) {
  const ok = JSON.stringify(actual) === JSON.stringify(expected);
  check(name, ok, ok ? '' : `expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
}

// --- a quoted field holding the delimiter ---------------------------------------------
{
  const r = parseDelimited('id,name\n1,"Alice, the admin"\n');
  eq('quoted comma: no error', r.error, null);
  eq('quoted comma: one row', r.rows.length, 1);
  eq('quoted comma: field kept whole', r.rows[0].name, 'Alice, the admin');
}

// --- an escaped quote ------------------------------------------------------------------
{
  const r = parseDelimited('q\n"she said ""hi"""\n');
  eq('escaped quote: no error', r.error, null);
  eq('escaped quote: value', r.rows[0].q, 'she said "hi"');
}

// --- a newline inside a quoted field ---------------------------------------------------
{
  const r = parseDelimited('note\n"line one\nline two"\n');
  eq('embedded newline: no error', r.error, null);
  eq('embedded newline: one row', r.rows.length, 1);
  // The file said \n, so the value must say \n: re-joining lines with the platform's
  // end-of-line sequence would quietly change the data.
  eq('embedded newline: preserved verbatim', r.rows[0].note, 'line one\nline two');
  check('embedded newline: no CR invented', !r.rows[0].note.includes('\r'));
}

// --- CRLF, as Windows editors write it -------------------------------------------------
{
  const r = parseDelimited('a,b\r\n1,2\r\n3,4\r\n');
  eq('CRLF: no error', r.error, null);
  eq('CRLF: two rows', r.rows.length, 2);
  eq('CRLF: last field clean', r.rows[1].b, 4);
}

// --- an empty field, and a trailing newline --------------------------------------------
{
  const r = parseDelimited('a,b\n1,\n');
  eq('empty field: no error', r.error, null);
  eq('empty field: null, not empty string', r.rows[0].b, null);
  eq('trailing newline: no phantom row', r.rows.length, 1);
}

// --- a byte-order mark -----------------------------------------------------------------
{
  // A byte-order mark, as Excel and Windows editors write it.
  const withBom = parseDelimited('\ufeffa,b\n1,2\n');
  const without = parseDelimited('a,b\n1,2\n');
  eq('BOM: no error', withBom.error, null);
  eq('BOM: columns match the unmarked file', withBom.columns, without.columns);
  eq('BOM: first column name is not prefixed', withBom.columns[0], 'a');
  eq('BOM: rows match the unmarked file', withBom.rows, without.rows);
}

// --- ragged rows are reported, never guessed -------------------------------------------
{
  const r = parseDelimited('a,b,c\n1,2\n');
  check('ragged: an error is reported', !!r.error, r.error || 'no error');
  check('ragged: names the line', /line 2/.test(r.error || ''), r.error);
  check('ragged: gives both counts', /2 fields/.test(r.error || '') && /3/.test(r.error || ''), r.error);
  eq('ragged: no rows returned', r.rows.length, 0);

  const long = parseDelimited('a,b\n1,2,3\n');
  check('ragged: too many fields reported', !!long.error && /3 fields/.test(long.error), long.error);
}

// --- other shapes that must not be silently accepted ------------------------------------
{
  const unterminated = parseDelimited('a\n"oops\n');
  check('unterminated quote: reported', !!unterminated.error, unterminated.error);
  check('unterminated quote: says so', /unterminated quoted field/.test(unterminated.error || ''),
    unterminated.error);

  const dup = parseDelimited('a,a\n1,2\n');
  check('duplicate column: reported', !!dup.error && /duplicate/.test(dup.error), dup.error);

  const blank = parseDelimited('a,\n1,2\n');
  check('empty column name: reported', !!blank.error && /empty column/.test(blank.error), blank.error);

  const only = parseDelimited('a,b\n');
  check('header only: reported', !!only.error && /at least a header/.test(only.error), only.error);
}

// --- TSV -------------------------------------------------------------------------------
{
  const r = parseDelimited('id\tname\n1\tAlice, the admin\n', '\t');
  eq('TSV: no error', r.error, null);
  eq('TSV: comma is not a delimiter here', r.rows[0].name, 'Alice, the admin');
}

// --- typing, including integers JavaScript cannot hold ---------------------------------
{
  const r = parseDelimited('i,f,b,n,big\n7,67.3,true,,18446744073709551615\n');
  eq('typing: no error', r.error, null);
  const row = r.rows[0];
  check('typing: integer is a number', typeof row.i === 'number' && row.i === 7);
  check('typing: float is a number', typeof row.f === 'number' && row.f === 67.3);
  check('typing: boolean is a boolean', row.b === true);
  check('typing: empty cell is null', row.n === null);
  // Beyond 2^53 a double would round it; a BigInt holds it exactly.
  check('big integer: kept as BigInt', typeof row.big === 'bigint', typeof row.big);
  eq('big integer: exact', String(row.big), '18446744073709551615');
  eq('the same text through JSON.parse is rounded',
    String(JSON.parse('18446744073709551615')), '18446744073709552000');
}

const total = passed + failures.length;
if (failures.length) {
  for (const f of failures) console.error(`  FAIL ${f}`);
}
console.log(`csv parser: ${passed} of ${total} checks passed, ${failures.length} failed`);
process.exit(failures.length ? 1 : 0);
