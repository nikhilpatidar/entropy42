// Entropy42 - SVG chart helpers
// Grouped bars and dot plots with accessible titles/desc. No external dependencies.

const COLORS = [
  '#2dd4bf', '#22d3ee', '#a78bfa', '#fb923c',
  '#f472b6', '#34d399', '#fbbf24', '#60a5fa',
];

const FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
const MONO = '"JetBrains Mono", "Fira Code", monospace';
const GRID_COLOR = '#1e2c36';
const AXIS_COLOR = '#2a3d4a';
const TEXT_COLOR = '#9aa7b2';
const LABEL_COLOR = '#e6edf3';

function svgEl(tag, attrs = {}) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

function fmt(v) {
  if (v === null || v === undefined) return '-';
  if (typeof v !== 'number') return String(v);
  if (Math.abs(v) >= 1000) return (v / 1000).toFixed(1) + 'k';
  if (Number.isInteger(v)) return String(v);
  if (Math.abs(v) < 0.01) return v.toFixed(4);
  if (Math.abs(v) < 1) return v.toFixed(3);
  return v.toFixed(2);
}

/**
 * Grouped bar chart.
 * @param {HTMLElement} container - element to render into
 * @param {object} opts
 * @param {string} opts.title - chart title (also used as <title> in SVG)
 * @param {string} opts.desc - accessible description
 * @param {string[]} opts.groups - group labels (x-axis categories)
 * @param {string[]} opts.series - series names (legend entries)
 * @param {number[][]} opts.data - data[groupIndex][seriesIndex]
 * @param {string} opts.yLabel - y-axis label
 * @param {string} opts.yFmt - optional format function
 * @param {boolean} opts.showCI - show error bars from opts.ci[groupIndex][seriesIndex] = [lo, hi]
 * @param {number[][]} opts.ci - optional CI ranges matching data shape
 */
