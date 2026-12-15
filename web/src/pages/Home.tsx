import { useState, useEffect } from 'react';
import { optimize, type OptimizeResult } from '../lib/engine';

const SAMPLE_DATA = JSON.stringify([
  { id: 1, name: "Alice", status: "active", score: 92.5 },
  { id: 2, name: "Bob", status: "inactive", score: 67.3 },
  { id: 3, name: "Carol", status: "active", score: 88.1 },
  { id: 4, name: "Dave", status: "active", score: 95.0 },
  { id: 5, name: "Eve", status: "inactive", score: 71.2 }
], null, 2);

function CodeBlock({ children, language = 'text' }: { children: string; language?: string }) {
  const [copied, setCopied] = useState(false);
  const handleCopy = () => {
    navigator.clipboard.writeText(children).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  };
  return (
    <div className="relative group">
      <pre className="code-scroll rounded-lg bg-zinc-900 p-4 text-sm text-zinc-300 border border-zinc-800">
        <code data-language={language}>{children}</code>
      </pre>
      {/* Hover-revealed copy buttons are invisible on a touch screen, where there is no
          hover: the button stays visible wherever the pointer cannot reach it. */}
      <button
        type="button"
        onClick={handleCopy}
        className="tap absolute right-2 top-2 flex items-center justify-center rounded-lg bg-zinc-800 px-3 text-xs text-zinc-300 opacity-100 transition-opacity duration-100 [@media(hover:hover)]:opacity-0 [@media(hover:hover)]:group-hover:opacity-100 focus-visible:opacity-100"
        aria-label="Copy to clipboard"
        data-testid="copy-code"
      >
        {copied ? 'Copied' : 'Copy'}
      </button>
    </div>
  );
}

function LiveExample() {
  const [data, setData] = useState(SAMPLE_DATA);
  const [result, setResult] = useState<OptimizeResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    try {
      const parsed = JSON.parse(data);
      const r = optimize(parsed);
      setResult(r);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Invalid input');
      setResult(null);
    }
  }, [data]);

  return (
    <div className="space-y-4">
      {/* min-w-0 on both children: a grid item's automatic minimum size is its
          min-content width, and a long unbreakable line in the code below would
          otherwise widen the whole column past the viewport. */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="min-w-0">
          <label className="block text-sm font-medium text-zinc-300 mb-2" htmlFor="home-input">
            Input JSON
          </label>
          <textarea
            id="home-input"
            value={data}
            onChange={(e) => setData(e.target.value)}
            className="h-48 w-full min-w-0 rounded-lg bg-zinc-900 border border-zinc-800 p-3 text-zinc-300 font-mono resize-none focus:outline-none focus:border-teal-600"
            spellCheck={false}
          />
        </div>
        <div className="min-w-0">
          <label className="block text-sm font-medium text-zinc-300 mb-2">
            Optimized Output
          </label>
          {error ? (
            <div className="h-48 overflow-auto rounded-lg bg-zinc-900 border border-red-900 p-3 text-sm text-red-400">
              {error}
            </div>
          ) : result ? (
            <pre className="h-48 w-full min-w-0 overflow-auto rounded-lg bg-zinc-900 border border-zinc-800 p-3 text-sm text-zinc-300 font-mono whitespace-pre-wrap break-all">
              {result.payload}
            </pre>
          ) : (
            <div className="h-48 rounded-lg bg-zinc-900 border border-zinc-800" />
          )}
        </div>
      </div>
      {result && (
        <div className="grid gap-3 grid-cols-2 sm:grid-cols-4">
          <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-3">
            <div className="text-xs text-zinc-500">Format</div>
            <div className="text-lg font-semibold text-teal-400">{result.format}</div>
          </div>
          <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-3">
            <div className="text-xs text-zinc-500">Payload</div>
            <div className="text-lg font-semibold text-zinc-100">{result.payload.length} chars</div>
          </div>
          <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-3">
            <div className="text-xs text-zinc-500">Candidates</div>
            <div className="text-lg font-semibold text-zinc-100">
              {result.selection.candidates.filter(c => c.available).length}
            </div>
          </div>
          <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-3">
            <div className="text-xs text-zinc-500">Winner</div>
            <div className="text-lg font-semibold text-teal-400">{result.selection.winner}</div>
          </div>
        </div>
      )}
    </div>
  );
}

