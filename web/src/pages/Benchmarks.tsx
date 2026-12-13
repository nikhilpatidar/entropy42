import { useState, useEffect } from 'react';

interface BenchmarkData {
  price_model: {
    input: number;
    cached_input_fraction: number;
    output_ratios: number[];
    formula: string;
    note: string;
  };
  models: Record<string, { label: string; identity_verified: boolean }>;
  experiments: Record<string, {
    title: string;
    note: string;
    store: string;
    // Added by the exporter: what kind of evidence this experiment is, so a reader can tell a
    // synthetic in-distribution run from an independent out-of-distribution one, and see which
    // response policy was used and which codec grammar wrote the payloads.
    design?: {
      kind?: string;
      policy?: string;
      grammar?: string;
      trained_arms?: string[];
      evidenced?: string;
    };
    n_trials: number;
    models: string[];
    conditions: string[];
    datasets: string[];
    billed: any;
    summary: Record<string, Record<string, {
      n_trials: number;
      n_cases: number;
      e2e: number | null;
      e2e_ci: [number, number] | null;
      mean_input_tokens: number | null;
      mean_output_tokens: number | null;
      cost_per_correct: Record<string, number | null>;
      cost_per_correct_with_usage_only?: Record<string, number | null>;
    }>>;
  }>;
}

interface ParetoPoint {
  name: string;
  cost: number;
  acc: number;
  frontier: boolean;
}

