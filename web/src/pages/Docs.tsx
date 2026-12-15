import { useState } from 'react';

interface DocSection {
  title: string;
  content: React.ReactNode;
}

const SECTIONS: DocSection[] = [
  {
    title: 'Installation',
    content: (
      <div className="space-y-4">
        <p className="text-zinc-400">
          Entropy42 requires Python 3.11+. It is not published on PyPI yet; install from source.
        </p>
        <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4">
          <pre className="code-scroll text-sm text-zinc-300 font-mono">
{`git clone https://github.com/nikhilpatidar/entropy42.git
cd entropy42
python -m venv .venv
.venv/bin/pip install -e ".[tokens]"`}
          </pre>
        </div>
      </div>
    ),
  },
  {
    title: 'Quickstart',
    content: (
      <div className="space-y-4">
        <p className="text-zinc-400">
          Compress structured data and measure prompt token cost:
        </p>
        <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4">
          <pre className="code-scroll text-sm text-zinc-300 font-mono">
{`from entropy42 import optimize, decompress

data = [
    {"id": 1, "name": "Alice", "status": "active", "score": 92.5},
    {"id": 2, "name": "Bob", "status": "inactive", "score": 67.3},
]

result = optimize(data, format="auto")
print(f"Format chosen: {result.format}")
print(f"Ratio: {result.ratio:.3f}")

# Verify round-trip
restored = decompress(result.payload, format=result.format)
assert restored == data, "Round-trip failed"`}
          </pre>
        </div>
        <p className="text-zinc-400">
          The selector tries each supported representation, verifies exact round-trip, and returns
          the one with the fewest prompt tokens.
        </p>
      </div>
    ),
  },
  {
    title: 'Python API',
    content: (
      <div className="space-y-4">
        <h3 className="text-lg font-semibold text-zinc-200">optimize(data, format='auto', ...)</h3>
        <p className="text-zinc-400">
          Choose the representation whose full prompt costs the fewest tokens. Parameters:
        </p>
        <ul className="list-disc list-inside text-zinc-400 space-y-1 text-sm">
          <li><code className="text-teal-400">data</code> — A flat table (list[dict]) or any JSON-serialisable object</li>
          <li><code className="text-teal-400">format</code> — Public format name: 'auto', 'csv', 'offu_v2', or 'json'</li>
          <li><code className="text-teal-400">tokenizer</code> — tiktoken encoding alias (default 'cl100k')</li>
          <li><code className="text-teal-400">question</code> — Optional question to include in prompt measurement</li>
          <li><code className="text-teal-400">allow_experimental</code> — Opt in to experimental formats</li>
        </ul>
        <p className="text-zinc-400 mt-4">
          Returns a <code className="text-teal-400">Result</code> with payload, format, token counts, and selection rationale.
        </p>

        <h3 className="text-lg font-semibold text-zinc-200 mt-6">compress(data, format='csv', ...)</h3>
        <p className="text-zinc-400">
          Encode with an explicit codec and measure its prompt cost. Same parameters as optimize
          but without the 'auto' selector.
        </p>

        <h3 className="text-lg font-semibold text-zinc-200 mt-6">decompress(payload, format='csv')</h3>
        <p className="text-zinc-400">
          Decode a payload produced by compress or optimize back to its source.
        </p>
      </div>
    ),
  },
  {
    title: 'CLI Reference',
    content: (
      <div className="space-y-4">
        <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4">
          <pre className="code-scroll text-sm text-zinc-300 font-mono">
{`# Compress with the automatic selector
entropy42 optimize examples/data/users.json

# Compress with a specific format
entropy42 compress examples/data/users.json --format offu_v2

# Decompress
entropy42 decompress payload.txt --format offu_v2

# Compare all representations
entropy42 compare examples/data/users.json

# Run the benchmark summary
entropy42 benchmark

# JSON output
entropy42 optimize examples/data/users.json --json`}
          </pre>
        </div>
      </div>
    ),
  },
  {
    title: 'Codecs',
    content: (
      <div className="space-y-4">
        <h3 className="text-lg font-semibold text-zinc-200">Stable formats</h3>
        <ul className="list-disc list-inside text-zinc-400 space-y-2 text-sm">
          <li><strong className="text-zinc-200">csv</strong> — Typed CSV with per-column type header, lossless</li>
          <li><strong className="text-zinc-200">offu_v2</strong> — OFFU V2: token-aware defaults-and-exceptions table format</li>
          <li><strong className="text-zinc-200">json</strong> — Minified JSON baseline, lossless</li>
        </ul>

        <h3 className="text-lg font-semibold text-zinc-200 mt-6">Experimental formats</h3>
        <p className="text-zinc-400 text-sm mb-2">
          Research artifacts, exposed behind an explicit name and requiring <code className="text-teal-400">allow_experimental=True</code>:
        </p>
        <ul className="list-disc list-inside text-zinc-400 space-y-1 text-sm">
          <li><strong className="text-zinc-200">cic</strong> — CIC (per-column mode selection)</li>
          <li><strong className="text-zinc-200">offu_v3</strong> — OFFU V3 (explicit row ids)</li>
          <li><strong className="text-zinc-200">delta</strong> — Delta coding of monotone integer columns</li>
          <li><strong className="text-zinc-200">dict</strong> — Symbol substitution for repeated strings</li>
          <li><strong className="text-zinc-200">rle</strong> — Run-length coding of identical rows</li>
          <li><strong className="text-zinc-200">compact</strong> — Pipe-delimited header-tagged table</li>
        </ul>
      </div>
    ),
  },
  {
    title: 'Examples',
    content: (
      <div className="space-y-4">
        <p className="text-zinc-400">
          Example datasets are in <code className="rounded bg-zinc-800 px-1 py-0.5 text-xs">examples/data/</code>:
        </p>
        <ul className="list-disc list-inside text-zinc-400 space-y-1 text-sm">
          <li><code className="text-teal-400">users.json</code> — User table with id, name, status, score</li>
          <li><code className="text-teal-400">events.json</code> — Event log with timestamps and outcomes</li>
          <li><code className="text-teal-400">metrics.json</code> — System metrics with units</li>
        </ul>
        <div className="rounded-lg bg-zinc-900 border border-zinc-800 p-4 mt-4">
          <pre className="code-scroll text-sm text-zinc-300 font-mono">
{`# Compare representations on an example
entropy42 compare examples/data/users.json

# Output shows:
# csv       742 tokens  ratio 1.38
# offu_v2   612 tokens  ratio 1.67
# json      1024 tokens ratio 1.00 (baseline)`}
          </pre>
        </div>
      </div>
    ),
  },
];