export function groupedBars(container, opts) {
  const {
    title = '', desc = '', groups = [], series = [],
    data = [], yLabel = '', yFmt = fmt, ci = null,
  } = opts;

  const W = container.clientWidth || 700;
  const PAD = { top: 20, right: 20, bottom: 60, left: 64 };
  const CHART_H = Math.max(180, Math.min(340, W * 0.45));
  const CW = W - PAD.left - PAD.right;
  const CH = CHART_H;
  // Rotated category labels need more room beneath the axis.
  const groupW0 = groups.length ? CW / groups.length : CW;
  const rotate0 = groups.length > 6 || groupW0 < 64;
  const H = CHART_H + PAD.top + (rotate0 ? 96 : PAD.bottom);

  // Compute scale
  let maxVal = 0;
  data.forEach((row, ri) => row.forEach((v, si) => {
    if (v === null || v === undefined) return;
    maxVal = Math.max(maxVal, v);
    if (ci && ci[ri] && ci[ri][si]) {
      maxVal = Math.max(maxVal, ci[ri][si][1]);
    }
  }));
  if (maxVal === 0) maxVal = 1;
  const yScale = v => CH - (v / maxVal) * CH;
  const nGroups = groups.length;
  const nSeries = series.length;
  const groupW = CW / nGroups;
  const barPad = Math.max(2, groupW * 0.08);
  const barW = (nGroups * nSeries ? (groupW - barPad * 2) / nSeries : 0);
  // A value label is only useful when it fits above its own bar.
  const showValueLabels = nGroups === 0 || barW >= 26;
  // Rotate the category labels once they get crowded.
  const rotateLabels = nGroups > 6 || groupW < 64;

  const svg = svgEl('svg', {
    width: '100%', viewBox: `0 0 ${W} ${H}`,
    'aria-label': title || 'Chart',
    role: 'img',
    style: 'display:block;overflow:visible',
  });
  const scroll = document.createElement('div');
  scroll.className = 'chart-scroll';
  scroll.appendChild(svg);
  svg.appendChild(svgEl('title')).textContent = title;
  if (desc) {
    const descEl = svgEl('desc');
    descEl.textContent = desc;
    svg.appendChild(descEl);
  }

  const g = svgEl('g', { transform: `translate(${PAD.left},${PAD.top})` });
  svg.appendChild(g);

  // Grid lines (5 ticks)
  const nTicks = 5;
  for (let i = 0; i <= nTicks; i++) {
    const val = (i / nTicks) * maxVal;
    const y = yScale(val);
    g.appendChild(svgEl('line', {
      x1: 0, y1: y, x2: CW, y2: y,
      stroke: GRID_COLOR, 'stroke-width': 1,
    }));
    const label = svgEl('text', {
      x: -6, y: y + 4,
      'text-anchor': 'end',
      fill: TEXT_COLOR,
      'font-size': '11',
      'font-family': MONO,
    });
    label.textContent = yFmt(val);
    g.appendChild(label);
  }

  // Axis lines
  g.appendChild(svgEl('line', {
    x1: 0, y1: CH, x2: CW, y2: CH,
    stroke: AXIS_COLOR, 'stroke-width': 1.5,
  }));
  g.appendChild(svgEl('line', {
    x1: 0, y1: 0, x2: 0, y2: CH,
    stroke: AXIS_COLOR, 'stroke-width': 1.5,
  }));

  // Bars
  data.forEach((row, gi) => {
    const groupX = gi * groupW + barPad;
    row.forEach((v, si) => {
      if (v === null || v === undefined) return;
      const x = groupX + si * barW;
      const barH = (v / maxVal) * CH;
      const y = CH - barH;
      const color = COLORS[si % COLORS.length];

      // Bar
      const rect = svgEl('rect', {
        x: x + 1, y, width: Math.max(1, barW - 2), height: barH,
        fill: color, rx: 2, ry: 2, opacity: 0.85,
      });
      const barTitle = svgEl('title');
      barTitle.textContent = `${groups[gi]} / ${series[si]}: ${yFmt(v)}`;
      rect.appendChild(barTitle);
      g.appendChild(rect);

      // CI error bar
      if (ci && ci[gi] && ci[gi][si]) {
        const [lo, hi] = ci[gi][si];
        const barMidX = x + barW / 2;
        const yLo = yScale(lo);
        const yHi = yScale(hi);
        g.appendChild(svgEl('line', {
          x1: barMidX, y1: yLo, x2: barMidX, y2: yHi,
          stroke: color, 'stroke-width': 1.5,
        }));
        g.appendChild(svgEl('line', {
          x1: barMidX - 4, y1: yLo, x2: barMidX + 4, y2: yLo,
          stroke: color, 'stroke-width': 1.5,
        }));
        g.appendChild(svgEl('line', {
          x1: barMidX - 4, y1: yHi, x2: barMidX + 4, y2: yHi,
          stroke: color, 'stroke-width': 1.5,
        }));
      }

      // Value label, when the bar is wide enough for it to be legible. It sits above the
      // CI whisker when there is one, so the error bar never crosses the text.
      if (showValueLabels) {
        let labelY = y - 3;
        if (ci && ci[gi] && ci[gi][si]) {
          labelY = Math.min(labelY, yScale(ci[gi][si][1]) - 4);
        }
        const vlbl = svgEl('text', {
          x: barMidX(gi, si, x, barW), y: labelY,
          'text-anchor': 'middle', fill: LABEL_COLOR,
          'font-size': '10', 'font-family': MONO,
        });
        vlbl.textContent = yFmt(v);
        g.appendChild(vlbl);
      }
    });

    // X label
    const xlbl = svgEl('text', {
      x: groupX + (nSeries * barW) / 2,
      y: CH + 16,
      'text-anchor': rotateLabels ? 'end' : 'middle',
      fill: TEXT_COLOR,
      'font-size': '11', 'font-family': FONT,
    });
    if (rotateLabels) {
      xlbl.setAttribute('transform', `rotate(-35, ${groupX + (nSeries * barW) / 2}, ${CH + 16})`);
    }
    xlbl.textContent = groups[gi];
    g.appendChild(xlbl);
  });

  // Y-axis label
  if (yLabel) {
    const ylbl = svgEl('text', {
      x: -PAD.left + 12, y: CH / 2,
      'text-anchor': 'middle', fill: TEXT_COLOR,
      'font-size': '11', 'font-family': FONT,
      transform: `rotate(-90, ${-PAD.left + 12}, ${CH / 2})`,
    });
    ylbl.textContent = yLabel;
    g.appendChild(ylbl);
  }

  container.innerHTML = '';
  container.appendChild(scroll);

  // Legend
  const legend = document.createElement('div');
  legend.className = 'chart-legend';
  legend.setAttribute('aria-label', 'Legend');
  series.forEach((s, i) => {
    const item = document.createElement('div');
    item.className = 'chart-legend-item';
    const swatch = document.createElement('div');
    swatch.className = 'chart-legend-swatch';
    swatch.style.background = COLORS[i % COLORS.length];
    const lbl = document.createElement('span');
    lbl.textContent = s;
    item.appendChild(swatch);
    item.appendChild(lbl);
    legend.appendChild(item);
  });
  container.appendChild(legend);
}