// Inline-SVG Pareto view: accuracy vs cost-per-correct at the selected ratio.
// Frontier = points not dominated (no other point has accuracy >= and cost <=).
function ParetoView({ points, ratio }: { points: ParetoPoint[]; ratio: number }) {
  const usable = points.filter(p => Number.isFinite(p.cost) && p.cost > 0);
  if (usable.length < 2) return null;

  const W = 760;
  const H = 340;
  const M = { top: 16, right: 16, bottom: 40, left: 52 };
  const iw = W - M.left - M.right;
  const ih = H - M.top - M.bottom;

  const costs = usable.map(p => p.cost);
  const logMin = Math.log10(Math.min(...costs));
  const logMax = Math.log10(Math.max(...costs));
  const pad = (logMax - logMin) * 0.08 || 0.1;
  const x = (c: number) => M.left + ((Math.log10(c) - logMin + pad) / (logMax - logMin + 2 * pad)) * iw;
  const accs = usable.map(p => p.acc);
  const yMin = Math.max(0, Math.min(...accs) - 0.05);
  const yMax = Math.min(1, Math.max(...accs) + 0.05);
  const y = (a: number) => M.top + ih - ((a - yMin) / (yMax - yMin || 1)) * ih;

  const xTicks: number[] = [];
  for (let e = Math.ceil(logMin); e <= Math.floor(logMax); e++) {
    for (const m of [1, 2, 5]) {
      const v = m * 10 ** e;
      if (v >= 10 ** logMin && v <= 10 ** logMax) xTicks.push(v);
    }
  }
  if (xTicks.length > 6) xTicks.length = 0, xTicks.push(...usable.map(p => p.cost).sort((a, b) => a - b).filter((_, i, arr) => i === 0 || i === arr.length - 1));

  const yTicks = [0.25, 0.5, 0.75].filter(t => t >= yMin && t <= yMax);

  return (
    <div className="mt-6 rounded-lg bg-zinc-900 border border-zinc-800 p-4">
      <h3 className="text-sm font-semibold text-zinc-300 mb-1">
        Pareto view — accuracy vs cost/correct at r={ratio}
      </h3>
      <p className="text-xs text-zinc-500 mb-3">
        Teal rings mark the frontier: representations no other beats on both axes at once.
        Log-scaled cost axis.
      </p>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img"
        aria-label={`Pareto scatter of accuracy versus cost per correct at output-to-input ratio ${ratio}`}>
        {xTicks.map(t => (
          <g key={`x${t}`}>
            <line x1={x(t)} x2={x(t)} y1={M.top} y2={M.top + ih} stroke="#27272a" strokeWidth="1" />
            <text x={x(t)} y={H - 12} textAnchor="middle" className="fill-zinc-500" fontSize="11">
              {t < 0.01 ? t.toExponential(0) : t.toFixed(t < 1 ? 4 : 3).replace(/\.?0+$/, '')}
            </text>
          </g>
        ))}
        {yTicks.map(t => (
          <g key={`y${t}`}>
            <line x1={M.left} x2={M.left + iw} y1={y(t)} y2={y(t)} stroke="#27272a" strokeWidth="1" />
            <text x={M.left - 8} y={y(t) + 4} textAnchor="end" className="fill-zinc-500" fontSize="11">
              {(t * 100).toFixed(0)}%
            </text>
          </g>
        ))}
        <line x1={M.left} x2={M.left + iw} y1={M.top + ih} y2={M.top + ih} stroke="#3f3f46" strokeWidth="1" />
        <line x1={M.left} x2={M.left} y1={M.top} y2={M.top + ih} stroke="#3f3f46" strokeWidth="1" />
        <text x={M.left + iw / 2} y={H - 1} textAnchor="middle" className="fill-zinc-600" fontSize="10">
          cost per correct (relative units per million tokens)
        </text>
        {usable.map(p => (
          <g key={p.name}>
            {p.frontier && (
              <circle cx={x(p.cost)} cy={y(p.acc)} r="8" fill="none" stroke="#2dd4bf" strokeWidth="1" opacity="0.6" />
            )}
            <circle cx={x(p.cost)} cy={y(p.acc)} r="4.5" fill={p.frontier ? "#2dd4bf" : "#71717a"} />
            <text x={x(p.cost) + 10} y={y(p.acc) + 3.5} className="fill-zinc-400" fontSize="11">
              {p.name}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

export function BenchmarksPage() {
  const [data, setData] = useState<BenchmarkData | null>(null);
  const [selectedExperiment, setSelectedExperiment] = useState<string>('');
  const [selectedModel, setSelectedModel] = useState<string>('');
  const [selectedRatio, setSelectedRatio] = useState<number>(5);
  const [usageOnly, setUsageOnly] = useState<boolean>(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch('data/benchmark.json')
      .then(res => res.json())
      .then(d => {
        setData(d);
        const firstExp = Object.keys(d.experiments)[0];
        setSelectedExperiment(firstExp);
        setSelectedModel(d.experiments[firstExp].models[0]);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        <div className="text-zinc-400">Loading benchmarks...</div>
      </main>
    );
  }

  if (!data) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        <div className="text-red-400">Failed to load benchmark data</div>
      </main>
    );
  }

  const experiment = data.experiments[selectedExperiment];
  const summary = experiment?.summary[selectedModel] || {};
  const conditions = Object.keys(summary);

  // Pareto points at the selected ratio and cost basis; frontier = not dominated.
  const costKey = String(selectedRatio);
  const plainPoints = conditions
    .map(name => {
      const stats = summary[name];
      const costs = usageOnly && stats.cost_per_correct_with_usage_only
        ? stats.cost_per_correct_with_usage_only
        : stats.cost_per_correct;
      return { name, cost: costs?.[costKey], acc: stats.e2e };
    })
    .filter((p): p is { name: string; cost: number; acc: number } =>
      typeof p.cost === 'number' && typeof p.acc === 'number');
  const paretoPoints: ParetoPoint[] = plainPoints.map(p => ({
    ...p,
    frontier: !plainPoints.some(q =>
      q.name !== p.name && q.acc >= p.acc && q.cost <= p.cost &&
      (q.acc > p.acc || q.cost < p.cost)),
  }));

  return (
    <main className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
      <h1 className="text-3xl font-bold text-zinc-50 mb-2">Benchmarks</h1>
      <p className="text-zinc-400 mb-8">
        Live trial data from published experiment stores. Numbers are generated from
        <code className="mx-1 rounded bg-zinc-800 px-1 py-0.5 text-xs">scripts/export_benchmark.py</code>
        and traceable to trial stores in <code className="rounded bg-zinc-800 px-1 py-0.5 text-xs">results/public/</code>.
      </p>

      {/* Controls */}
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <div>
          <label className="block text-sm font-medium text-zinc-300 mb-2">Experiment</label>
          <select
            value={selectedExperiment}
            onChange={(e) => {
              setSelectedExperiment(e.target.value);
              setSelectedModel(data.experiments[e.target.value].models[0]);
            }}
            className="w-full rounded-lg bg-zinc-900 border border-zinc-800 px-3 py-2 text-sm text-zinc-300"
          >
            {Object.keys(data.experiments).map(exp => (
              <option key={exp} value={exp}>{exp}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-sm font-medium text-zinc-300 mb-2">Model</label>
          <select
            value={selectedModel}
            onChange={(e) => setSelectedModel(e.target.value)}
            className="w-full rounded-lg bg-zinc-900 border border-zinc-800 px-3 py-2 text-sm text-zinc-300"
          >
            {experiment?.models.map(m => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-sm font-medium text-zinc-300 mb-2">
            Output/input ratio (r={selectedRatio})
          </label>
          <input
            type="range"
            min="0"
            max={data.price_model.output_ratios.length - 1}
            value={data.price_model.output_ratios.indexOf(selectedRatio)}
            onChange={(e) => setSelectedRatio(data.price_model.output_ratios[parseInt(e.target.value)])}
            className="w-full"
          />
        </div>
      </div>

      {/* Experiment info */}
      <div className="mb-6 rounded-lg bg-zinc-900 border border-zinc-800 p-4">
        <h2 className="text-lg font-semibold text-zinc-100 mb-2">{experiment.title}</h2>
        <p className="text-sm text-zinc-400 mb-3">{experiment.note}</p>
        {experiment.design && (
          <div className="mb-3 flex flex-wrap gap-2 text-xs">
            {Object.entries(experiment.design).map(([k, v]) => (
              <span key={k} className="rounded border border-zinc-700 px-2 py-0.5 text-zinc-400">
                <span className="text-zinc-500">{k}:</span> {Array.isArray(v) ? v.join(", ") : String(v)}
              </span>
            ))}
          </div>
        )}
        <div className="flex flex-wrap gap-4 text-xs text-zinc-500">
          <span>{experiment.n_trials} trials</span>
          <span>{conditions.length} conditions</span>
          <span>{experiment.datasets.length} datasets</span>
        </div>
      </div>

      {/* Cost accounting control */}
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <span className="text-sm font-medium text-zinc-300">Cost/correct basis:</span>
        <div className="inline-flex rounded-lg border border-zinc-800 overflow-hidden" role="group" aria-label="Cost basis">
          <button
            type="button"
            onClick={() => setUsageOnly(false)}
            aria-pressed={!usageOnly}
            className={`px-3 py-1.5 text-xs transition-colors duration-100 ${!usageOnly ? 'bg-teal-600/20 text-teal-300' : 'text-zinc-400 hover:text-zinc-200'}`}
          >
            All trials (missing usage = failure)
          </button>
          <button
            type="button"
            onClick={() => setUsageOnly(true)}
            aria-pressed={usageOnly}
            className={`px-3 py-1.5 text-xs transition-colors duration-100 ${usageOnly ? 'bg-teal-600/20 text-teal-300' : 'text-zinc-400 hover:text-zinc-200'}`}
          >
            Usage-only
          </button>
        </div>
        <span className="text-xs text-zinc-500">
          Cached input already priced in at {data.price_model.cached_input_fraction * 100}% of the input rate.
        </span>
      </div>

      {/* Results table */}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-zinc-800">
              <th className="px-4 py-3 text-left font-medium text-zinc-300">Condition</th>
              <th className="px-4 py-3 text-right font-medium text-zinc-300">Accuracy (E2E)</th>
              <th className="px-4 py-3 text-right font-medium text-zinc-300">95% CI</th>
              <th className="px-4 py-3 text-right font-medium text-zinc-300">Mean input</th>
              <th className="px-4 py-3 text-right font-medium text-zinc-300">Mean output</th>
              <th className="px-4 py-3 text-right font-medium text-zinc-300">Cost/correct</th>
            </tr>
          </thead>
          <tbody>
            {conditions.map(cond => {
              const stats = summary[cond];
              if (!stats) return null;
              const costs = usageOnly && stats.cost_per_correct_with_usage_only
                ? stats.cost_per_correct_with_usage_only
                : stats.cost_per_correct;
              const cost = costs[String(selectedRatio)];
              return (
                <tr key={cond} className="border-b border-zinc-900 hover:bg-zinc-900/50">
                  <td className="px-4 py-3 font-medium text-zinc-200">{cond}</td>
                  <td className="px-4 py-3 text-right text-zinc-300">
                    {stats.e2e !== null ? `${(stats.e2e * 100).toFixed(1)}%` : 'n/a'}
                  </td>
                  <td className="px-4 py-3 text-right text-zinc-500 text-xs">
                    {stats.e2e_ci ? `[${(stats.e2e_ci[0] * 100).toFixed(1)}, ${(stats.e2e_ci[1] * 100).toFixed(1)}]` : 'n/a'}
                  </td>
                  <td className="px-4 py-3 text-right text-zinc-400">
                    {stats.mean_input_tokens !== null ? stats.mean_input_tokens.toFixed(0) : 'n/a'}
                  </td>
                  <td className="px-4 py-3 text-right text-zinc-400">
                    {stats.mean_output_tokens !== null ? stats.mean_output_tokens.toFixed(0) : 'n/a'}
                  </td>
                  <td className="px-4 py-3 text-right text-teal-400 font-medium">
                    {cost !== null ? cost.toFixed(6) : 'n/a'}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <ParetoView points={paretoPoints} ratio={selectedRatio} />

      {/* Price model */}
      <div className="mt-8 rounded-lg bg-zinc-900 border border-zinc-800 p-4">
        <h3 className="text-sm font-semibold text-zinc-300 mb-2">Price model</h3>
        <p className="text-xs text-zinc-500 mb-2">{data.price_model.formula}</p>
        <p className="text-xs text-zinc-500">{data.price_model.note}</p>
      </div>

      {/* Link to artifacts */}
      <div className="mt-4 text-xs text-zinc-600">
        Trial store:{' '}
        <a
          href={`https://github.com/nikhilpatidar/entropy42/blob/main/${experiment.store}`}
          className="text-teal-500 hover:text-teal-400"
          target="_blank"
          rel="noopener noreferrer"
        >
          {experiment.store}
        </a>
      </div>
    </main>
  );
}