export function DocsPage() {
  const [searchQuery, setSearchQuery] = useState('');

  const filteredSections = SECTIONS.filter(section =>
    section.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
    JSON.stringify(section.content).toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <main className="safe-px mx-auto max-w-4xl py-12">
      <h1 className="text-3xl font-bold text-zinc-50 mb-2">Documentation</h1>
      <p className="text-zinc-400 mb-6">
        Install, use, and extend the Entropy42 framework.
      </p>

      <div className="mb-6">
        <label className="sr-only" htmlFor="docs-search">Search the documentation</label>
        <input
          id="docs-search"
          type="search"
          placeholder="Search documentation..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="tap w-full rounded-lg bg-zinc-900 border border-zinc-800 px-4 text-zinc-300 focus:outline-none focus:border-teal-600"
        />
      </div>

      <div className="space-y-8">
        {filteredSections.map((section, idx) => (
          <section key={idx} className="scroll-mt-24" id={section.title.toLowerCase().replace(/\s+/g, '-')}>
            <h2 className="text-2xl font-bold text-zinc-100 mb-4 pb-2 border-b border-zinc-800">
              {section.title}
            </h2>
            {section.content}
          </section>
        ))}
      </div>

      {filteredSections.length === 0 && (
        <div className="text-center text-zinc-500 py-12">
          No results found for "{searchQuery}"
        </div>
      )}

      <div className="mt-12 rounded-lg bg-zinc-900 border border-zinc-800 p-4">
        <p className="text-sm text-zinc-400">
          For full API documentation and source code, see the{' '}
          <a
            href="https://github.com/nikhilpatidar/entropy42"
            className="text-teal-500 hover:text-teal-400"
            target="_blank"
            rel="noopener noreferrer"
          >
            GitHub repository
          </a>
          .
        </p>
      </div>
    </main>
  );
}