function barMidX(gi, si, x, barW) {
  return x + barW / 2;
}

/**
 * Interval plot: one row per group and series, drawn as a range.
 *
 * A cost that is only known to lie between two bounds has no point to plot, so the range
 * itself is the mark. When the value is exact the range collapses to a dot and is drawn
 * as one. This is the honest way to show a cost per correct answer that the published
 * accounting could only bound.
 *
 * @param {HTMLElement} container
 * @param {object} opts
 * @param {string} opts.title
 * @param {string} opts.desc
 * @param {string[]} opts.groups
 * @param {string[]} opts.series
 * @param {number[][]} opts.intervals - intervals[groupIndex][seriesIndex] = [lo, hi]
 * @param {number[][]} opts.points - optional exact values to mark with a solid dot
 * @param {string} opts.xLabel
 * @param {Function} opts.xFmt
 */
export function intervalPlot(container, opts) {
  const {
    title = '', desc = '', groups = [], series = [],
    intervals = [], points = [], xLabel = '', xFmt = fmt,
  } = opts;

  const W = container.clientWidth || 700;
  const PAD = { top: 20, right: 90, bottom: 56, left: 120 };
  const ROW_H = 26;
  const CH = Math.max(groups.length * ROW_H * series.length, groups.length * ROW_H, 60);
  const H = CH + PAD.top + PAD.bottom;
  const CW = W - PAD.left - PAD.right;

  let minVal = Infinity, maxVal = -Infinity;
  intervals.forEach(row => row.forEach(range => {
    if (!range) return;
    minVal = Math.min(minVal, range[0]);
    maxVal = Math.max(maxVal, range[1]);
  }));
  points.forEach(row => row.forEach(v => {
    if (v === null || v === undefined) return;
    minVal = Math.min(minVal, v);
    maxVal = Math.max(maxVal, v);
  }));
  if (!isFinite(minVal)) { minVal = 0; maxVal = 1; }
  if (minVal === maxVal) { maxVal = minVal + 1; }
  const xScale = v => PAD.left + ((v - minVal) / (maxVal - minVal)) * CW;

  const svg = svgEl('svg', {
    width: '100%', viewBox: `0 0 ${W} ${H}`,
    'aria-label': title || 'Chart', role: 'img',
    style: 'display:block;overflow:visible',
  });
  const scroll = document.createElement('div');
  scroll.className = 'chart-scroll';
  scroll.appendChild(svg);
  svg.appendChild(svgEl('title')).textContent = title;
  if (desc) { const d = svgEl('desc'); d.textContent = desc; svg.appendChild(d); }

  const nTicks = 5;
  for (let i = 0; i <= nTicks; i++) {
    const val = minVal + (i / nTicks) * (maxVal - minVal);
    const x = xScale(val);
    svg.appendChild(svgEl('line', {
      x1: x, y1: PAD.top, x2: x, y2: PAD.top + CH,
      stroke: GRID_COLOR, 'stroke-width': 1,
    }));
    const lbl = svgEl('text', {
      x, y: PAD.top + CH + 16, 'text-anchor': 'middle',
      fill: TEXT_COLOR, 'font-size': '11', 'font-family': MONO,
    });
    lbl.textContent = xFmt(val);
    svg.appendChild(lbl);
  }

  groups.forEach((grp, gi) => {
    const baseY = PAD.top + gi * series.length * ROW_H + ROW_H / 2;
    series.forEach((sr, si) => {
      const y = baseY + si * ROW_H;
      const range = intervals[gi] && intervals[gi][si];
      const exact = points[gi] ? points[gi][si] : null;
      if (!range && (exact === null || exact === undefined)) return;
      const color = COLORS[si % COLORS.length];

      if (range) {
        const xLo = xScale(range[0]);
        const xHi = xScale(range[1]);
        if (Math.abs(xHi - xLo) > 1) {
          svg.appendChild(svgEl('line', {
            x1: xLo, y1: y, x2: xHi, y2: y,
            stroke: color, 'stroke-width': 3, opacity: 0.55, 'stroke-linecap': 'round',
          }));
          svg.appendChild(svgEl('line', {
            x1: xLo, y1: y - 5, x2: xLo, y2: y + 5,
            stroke: color, 'stroke-width': 1.5, opacity: 0.8,
          }));
          svg.appendChild(svgEl('line', {
            x1: xHi, y1: y - 5, x2: xHi, y2: y + 5,
            stroke: color, 'stroke-width': 1.5, opacity: 0.8,
          }));
        }
      }
      if (exact !== null && exact !== undefined) {
        const x = xScale(exact);
        svg.appendChild(svgEl('circle', {
          cx: x, cy: y, r: 4.5, fill: color, opacity: 0.95,
        }));
      }

      const valueText = range
        ? (Math.abs(range[1] - range[0]) < 1e-12
          ? xFmt(range[0])
          : `${xFmt(range[0])} - ${xFmt(range[1])}`)
        : xFmt(exact);
      const vlbl = svgEl('text', {
        x: PAD.left + CW + 8, y: y + 4, 'text-anchor': 'start',
        fill: LABEL_COLOR, 'font-size': '10', 'font-family': MONO,
      });
      vlbl.textContent = valueText;
      svg.appendChild(vlbl);

      const tip = svgEl('title');
      tip.textContent = `${grp} / ${sr}: ${valueText}`;
      svg.appendChild(tip);
    });

    const lbl = svgEl('text', {
      x: PAD.left - 8, y: baseY + 4, 'text-anchor': 'end',
      fill: LABEL_COLOR, 'font-size': '11', 'font-family': FONT,
    });
    lbl.textContent = grp.length > 18 ? grp.slice(0, 17) + '...' : grp;
    svg.appendChild(lbl);
  });

  if (xLabel) {
    const xlbl = svgEl('text', {
      x: PAD.left + CW / 2, y: H - 10, 'text-anchor': 'middle',
      fill: TEXT_COLOR, 'font-size': '11', 'font-family': FONT,
    });
    xlbl.textContent = xLabel;
    svg.appendChild(xlbl);
  }

  container.innerHTML = '';
  container.appendChild(scroll);

  const legend = document.createElement('div');
  legend.className = 'chart-legend';
  legend.setAttribute('aria-label', 'Legend');
  series.forEach((s, i) => {
    const item = document.createElement('div');
    item.className = 'chart-legend-item';
    const swatch = document.createElement('div');
    swatch.className = 'chart-legend-swatch';
    swatch.style.background = COLORS[i % COLORS.length];
    const lbl = document.createElement('span');
    lbl.textContent = s;
    item.appendChild(swatch);
    item.appendChild(lbl);
    legend.appendChild(item);
  });
  container.appendChild(legend);
}

