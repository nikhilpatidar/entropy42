import { useCallback, useEffect, useRef, useState } from 'react';
import { CodeEditor } from '../components/CodeEditor';
import { EncoderClient } from '../lib/encodeClient';
import { useMediaQuery } from '../hooks/useMediaQuery';
import type { InputFormat, OptimizeResultMessage, OutputFormat } from '../lib/workerTypes';

const EXAMPLES = {
  users: JSON.stringify([
    { id: 1, name: 'Alice', status: 'active', score: 92.5 },
    { id: 2, name: 'Bob', status: 'inactive', score: 67.3 },
    { id: 3, name: 'Carol', status: 'active', score: 88.1 },
  ], null, 2),
  events: JSON.stringify([
    { timestamp: 1704067200, event: 'login', user: 'alice', success: true },
    { timestamp: 1704067260, event: 'login', user: 'bob', success: true },
    { timestamp: 1704067320, event: 'logout', user: 'alice', success: false },
  ], null, 2),
  metrics: JSON.stringify([
    { metric: 'latency_p50', value: 45.2, unit: 'ms' },
    { metric: 'latency_p99', value: 230.1, unit: 'ms' },
    { metric: 'error_rate', value: 0.023, unit: 'ratio' },
  ], null, 2),
};

const CSV_EXAMPLE = 'id,name,status,score\n1,Alice,active,92.5\n2,"Bob, Jr.",inactive,67.3\n';

/** Below this width the two panes cannot sit side by side, so they become tabs. */
const NARROW_QUERY = '(max-width: 1023px)';

/** A token figure, or the honest label for one that could not be measured. */
function Tokens({ value }: { value: number | null }) {
  if (value === null) return <span className="text-zinc-500" title="not measured">unavailable</span>;
  return <span>{value.toLocaleString('en-US')}</span>;
}

