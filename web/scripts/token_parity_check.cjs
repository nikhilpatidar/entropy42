#!/usr/bin/env node
/**
 * Browser tokeniser parity harness.
 *
 * Loads the *same ES modules the web bundle loads* -- ``js-tiktoken/lite`` and
 * ``js-tiktoken/ranks/cl100k_base`` -- counts every input in
 * ``fixtures/token_parity.json`` (recorded by generate_token_parity_fixture.py from the
 * Python ``tiktoken`` package) and requires identical counts. It also checks that the
 * refusal guard in src/lib/tokenCount.ts accepts every fixture input, so the browser
 * never quietly reports "unavailable" for a shape the fixture proves is countable.
 *
 * A character-count estimate would be a different number; that is the point of the check.
 *
 * Build the guard first (the engine parity build does this):
 *   cd web && ./node_modules/.bin/tsc -p scripts/tsconfig.parity.json
 * Then run:
 *   node scripts/token_parity_check.cjs
 */
'use strict';
const _fs = require('fs');
// The project is an ES-module package; the CommonJS build needs its own package scope.
_fs.mkdirSync(require('path').join(__dirname, '..', '.parity-build'), { recursive: true });
_fs.writeFileSync(
  require('path').join(__dirname, '..', '.parity-build', 'package.json'),
  '{"type":"commonjs"}',
);
const fs = require('fs');
const path = require('path');

const guard = require(path.join(__dirname, '..', '.parity-build', 'tokenCount.js'));

const fixture = JSON.parse(
  fs.readFileSync(path.join(__dirname, 'fixtures', 'token_parity.json'), 'utf8'),
);

let checks = 0;
let failures = 0;
const fail = (name, detail) => {
  failures += 1;
  console.error(`FAIL [${name}] ${detail}`);
};
const ok = () => {
  checks += 1;
};

// The fixture stores the strings it counted, so the browser side can re-count exactly
// the same text. generate_token_parity_fixture.py writes them under "text".
async function main() {
  const { Tiktoken } = await import('js-tiktoken/lite');
  const ranksModule = await import('js-tiktoken/ranks/cl100k_base');
  const ranks = ranksModule.default ?? ranksModule;
  const enc = new Tiktoken(ranks);

  if (fixture.meta && fixture.meta.encoding !== 'cl100k_base') {
    fail('meta', `fixture encoding is ${fixture.meta.encoding}, harness counts cl100k_base`);
  } else {
    ok();
  }

  let counted = 0;
  for (const rec of fixture.records) {
    const text = rec.text;
    if (typeof text !== 'string') {
      fail(rec.name, 'fixture record has no "text" field');
      continue;
    }
    if (guard.tokenizeRefusal(text)) {
      fail(rec.name, `guard refuses a fixture input (${guard.tokenizeRefusal(text)}), so the UI could not show this count`);
      continue;
    }
    const got = enc.encode(text, 'all', []).length;
    if (got === rec.tokens) ok();
    else {
      fail(rec.name, `python tiktoken=${rec.tokens}, js-tiktoken=${got} (chars=${text.length})`);
    }
    counted += 1;
  }
  if (counted < 40) {
    fail('fixture-size', `only ${counted} countable inputs; the fixture must cover at least 40`);
  } else {
    ok();
  }

  // The refusal guard must let every countable shape through and must stop the shapes
  // that are quadratic in js-tiktoken (a long single-character run) before they hang the
  // worker. Both halves matter: a guard that refuses everything would label real counts
  // "unavailable", and one that refuses nothing would freeze the page.
  if (guard.tokenizeRefusal('x'.repeat(5000))) ok();
  else fail('guard', 'guard accepted a 5000-character single-letter run (would take ~1.8 s)');
  if (!guard.tokenizeRefusal('a'.repeat(500))) ok();
  else fail('guard', 'guard refused a 500-character run');
  if (guard.MAX_TOKENIZE_CHARS === 200000 && guard.MAX_BUDGET === 15000000) ok();
  else fail('guard', `cap constants changed: ${guard.MAX_TOKENIZE_CHARS}/${guard.MAX_BUDGET}`);

  console.log(`\ntoken parity: ${checks} checks passed, ${failures} failed (${counted} inputs re-counted)`);
  return failures === 0 ? 0 : 1;
}

main().then(
  (code) => process.exit(code),
  (err) => {
    console.error(err);
    process.exit(1);
  },
);