/**
 * Dot plot (useful for showing CI ranges).
 * @param {HTMLElement} container
 * @param {object} opts
 * @param {string} opts.title
 * @param {string} opts.desc
 * @param {string[]} opts.groups
 * @param {string[]} opts.series
 * @param {number[][]} opts.points - point estimate data[group][series]
 * @param {number[][][]} opts.ci - ci[group][series] = [lo, hi] or null
 * @param {string} opts.xLabel
 * @param {Function} opts.xFmt
 */
export function dotPlot(container, opts) {
  const {
    title = '', desc = '', groups = [], series = [],
    points = [], ci = [], xLabel = '', xFmt = fmt,
  } = opts;

  const W = container.clientWidth || 700;
  const PAD = { top: 20, right: 30, bottom: 60, left: 100 };
  const ROW_H = 28;
  const CH = Math.max(groups.length * ROW_H * series.length, groups.length * ROW_H);
  const H = CH + PAD.top + PAD.bottom;
  const CW = W - PAD.left - PAD.right;

  let minVal = Infinity, maxVal = -Infinity;
  points.forEach(row => row.forEach((v, si) => {
    if (v === null || v === undefined) return;
    minVal = Math.min(minVal, v);
    maxVal = Math.max(maxVal, v);
    if (ci[groups.indexOf(groups[groups.indexOf(groups[0])])]) {}
  }));
  // Use CI for bounds if available
  ci.forEach((row, gi) => row.forEach((range, si) => {
    if (!range) return;
    minVal = Math.min(minVal, range[0]);
    maxVal = Math.max(maxVal, range[1]);
  }));
  if (!isFinite(minVal)) { minVal = 0; maxVal = 1; }
  if (minVal === maxVal) { maxVal = minVal + 1; }

  const xScale = v => PAD.left + ((v - minVal) / (maxVal - minVal)) * CW;

  const svg = svgEl('svg', {
    width: '100%', viewBox: `0 0 ${W} ${H}`,
    'aria-label': title, role: 'img',
    style: 'display:block;overflow:visible',
  });
  const scroll = document.createElement('div');
  scroll.className = 'chart-scroll';
  scroll.appendChild(svg);
  svg.appendChild(svgEl('title')).textContent = title;
  if (desc) { const d = svgEl('desc'); d.textContent = desc; svg.appendChild(d); }

  // X grid
  const nTicks = 5;
  for (let i = 0; i <= nTicks; i++) {
    const val = minVal + (i / nTicks) * (maxVal - minVal);
    const x = xScale(val);
    svg.appendChild(svgEl('line', {
      x1: x, y1: PAD.top, x2: x, y2: PAD.top + CH,
      stroke: GRID_COLOR, 'stroke-width': 1,
    }));
    const lbl = svgEl('text', {
      x, y: PAD.top + CH + 16,
      'text-anchor': 'middle', fill: TEXT_COLOR,
      'font-size': '11', 'font-family': MONO,
    });
    lbl.textContent = xFmt(val);
    svg.appendChild(lbl);
  }

  // Rows
  groups.forEach((grp, gi) => {
    const baseY = PAD.top + gi * series.length * ROW_H + ROW_H;
    series.forEach((sr, si) => {
      const y = baseY + si * ROW_H;
      const v = points[gi] && points[gi][si];
      if (v === null || v === undefined) return;
      const color = COLORS[si % COLORS.length];
      const x = xScale(v);

      // CI bar
      const range = ci[gi] && ci[gi][si];
      if (range) {
        const xLo = xScale(range[0]);
        const xHi = xScale(range[1]);
        svg.appendChild(svgEl('line', {
          x1: xLo, y1: y, x2: xHi, y2: y,
          stroke: color, 'stroke-width': 1.5, opacity: 0.6,
        }));
        svg.appendChild(svgEl('line', {
          x1: xLo, y1: y - 4, x2: xLo, y2: y + 4,
          stroke: color, 'stroke-width': 1.5, opacity: 0.6,
        }));
        svg.appendChild(svgEl('line', {
          x1: xHi, y1: y - 4, x2: xHi, y2: y + 4,
          stroke: color, 'stroke-width': 1.5, opacity: 0.6,
        }));
      }

      // Dot
      const circle = svgEl('circle', {
        cx: x, cy: y, r: 5, fill: color, opacity: 0.9,
      });
      const tip = svgEl('title');
      tip.textContent = `${grp} / ${sr}: ${xFmt(v)}${range ? ` [${xFmt(range[0])}, ${xFmt(range[1])}]` : ''}`;
      circle.appendChild(tip);
      svg.appendChild(circle);
    });

    // Group label
    const lblY = PAD.top + gi * series.length * ROW_H + (series.length * ROW_H) / 2 + 4;
    const lbl = svgEl('text', {
      x: PAD.left - 8, y: lblY,
      'text-anchor': 'end', fill: LABEL_COLOR,
      'font-size': '11', 'font-family': FONT,
    });
    lbl.textContent = grp.length > 16 ? grp.slice(0, 15) + '...' : grp;
    svg.appendChild(lbl);
  });

  container.innerHTML = '';
  container.appendChild(scroll);

  const legend = document.createElement('div');
  legend.className = 'chart-legend';
  series.forEach((s, i) => {
    const item = document.createElement('div');
    item.className = 'chart-legend-item';
    const swatch = document.createElement('div');
    swatch.className = 'chart-legend-swatch';
    swatch.style.background = COLORS[i % COLORS.length];
    const lbl = document.createElement('span');
    lbl.textContent = s;
    item.appendChild(swatch);
    item.appendChild(lbl);
    legend.appendChild(item);
  });
  container.appendChild(legend);
}