export function PlaygroundPage() {
  const [inputFormat, setInputFormat] = useState<InputFormat>('json');
  const [outputFormat, setOutputFormat] = useState<OutputFormat>('auto');
  const [question, setQuestion] = useState('');
  const [input, setInput] = useState(EXAMPLES.users);
  const [result, setResult] = useState<OptimizeResultMessage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [activeTab, setActiveTab] = useState<'payload' | 'full'>('payload');
  const [copied, setCopied] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const clientRef = useRef<EncoderClient | null>(null);
  const outputRef = useRef<HTMLDivElement>(null);

  // On a narrow screen the editor and its result cannot both be on screen; the page
  // becomes two tabs instead of one very long scroll.
  const narrow = useMediaQuery(NARROW_QUERY);
  const [pane, setPane] = useState<'input' | 'output'>('input');

  const getClient = useCallback(() => {
    if (!clientRef.current) clientRef.current = new EncoderClient();
    return clientRef.current;
  }, []);

  useEffect(() => () => {
    clientRef.current?.dispose();
    clientRef.current = null;
  }, []);

  // Start loading the cl100k ranks as soon as the page opens, so the first count does not
  // wait for them. This is fire-and-forget; the page stays interactive throughout.
  useEffect(() => {
    getClient().send({ type: 'warmup' });
  }, [getClient]);

  // Auto-optimise: debounced, and every run goes through the worker. `seqRef` makes a
  // superseded run inert, so an old reply can never clear a newer run's busy state.
  const seqRef = useRef(0);
  useEffect(() => {
    const seq = ++seqRef.current;
    const timer = setTimeout(() => {
      setBusy(true);
      getClient()
        .send({
          type: 'optimize',
          input,
          inputFormat,
          format: outputFormat,
          question,
        })
        .then((msg) => {
          if (!msg || seq !== seqRef.current) return;
          if (msg.ok) {
            setResult(msg);
            setError(null);
          } else {
            setResult(null);
            setError(msg.error);
          }
        })
        .finally(() => {
          if (seq === seqRef.current) setBusy(false);
        });
    }, 300);
    return () => clearTimeout(timer);
  }, [input, inputFormat, outputFormat, question, getClient]);

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = String(ev.target?.result ?? '');
      setInput(text);
      if (file.name.endsWith('.csv')) setInputFormat('csv');
      else if (file.name.endsWith('.tsv')) setInputFormat('tsv');
      else setInputFormat('json');
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  const copyToClipboard = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  const downloadData = () => {
    if (!result) return;
    const blob = new Blob([result.payload], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `entropy42-${result.format}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  // Switching to the result tab on a phone should land on the result, not on the top of
  // a long page: the tab bar itself stays put, so the panel is scrolled into view below
  // it.
  const selectPane = (next: 'input' | 'output') => {
    setPane(next);
    if (next === 'output') {
      requestAnimationFrame(() => {
        outputRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' });
      });
    }
  };

  // The worker assembles it, so the copied text and the counted tokens always agree.
  const fullPrompt = result?.prompt ?? '';

  return (
    <main className="safe-px mx-auto max-w-7xl py-8">
      <h1 className="text-3xl font-bold text-zinc-50 mb-2">Playground</h1>
      <p className="text-zinc-400 mb-6">
        Compress structured data with typed CSV, OFFU V2, or JSON. Token counts are real
        cl100k counts computed in your browser; the engine runs entirely on this device.
      </p>

      {narrow && (
        <div
          className="sticky-under-header mb-4 flex gap-2 rounded-lg border border-zinc-800 bg-zinc-950/95 p-1 backdrop-blur-sm"
          role="tablist"
          aria-label="Playground panes"
          data-testid="pane-tabs"
        >
          {(['input', 'output'] as const).map(p => (
            <button
              key={p}
              type="button"
              role="tab"
              id={`pane-tab-${p}`}
              aria-selected={pane === p}
              aria-controls={`pane-${p}`}
              onClick={() => selectPane(p)}
              data-testid={`tab-${p}`}
              className={`tap flex-1 rounded-lg px-3 text-sm font-medium capitalize transition-colors duration-100 ${
                pane === p
                  ? 'bg-zinc-800 text-zinc-50'
                  : 'text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200'
              }`}
            >
              {p}
            </button>
          ))}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Input Panel */}
        <div
          className={`space-y-4 ${narrow && pane !== 'input' ? 'hidden' : ''}`}
          id="pane-input"
          role={narrow ? 'tabpanel' : undefined}
          aria-labelledby={narrow ? 'pane-tab-input' : undefined}
          data-testid="pane-input"
        >
          <div>
            <label className="block text-sm font-medium text-zinc-300 mb-2" id="input-format-label">
              Input format
            </label>
            <div className="flex gap-2" role="group" aria-labelledby="input-format-label">
              {(['json', 'csv', 'tsv'] as const).map(fmt => (
                <button
                  key={fmt}
                  type="button"
                  id={`input-format-${fmt}`}
                  aria-pressed={inputFormat === fmt}
                  onClick={() => {
                    setInputFormat(fmt);
                    if (fmt === 'json') setInput(EXAMPLES.users);
                    else if (fmt === 'csv') setInput(CSV_EXAMPLE);
                    else setInput('');
                  }}
                  className={`tap flex-1 rounded-lg px-3 text-sm font-medium transition-colors duration-100 ${
                    inputFormat === fmt
                      ? 'bg-teal-600 text-white'
                      : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700'
                  }`}
                >
                  {fmt.toUpperCase()}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <label className="text-sm font-medium text-zinc-300" id="input-data-label">
                Input data
              </label>
              <div className="flex flex-wrap gap-2">
                {(
                  [
                    ['users', 'Users', EXAMPLES.users],
                    ['events', 'Events', EXAMPLES.events],
                    ['metrics', 'Metrics', EXAMPLES.metrics],
                  ] as const
                ).map(([key, label, text]) => (
                  <button
                    key={key}
                    type="button"
                    id={`example-${key}`}
                    onClick={() => setInput(text)}
                    className="tap rounded-lg border border-zinc-800 px-3 text-sm text-zinc-400 transition-colors hover:border-zinc-700 hover:text-zinc-200"
                  >
                    {label}
                  </button>
                ))}
                <button
                  type="button"
                  id="upload-input"
                  onClick={() => fileInputRef.current?.click()}
                  className="tap rounded-lg border border-zinc-800 px-3 text-sm text-zinc-400 transition-colors hover:border-zinc-700 hover:text-zinc-200"
                >
                  Upload
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,.csv,.tsv"
                  onChange={handleFileUpload}
                  className="hidden"
                  aria-label="Upload a JSON, CSV or TSV file"
                />
              </div>
            </div>
            <div aria-labelledby="input-data-label">
              <CodeEditor
                value={input}
                language={inputFormat === 'json' ? 'json' : 'plaintext'}
                onChange={setInput}
                height="clamp(240px, 45dvh, 320px)"
                label="Input data"
              />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-sm font-medium text-zinc-300 mb-2" htmlFor="output-format">
                Output format
              </label>
              <select
                id="output-format"
                value={outputFormat}
                onChange={(e) => setOutputFormat(e.target.value as OutputFormat)}
                className="tap w-full rounded-lg bg-zinc-900 border border-zinc-800 px-3 text-zinc-300 focus:outline-none focus:border-teal-600"
              >
                <option value="auto">Auto (selector)</option>
                <option value="csv">Typed CSV</option>
                <option value="offu_v2">OFFU V2</option>
                <option value="json">Minified JSON</option>
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-zinc-300 mb-2" htmlFor="question">
                Question (optional)
              </label>
              <input
                id="question"
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="What is the average score?"
                className="tap w-full rounded-lg bg-zinc-900 border border-zinc-800 px-3 text-zinc-300 focus:outline-none focus:border-teal-600"
              />
            </div>
          </div>
        </div>

        {/* Output Panel */}
        <div
          ref={outputRef}
          className={`space-y-4 ${narrow && pane !== 'output' ? 'hidden' : ''}`}
          id="pane-output"
          role={narrow ? 'tabpanel' : undefined}
          aria-labelledby={narrow ? 'pane-tab-output' : undefined}
          data-testid="pane-output"
        >
          <div>
            <div className="flex items-center gap-2 mb-2">
              <div className="flex gap-2" role="group" aria-label="Output view">
                <button
                  type="button"
                  aria-pressed={activeTab === 'payload'}
                  onClick={() => setActiveTab('payload')}
                  data-testid="output-tab-payload"
                  className={`tap rounded-lg px-3 text-sm font-medium transition-colors duration-100 ${
                    activeTab === 'payload'
                      ? 'bg-zinc-700 text-zinc-100'
                      : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700'
                  }`}
                >
                  Payload
                </button>
                <button
                  type="button"
                  aria-pressed={activeTab === 'full'}
                  onClick={() => setActiveTab('full')}
                  data-testid="output-tab-full"
                  className={`tap rounded-lg px-3 text-sm font-medium transition-colors duration-100 ${
                    activeTab === 'full'
                      ? 'bg-zinc-700 text-zinc-100'
                      : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700'
                  }`}
                >
                  Full prompt
                </button>
              </div>
              <span
                role="status"
                aria-live="polite"
                data-testid="busy"
                className="ml-auto text-xs text-teal-400"
                hidden={!busy}
              >
                working…
              </span>
            </div>

            {error ? (
              <div
                role="alert"
                data-testid="encode-error"
                className="h-80 max-h-[60dvh] overflow-auto rounded-lg bg-zinc-900 border border-red-900 p-3 text-sm text-red-400"
              >
                {error}
              </div>
            ) : result ? (
              <pre
                data-testid="payload-output"
                className="h-80 max-h-[60dvh] overflow-auto rounded-lg bg-zinc-900 border border-zinc-800 p-3 text-sm text-zinc-300 font-mono whitespace-pre-wrap break-all"
              >
                {activeTab === 'payload' ? result.payload : fullPrompt}
              </pre>
            ) : (
              <div
                data-testid="payload-output"
                className={`h-80 max-h-[60dvh] rounded-lg bg-zinc-900 border border-zinc-800 ${busy ? 'animate-pulse' : ''}`}
              />
            )}
          </div>

          {result && (
            <>
              <div className="grid gap-3 grid-cols-2">
                <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-3">
                  <div className="text-xs text-zinc-500">Format chosen</div>
                  <div className="text-lg font-semibold text-teal-400" data-testid="chosen-format">
                    {result.format}
                  </div>
                </div>
                <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-3">
                  <div className="text-xs text-zinc-500">Ratio vs JSON</div>
                  <div className="text-lg font-semibold text-zinc-100" data-testid="ratio">
                    {result.tokens.ratio === null
                      ? 'unavailable'
                      : `${result.tokens.ratio.toFixed(3)}x`}
                  </div>
                </div>
              </div>

              <div
                className="rounded-lg bg-zinc-900 border border-zinc-800 p-4 space-y-2 text-sm"
                data-testid="token-panel"
              >
                <div className="flex justify-between gap-4">
                  <span className="text-zinc-500">Input size</span>
                  <span className="text-zinc-300">
                    {result.chars.input.toLocaleString('en-US')} chars ·{' '}
                    {result.bytes.input.toLocaleString('en-US')} bytes
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-zinc-500">Payload size</span>
                  <span className="text-zinc-300">
                    {result.chars.payload.toLocaleString('en-US')} chars ·{' '}
                    {result.bytes.payload.toLocaleString('en-US')} bytes
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-zinc-500">Tokens (payload)</span>
                  <span className="text-zinc-300" data-testid="payload-tokens">
                    <Tokens value={result.tokens.payload} />
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-zinc-500">Tokens (source JSON)</span>
                  <span className="text-zinc-300" data-testid="source-tokens">
                    <Tokens value={result.tokens.source} />
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-zinc-500">Tokens (full prompt)</span>
                  <span className="text-zinc-300" data-testid="prompt-tokens">
                    <Tokens value={result.tokens.prompt} />
                  </span>
                </div>
                {!result.measured && (
                  <div className="text-xs text-amber-400/80">
                    Token counts are unavailable for this input; the format was chosen on
                    character cost instead.
                  </div>
                )}
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => copyToClipboard(result.payload)}
                  data-testid="copy-payload"
                  className="tap flex-1 rounded-lg bg-teal-600 px-4 text-sm font-medium text-white hover:bg-teal-500 transition-colors duration-100"
                >
                  {copied ? 'Copied' : 'Copy payload'}
                </button>
                <button
                  type="button"
                  onClick={() => copyToClipboard(fullPrompt)}
                  data-testid="copy-full-prompt"
                  className="tap flex-1 rounded-lg border border-zinc-700 px-4 text-sm font-medium text-zinc-300 hover:bg-zinc-800 transition-colors duration-100"
                >
                  Copy full prompt
                </button>
                <button
                  type="button"
                  onClick={downloadData}
                  data-testid="download-payload"
                  className="tap rounded-lg border border-zinc-700 px-4 text-sm font-medium text-zinc-300 hover:bg-zinc-800 transition-colors duration-100"
                >
                  Download
                </button>
              </div>

              <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4">
                <div className="text-sm font-medium text-zinc-300 mb-2">Reconstruction check</div>
                <div
                  data-testid="round-trip"
                  className={`text-xs ${result.roundTrip.exact ? 'text-teal-400' : 'text-amber-400'}`}
                >
                  {result.roundTrip.note}
                </div>
                <div className="mt-3 space-y-1 text-xs text-zinc-500">
                  {result.candidates.map(c => (
                    <div key={c.format} className="flex justify-between gap-4">
                      <span>{c.format}</span>
                      <span>
                        {!c.available
                          ? c.reason ?? 'unavailable'
                          : `${c.exact_round_trip ? 'exact' : 'lossy'} · ${
                              c.prompt_tokens === null || c.prompt_tokens === undefined
                                ? 'tokens unavailable'
                                : `${c.prompt_tokens.toLocaleString('en-US')} prompt tokens`
                            }`}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </main>
  );
}
