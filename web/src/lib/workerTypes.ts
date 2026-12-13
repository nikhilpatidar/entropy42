// The message contract between the Playground and the encoding worker.
//
// Everything that parses, encodes or counts tokens happens off the main thread; the page
// only ever sees these messages. Token figures are `number | null` throughout -- null is
// the "unavailable" the UI renders, and no code path substitutes an estimate for it.

export type InputFormat = 'json' | 'csv' | 'tsv';
export type OutputFormat = 'auto' | 'csv' | 'offu_v2' | 'json';
export type TokenizerStatus = 'idle' | 'loading' | 'ready' | 'unavailable';

/** What the page asks for. The client stamps `id` before the message reaches the worker. */
export interface OptimizeRequest {
  type: 'optimize';
  input: string;
  inputFormat: InputFormat;
  format: OutputFormat;
  question: string;
}

export interface WarmupRequest {
  type: 'warmup';
}

/** Page-facing request, before the client assigns its id. */
export type EncodeRequest = OptimizeRequest | WarmupRequest;

/** The same request as it travels: every optimize carries the id its reply echoes. */
export type WorkerInbound = (OptimizeRequest & { id: number }) | WarmupRequest;

export interface CandidateView {
  format: string;
  available: boolean;
  exact_round_trip?: boolean;
  payload_tokens?: number | null;
  prompt_tokens?: number | null;
  reason?: string;
}

export interface OptimizeResultMessage {
  type: 'result';
  id: number;
  ok: true;
  format: string;
  payload: string;
  legend: string;
  /** Payload, legend and question assembled into what a model would actually be sent.
   *  This is the string the `full prompt` token figure counts. */
  prompt: string;
  /** True only when every figure below is a real cl100k count. */
  measured: boolean;
  tokenizer: TokenizerStatus;
  tokens: {
    payload: number | null;
    prompt: number | null;
    source: number | null;
    ratio: number | null;
  };
  /** UTF-8 byte sizes: what the payload costs to send, and what the input cost. */
  bytes: { input: number; payload: number };
  chars: { input: number; payload: number };
  /** Did decoding the winning payload reproduce the input exactly, types included? */
  roundTrip: { exact: boolean; note: string | null };
  reason: string;
  candidates: CandidateView[];
}

export interface ErrorMessage {
  type: 'result';
  id: number;
  ok: false;
  error: string;
  tokenizer: TokenizerStatus;
}

export interface TokenizerMessage {
  type: 'tokenizer';
  status: TokenizerStatus;
  error: string | null;
}

export type WorkerResponse =
  | OptimizeResultMessage
  | ErrorMessage
  | TokenizerMessage;