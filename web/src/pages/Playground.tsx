import { useState, useRef, useEffect } from 'react';
import { optimize, type OptimizeResult } from '../lib/engine';
import { parseDelimited } from '../lib/csvParser';

const EXAMPLES = {
  users: JSON.stringify([
    { id: 1, name: "Alice", status: "active", score: 92.5 },
    { id: 2, name: "Bob", status: "inactive", score: 67.3 },
    { id: 3, name: "Carol", status: "active", score: 88.1 },
  ], null, 2),
  events: JSON.stringify([
    { timestamp: 1704067200, event: "login", user: "alice", success: true },
    { timestamp: 1704067260, event: "login", user: "bob", success: true },
    { timestamp: 1704067320, event: "logout", user: "alice", success: true },
  ], null, 2),
  metrics: JSON.stringify([
    { metric: "latency_p50", value: 45.2, unit: "ms" },
    { metric: "latency_p99", value: 230.1, unit: "ms" },
    { metric: "error_rate", value: 0.023, unit: "ratio" },
  ], null, 2),
};

export function PlaygroundPage() {
  const [inputFormat, setInputFormat] = useState<'json' | 'csv' | 'tsv'>('json');
  const [outputFormat, setOutputFormat] = useState<'auto' | 'csv' | 'offu_v2' | 'json'>('auto');
  const [question, setQuestion] = useState('');
  const [input, setInput] = useState(EXAMPLES.users);
  const [result, setResult] = useState<OptimizeResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'payload' | 'full'>('payload');
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      try {
        let data: unknown;
        if (inputFormat === 'json') {
          data = JSON.parse(input);
        } else {
          const delim = inputFormat === 'tsv' ? '\t' : ',';
          const parsed = parseDelimited(input, delim);
          if (parsed.error) throw new Error(parsed.error);
          data = parsed.rows;
        }
        const r = optimize(data, { format: outputFormat, question: question || undefined });
        setResult(r);
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Unknown error');
        setResult(null);
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [input, inputFormat, outputFormat, question]);

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = ev.target?.result as string;
      setInput(text);
      if (file.name.endsWith('.csv')) setInputFormat('csv');
      else if (file.name.endsWith('.tsv')) setInputFormat('tsv');
      else setInputFormat('json');
    };
    reader.readAsText(file);
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text);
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

  return (
    <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <h1 className="text-3xl font-bold text-zinc-50 mb-2">Playground</h1>
      <p className="text-zinc-400 mb-6">
        Compress structured data with typed CSV, OFFU V2, or JSON. The engine runs entirely in your browser.
      </p>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Input Panel */}
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-zinc-300 mb-2">Input format</label>
            <div className="flex gap-2">
              {(['json', 'csv', 'tsv'] as const).map(fmt => (
                <button
                  key={fmt}
                  onClick={() => {
                    setInputFormat(fmt);
                    if (fmt === 'json') setInput(EXAMPLES.users);
                    else setInput('');
                  }}
                  className={`rounded px-3 py-1 text-sm font-medium transition-colors duration-100 ${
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
            <div className="flex items-center justify-between mb-2">
              <label className="text-sm font-medium text-zinc-300">Input data</label>
              <div className="flex gap-2">
                <button
                  onClick={() => setInput(EXAMPLES.users)}
                  className="text-xs text-zinc-500 hover:text-zinc-300"
                >
                  Users
                </button>
                <button
                  onClick={() => setInput(EXAMPLES.events)}
                  className="text-xs text-zinc-500 hover:text-zinc-300"
                >
                  Events
                </button>
                <button
                  onClick={() => setInput(EXAMPLES.metrics)}
                  className="text-xs text-zinc-500 hover:text-zinc-300"
                >
                  Metrics
                </button>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  className="text-xs text-zinc-500 hover:text-zinc-300"
                >
                  Upload
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,.csv,.tsv"
                  onChange={handleFileUpload}
                  className="hidden"
                />
              </div>
            </div>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              className="w-full h-64 rounded-lg bg-zinc-900 border border-zinc-800 p-3 text-sm text-zinc-300 font-mono resize-none focus:outline-none focus:border-teal-600"
              placeholder={inputFormat === 'json' ? '[{"key": "value"}, ...]' : 'col1,col2,col3\nval1,val2,val3'}
              spellCheck={false}
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-sm font-medium text-zinc-300 mb-2">Output format</label>
              <select
                value={outputFormat}
                onChange={(e) => setOutputFormat(e.target.value as typeof outputFormat)}
                className="w-full rounded-lg bg-zinc-900 border border-zinc-800 px-3 py-2 text-sm text-zinc-300 focus:outline-none focus:border-teal-600"
              >
                <option value="auto">Auto (selector)</option>
                <option value="csv">Typed CSV</option>
                <option value="offu_v2">OFFU V2</option>
                <option value="json">Minified JSON</option>
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-zinc-300 mb-2">
                Question (optional)
              </label>
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="What is the average score?"
                className="w-full rounded-lg bg-zinc-900 border border-zinc-800 px-3 py-2 text-sm text-zinc-300 focus:outline-none focus:border-teal-600"
              />
            </div>
          </div>
        </div>

        {/* Output Panel */}
        <div className="space-y-4">
          <div>
            <div className="flex gap-2 mb-2">
              <button
                onClick={() => setActiveTab('payload')}
                className={`rounded px-3 py-1 text-sm font-medium transition-colors duration-100 ${
                  activeTab === 'payload'
                    ? 'bg-zinc-700 text-zinc-100'
                    : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700'
                }`}
              >
                Payload
              </button>
              <button
                onClick={() => setActiveTab('full')}
                className={`rounded px-3 py-1 text-sm font-medium transition-colors duration-100 ${
                  activeTab === 'full'
                    ? 'bg-zinc-700 text-zinc-100'
                    : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700'
                }`}
              >
                Full prompt
              </button>
            </div>

            {error ? (
              <div className="h-64 rounded-lg bg-zinc-900 border border-red-900 p-3 text-sm text-red-400">
                {error}
              </div>
            ) : result ? (
              <pre className="h-64 overflow-auto rounded-lg bg-zinc-900 border border-zinc-800 p-3 text-sm text-zinc-300 font-mono">
                {activeTab === 'payload' ? result.payload : result.payload + (result.legend ? '\n' + result.legend : '')}
              </pre>
            ) : (
              <div className="h-64 rounded-lg bg-zinc-900 border border-zinc-800" />
            )}
          </div>

          {result && (
            <>
              <div className="grid gap-3 grid-cols-2">
                <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-3">
                  <div className="text-xs text-zinc-500">Format chosen</div>
                  <div className="text-lg font-semibold text-teal-400">{result.format}</div>
                </div>
                <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-3">
                  <div className="text-xs text-zinc-500">Ratio</div>
                  <div className="text-lg font-semibold text-zinc-100">
                    {result.ratio.toFixed(3)}x
                  </div>
                </div>
              </div>

              <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4 space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-zinc-500">Payload size</span>
                  <span className="text-zinc-300">{result.payload.length} chars</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-500">Tokens (payload)</span>
                  <span className="text-zinc-300">{result.payload_tokens || 'unavailable'}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-zinc-500">Tokens (full prompt)</span>
                  <span className="text-zinc-300">{result.full_prompt_tokens || 'unavailable'}</span>
                </div>
              </div>

              <div className="flex gap-2">
                <button
                  onClick={() => copyToClipboard(result.payload)}
                  className="flex-1 rounded-lg bg-teal-600 px-4 py-2 text-sm font-medium text-white hover:bg-teal-500 transition-colors duration-100"
                >
                  Copy payload
                </button>
                <button
                  onClick={downloadData}
                  className="rounded-lg border border-zinc-700 px-4 py-2 text-sm font-medium text-zinc-300 hover:bg-zinc-800 transition-colors duration-100"
                >
                  Download
                </button>
              </div>

              {result.reconstructed && (
                <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4">
                  <div className="text-sm font-medium text-zinc-300 mb-2">Reconstruction check</div>
                  <div className="text-xs text-teal-400">
                    Round-trip exact: all values reconstructed with correct types
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </main>
  );
}