export function HomePage() {
  return (
    <main className="safe-px mx-auto max-w-6xl py-12 sm:py-16">
      {/* Hero */}
      <section className="mb-16 sm:mb-24">
        <h1 className="text-3xl sm:text-5xl font-bold tracking-tight text-zinc-50 mb-4">
          Information optimisation for language models
        </h1>
        <p className="text-lg sm:text-xl text-zinc-400 max-w-3xl leading-relaxed">
          An open-source framework that studies how lossless structured representations affect
          language-model accuracy, token consumption and inference economics.
        </p>
      </section>

      {/* The Problem */}
      <section className="mb-16">
        <h2 className="text-2xl font-bold text-zinc-100 mb-4">The problem</h2>
        <div className="prose prose-invert max-w-none text-zinc-400">
          <p>
            When tabular data is sent to a language model as JSON, 40--56% of the tokens are
            structural syntax (quotes, braces, commas, per-object key slots), not data.
            Conventional delimited encodings recover a large share of that overhead, and
            rule-based encodings (defaults plus exceptions) can compress further. But token
            savings are not free: if a compressed representation forces the model to reconstruct
            values it can no longer read directly, the reconstruction cost lands in output tokens
            and accuracy.
          </p>
          <p className="mt-4">
            The question Entropy42 asks is precise:{' '}
            <strong className="text-zinc-200">
              at equal information, which lossless representation gives the lowest cost per
              correct answer at realistic output/input price ratios?
            </strong>
          </p>
        </div>
      </section>

      {/* Live Example */}
      <section className="mb-16">
        <h2 className="text-2xl font-bold text-zinc-100 mb-4">Live compression example</h2>
        <p className="text-zinc-400 mb-6">
          The selector evaluates typed CSV, OFFU V2, and minified JSON, choosing the cheapest
          representation that round-trips exactly.
        </p>
        <LiveExample />
      </section>

      {/* Quickstart */}
      <section className="mb-16">
        <h2 className="text-2xl font-bold text-zinc-100 mb-4">Quickstart</h2>
        <p className="text-zinc-400 mb-4">
          Entropy42 requires Python 3.11+. Install from source (not yet published on PyPI):
        </p>
        <CodeBlock language="bash">{`git clone https://github.com/nikhilpatidar/entropy42.git
cd entropy42
python -m venv .venv
.venv/bin/pip install -e ".[tokens]"`}</CodeBlock>
        <p className="text-zinc-400 mt-6 mb-4">Then compress and decompress:</p>
        <CodeBlock language="python">{`from entropy42 import optimize, decompress

data = [
    {"id": 1, "name": "Alice", "status": "active", "score": 92.5},
    {"id": 2, "name": "Bob", "status": "inactive", "score": 67.3},
]

result = optimize(data, format="auto")
print(f"Format chosen: {result.format}")
print(f"Ratio: {result.ratio:.3f}")

# Verify round-trip
restored = decompress(result.payload, format=result.format)
assert restored == data`}</CodeBlock>
      </section>

      {/* Measured Findings */}
      <section className="mb-16">
        <h2 className="text-2xl font-bold text-zinc-100 mb-4">Measured findings</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4">
            <div className="text-sm font-medium text-teal-400 mb-2">E20: 1,680 trials</div>
            <p className="text-sm text-zinc-400">
              At equal information, CIC is cheaper per completion than JSON but less accurate.
              OFFU V2 and typed CSV are cheaper and more accurate than CIC.
            </p>
          </div>
          <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4">
            <div className="text-sm font-medium text-teal-400 mb-2">E24-B: 416 trials</div>
            <p className="text-sm text-zinc-400">
              OFFU V2 is the only representation cheaper than typed CSV per correct answer at
              equal accuracy, conditional on default-structured tables.
            </p>
          </div>
          <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4">
            <div className="text-sm font-medium text-teal-400 mb-2">E24-Selection: 128 trials</div>
            <p className="text-sm text-zinc-400">
              The frozen selector matches CSV on accuracy and beats it on cost per correct answer.
              Saving is input-side only; at r=50 typed CSV retakes the lead.
            </p>
          </div>
        </div>
        <p className="text-xs text-zinc-500 mt-4">
          Numbers are generated from published trial stores. Relative price units per million
          tokens, not vendor prices. See{' '}
          <a href="#/benchmarks" className="text-teal-500 hover:text-teal-400">Benchmarks</a>{' '}
          for details.
        </p>
      </section>

      {/* Links */}
      <section>
        <h2 className="text-2xl font-bold text-zinc-100 mb-4">Explore</h2>
        <div className="flex flex-wrap gap-3">
          <a
            href="#/playground"
            data-testid="explore-playground"
            className="tap inline-flex items-center gap-2 rounded-lg bg-teal-600 px-4 text-sm font-medium text-white hover:bg-teal-500 transition-colors duration-100"
          >
            Open Playground
            <span aria-hidden="true">→</span>
          </a>
          <a
            href="#/benchmarks"
            data-testid="explore-benchmarks"
            className="tap inline-flex items-center gap-2 rounded-lg border border-zinc-700 px-4 text-sm font-medium text-zinc-300 hover:bg-zinc-800 transition-colors duration-100"
          >
            View Benchmarks
          </a>
          <a
            href="#/docs"
            data-testid="explore-docs"
            className="tap inline-flex items-center gap-2 rounded-lg border border-zinc-700 px-4 text-sm font-medium text-zinc-300 hover:bg-zinc-800 transition-colors duration-100"
          >
            Read Docs
          </a>
          <a
            href="https://github.com/nikhilpatidar/entropy42"
            className="tap inline-flex items-center gap-2 rounded-lg border border-zinc-700 px-4 text-sm font-medium text-zinc-300 hover:bg-zinc-800 transition-colors duration-100"
            target="_blank"
            rel="noopener noreferrer"
          >
            GitHub
          </a>
        </div>
      </section>
    </main>
  );
}
