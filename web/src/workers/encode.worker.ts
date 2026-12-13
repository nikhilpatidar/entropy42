// Encoding worker: every parse, encode and token count happens here, never on the main
// thread, so a large paste cannot freeze the page.
//
// Token counts come from js-tiktoken's cl100k_base ranks (loaded lazily in this worker,
// not in the page) and are checked against the Python tiktoken package by
// scripts/token_parity_check.cjs. A count that cannot be produced is reported as null and
// the UI labels it unavailable; nothing here ever substitutes an estimate.
import { optimize, assemblePrompt } from '../lib/engine';
import { parseDelimited } from '../lib/csvParser';
import { parseJSONWithBigInt } from '../lib/bigintJson';
import { ensureTokenizer, makeCounter, tokenizerStatus, tokenizerLoadError } from '../lib/tokenizer';
import type { InputFormat, WorkerInbound, WorkerResponse } from '../lib/workerTypes';

const post = (msg: WorkerResponse) => {
  (self as unknown as { postMessage(m: WorkerResponse): void }).postMessage(msg);
};

const utf8Bytes = (s: string): number => new TextEncoder().encode(s).length;

function parseInput(input: string, inputFormat: InputFormat): unknown {
  if (inputFormat === 'json') {
    // Not JSON.parse: that rounds integers above 2^53, silently changing the value.
    return parseJSONWithBigInt(input);
  }
  const parsed = parseDelimited(input, inputFormat === 'tsv' ? '\t' : ',');
  if (parsed.error) throw new Error(parsed.error);
  return parsed.rows;
}

async function handle(req: Extract<WorkerInbound, { type: 'optimize' }>): Promise<void> {
  const encoder = await ensureTokenizer();
  if (!encoder) {
    post({
      type: 'result',
      id: req.id,
      ok: false,
      error: `the cl100k tokeniser could not be loaded${tokenizerLoadError() ? `: ${tokenizerLoadError()}` : ''}; token counts are unavailable`,
      tokenizer: 'unavailable',
    });
    return;
  }

  const data = parseInput(req.input, req.inputFormat);
  const result = optimize(data, {
    format: req.format,
    question: req.question || undefined,
    tokenizerCount: makeCounter(),
  });

  const winner = result.selection.candidates.find(c => c.format === result.format);
  const exact = winner?.exact_round_trip;

  post({
    type: 'result',
    id: req.id,
    ok: true,
    format: result.format,
    payload: result.payload,
    legend: result.legend,
    // The same string the engine counted for `full_prompt_tokens`, so the figure the page
    // shows and the text the copy button hands over are one and the same.
    prompt: req.question
      ? assemblePrompt(result.payload, result.legend, req.question)
      : result.legend
        ? `${result.payload}\n${result.legend}`
        : result.payload,
    measured: result.measured,
    tokenizer: 'ready',
    tokens: {
      payload: result.payload_tokens,
      prompt: result.full_prompt_tokens,
      source: result.source_tokens,
      ratio: result.ratio,
    },
    bytes: { input: utf8Bytes(req.input), payload: utf8Bytes(result.payload) },
    chars: { input: req.input.length, payload: result.payload.length },
    roundTrip: {
      exact: exact === true,
      note:
        exact === true
          ? 'Decoding this payload reproduces the input exactly, including value types.'
          : exact === false
            ? 'This payload does not reconstruct the input exactly.'
            : 'The round-trip verdict for this representation is unknown.',
    },
    reason: result.selection.reason,
    candidates: result.selection.candidates.map(c => ({
      format: c.format,
      available: c.available,
      exact_round_trip: c.exact_round_trip,
      payload_tokens: c.payload_tokens ?? null,
      prompt_tokens: c.prompt_tokens ?? null,
      reason: c.reason,
    })),
  });
}

self.onmessage = (e: MessageEvent<WorkerInbound>) => {
  const req = e.data;
  if (req.type === 'warmup') {
    void ensureTokenizer().then(() => {
      post({ type: 'tokenizer', status: tokenizerStatus(), error: tokenizerLoadError() });
    });
    return;
  }
  handle(req).catch((err: unknown) => {
    post({
      type: 'result',
      id: req.id,
      ok: false,
      error: err instanceof Error ? err.message : String(err),
      tokenizer: tokenizerStatus(),
    });
  });
};