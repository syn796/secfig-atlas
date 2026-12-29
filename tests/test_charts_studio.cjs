// 用 Node 22.12 及以上版本执行 node --test tests/test_charts_studio.cjs。
// 默认使用仓库内自制的测试表。设置 SECFIG_TABLES 可对外部原表运行同一组断言。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const {
  tabularBlocks, readTabular, parseTable, model, referenceStyle, referenceSettings, recommendedFigures,
  drawChart, pythonSource, pgfSource,
} = require('../web/js/charts.js');

const tables = process.env.SECFIG_TABLES || path.join(__dirname, 'fixtures', 'tables');
const paper = (n, index = 0, type = 'heatmap') =>
  parseTable(fs.readFileSync(path.join(tables, 'tab' + n + '.tex'), 'utf8'), { index, type });
const figures = require('../data/figures.json').figures.filter(f => f.visual_pattern === 'data_chart');
const presets = require('../web/templates/chart_presets.json');
const realFigure = id => {
  const f = figures.find(f => f.figure_id === id);
  assert.ok(f, '缺少图库记录 ' + id);
  return f;
};
const safe = realFigure('usenix_sec-2024-duta-fig9');
const wing = realFigure('usenix_sec-2024-wang-mingzhe-fig8');
const flow = realFigure('usenix_sec-2025-jiang-yuancheng-fig4');
const ccsLine = realFigure('acm_ccs-2026-arxiv-2608.03737-fig8');
const ccsHeat = realFigure('acm_ccs-2025-YuldoshkhujaevJ25-fig8');

// 最小 SVG 节点只实现挂载、属性与序列化，所有几何计算都执行工坊的真实绘制函数。
class SvgElement {
  constructor(tag) {
    this.tag = tag;
    this.attrs = {};
    this.children = [];
    this.textContent = '';
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  append(child) { this.children.push(child); }
  get outerHTML() {
    const attrs = Object.entries(this.attrs).map(([k, v]) => ' ' + k + '="' + v.replaceAll('"', '&quot;') + '"').join('');
    const content = String(this.textContent).replaceAll('&', '&amp;').replaceAll('<', '&lt;');
    return '<' + this.tag + attrs + '>' + content + this.children.map(c => c.outerHTML).join('') + '</' + this.tag + '>';
  }
}
function sources(table, options) {
  const m = model(table, options);
  global.document = { createElementNS: (_, tag) => new SvgElement(tag) };
  let drawing;
  try { drawing = drawChart(m); } finally { delete global.document; }
  const svg = drawing.outerHTML;
  const py = pythonSource(m), tex = pgfSource(m);
  for (const source of [svg, py, tex]) assert.doesNotMatch(source, /\b(?:NaN|Infinity|undefined)\b/);
  assert.match(py, /"pdf\.fonttype": 42/);
  return { svg, py, tex, m, elements: drawing.children };
}
function fromReference(figure, table = parseTable(presets[0].data)) {
  const settings = referenceSettings(figure);
  assert.deepEqual(settings.colors, figure.palette.map(c => c.hex.toUpperCase()));
  const result = sources(table, { ...settings, type: settings.style.chart_subtype });
  for (const source of [result.svg, result.py, result.tex]) assert.ok(source.includes(settings.colors[0].slice(1)));
  return result;
}

const dimensions = {
  2: [[12, 8]], 3: [[12, 8]], 4: [[3, 9], [12, 7]], 5: [[4, 7], [7, 6]], 6: [[3, 3], [6, 8], [5, 5]],
};
for (const [n, sizes] of Object.entries(dimensions)) {
  test('tab' + n + '.tex 的全部 ' + sizes.length + ' 个子表均可解析并导出', () => {
    const raw = fs.readFileSync(path.join(tables, 'tab' + n + '.tex'), 'utf8');
    assert.equal(tabularBlocks(raw).length, sizes.length);
    assert.equal(parseTable(raw).subtableCount, sizes.length);
    for (const [index, [rows, cols]] of sizes.entries()) {
      const type = n === '2' ? 'heatmap' : 'grouped_bar';
      const table = parseTable(raw, { index, type });
      assert.equal(table.format, 'LaTeX');
      assert.equal(table.labels.length, rows);
      assert.equal(table.headers.length, cols + 1);
      assert.equal(new Set(table.labels).size, rows);
      assert.ok(table.values.every(row => row.length === cols && (n === '2' || row.every(Number.isFinite))));
      const { svg } = sources(table, { type, width: 7 });
      assert.equal((svg.match(/class="(?:cell|bar)"/g) || []).length, rows * cols);
    }
    assert.throws(() => readTabular(raw, sizes.length), /子表不存在/);
  });
}

test('分类裁决、分数和百分数保留各自的量纲', () => {
  const mixed = paper(2);
  assert.equal(mixed.headers[1], '交接激活 前 / 后');
  assert.deepEqual(mixed.values[0].slice(-3), [50, 100, 100]);
  assert.deepEqual(mixed.values[6].slice(0, 5), ['R / A', 'R / A', 'R / A', 'R / A', 'R / R']);
  const numeric = paper(2, 0, 'line');
  assert.equal(numeric.ignoredColumns, 5);
  assert.match(numeric.warnings.join(''), /热力图/);
  const fractions = paper(3);
  assert.equal(fractions.values[0][0], 146 / 289 * 100);
  assert.equal(fractions.values[0][1], 50.52);
  assert.equal(fractions.headers[1], '首判正确 (%)');
  const source = '方案,前,后\n甲,A/A,R / A\n乙,V / A,R/R';
  assert.throws(() => parseTable(source, { type: 'line' }), /切换至热力图/);
  const table = parseTable(source);
  assert.equal(table.discrete, true);
  const { m, svg, py, tex } = fromReference(ccsHeat, table);
  assert.equal(new Set(m.heat.categories.map(c => c.color)).size, 4);
  assert.match(svg, />A\/A<\/text>/);
  assert.match(py, /classes = /);
  assert.doesNotMatch(py, /fig\.colorbar/);
  assert.match(tex, /\\addlegendentry\{\{R \/ A\}\}/);
  assert.doesNotMatch(tex, /colorbar/);
});

test('分组填充、多元组、百分位、点估计和文本说明列', () => {
  assert.deepEqual(paper(4).values[0].slice(-3), [10, 5, 0]);
  const b = paper(4, 1);
  assert.deepEqual(b.labels.slice(0, 4), ['轻载 · 2 s', '轻载 · 5 s', '轻载 · 10 s', '轻载 · 30 s']);
  assert.deepEqual(b.values[1].slice(0, 3), [.5, 100, 0]);
  assert.deepEqual(paper(5).values[1].slice(0, 2), [52, 91.67]);
  assert.match(paper(5).warnings.join(''), /跳过含区间的合计行/);
  assert.equal(paper(5, 1).labels.at(-1), '合计');
  assert.equal(paper(6).ignoredColumns, 1);
  assert.ok(!paper(6).headers.includes('计时范围'));
  const latency = paper(6, 1);
  assert.deepEqual(latency.headers.slice(2, 4), ['B5 承诺形成 (P50)', 'B5 承诺形成 (P95)']);
  assert.deepEqual(latency.values[0], [500, 1.041, 1.338, 13.681, 15.759, 3.087, 478, 48]);
  assert.deepEqual(paper(6, 2).values[1], [250, -.293, -.333, 0, -10]);
});

test('嵌套短栈、行末注释、不同环境和既有分隔格式', () => {
  const tex = String.raw`% \begin{tabular}{ll} 注释 \end{tabular}
\begin{tabular}{lr}
名称 & \shortstack[c]{\textbf{第一行}\\{}第二行} \\
x\&y & 6/12 (50.00%) \\ % 注释
\end{tabular}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lr}
名称 & 误差 \\ 甲 & 0.13%--0.21% \\
\end{tabular*}`;
  assert.equal(tabularBlocks(tex).length, 2);
  assert.deepEqual(readTabular(tex), [['名称', '第一行 第二行'], ['x&y', '6/12 (50.00%)']]);
  assert.deepEqual(parseTable(tex).values, [[50]]);
  assert.deepEqual(parseTable(tex, { index: 1 }).values, [[.13, .21]]);
  assert.deepEqual(parseTable('X,Y\n"A,B","1,234"').values, [[1234]]);
  assert.deepEqual(parseTable('X\tY\nA\t-1.2e-3').values, [[-.0012]]);
  assert.deepEqual(parseTable('| X | Y |\n|---|---|\n| A | **4** |').values, [[4]]);
  assert.throws(() => parseTable('X,Y\nA,1/0'), /分母/);
  assert.throws(() => parseTable('X,Y\nA,1\nB,'), /数值/);
  for (const p of presets) assert.ok(parseTable(p.data, { type: p.type }).values.length);
});

const cumulative = { type: 'cdf', cdfMode: 'cumulative' };
function cdf(csv) {
  return sources(parseTable(csv, cumulative), cumulative);
}

test('折线图两轴在大基数、小跨度下保留可区分的刻度', () => {
  const table = parseTable('Batch,Latency\n200001,100001\n200002,100002\n200003,100003', { type: 'line' });
  const { elements } = sources(table, { type: 'line' });
  const values = elements.filter(el => el.tag === 'text').map(el => Number(el.textContent));
  for (const base of [100000, 200000]) {
    const ticks = values.filter(value => value >= base && value < base + 10);
    assert.ok(ticks.length >= 2, JSON.stringify(ticks));
    assert.equal(new Set(ticks).size, ticks.length);
    assert.ok(ticks.every(value => value >= base + 1 && value <= base + 3));
    assert.ok(ticks.some(value => !Number.isInteger(value)));
  }
});

test('TEE 示例的一个 1 改写为 100% 后，预览与两种源码保持一致', () => {
  const raw = presets.find(p => p.id === 'enclave').data;
  assert.ok(raw.endsWith(',1'));
  const original = cdf(raw), changed = cdf(raw.slice(0, -1) + '100%');
  assert.deepEqual(changed.m.series.map(s => s.points.at(-1)), [[2, 1], [2, 1], [2, 1]]);
  assert.match(changed.m.table.warnings.join(''), /SGX/);
  for (const key of ['svg', 'py', 'tex']) assert.equal(changed[key], original[key], key);
});

test('累计概率分列识别比例、百分号、表头单位、数值百分比和计数比', () => {
  const result = cdf('x,A,B,C (%),D,E\n1,0.5,50％,50,50,1/2\n2,1,100%,100,100,2/2');
  assert.deepEqual(result.m.table.values, [[.5, .5, .5, .5, .5], [1, 1, 1, 1, 1]]);
  assert.match(result.py, /\[0\.5,0\.5,0\.5,0\.5,0\.5\]/);
  assert.doesNotMatch(result.py, /data \/= 100/);
  assert.equal((result.tex.match(/\(1,0\.5\) \(2,1\)/g) || []).length, 5);
  assert.deepEqual(cdf('x,A (%)\n1,0.5\n2,1').m.table.values, [[.005], [.01]]);
  assert.deepEqual(cdf('x,A\n1,25%\n2,0.5\n3,100%').m.table.values, [[.25], [.5], [1]]);
});

test('CDF 区分表头里的实验条件和百分比单位', () => {
  for (const header of ['Loss=1%', 'Load 10 %', '模型 ５％', 'Model [95% CI]', 'p99 (5% loss)']) {
    const result = cdf('x,' + header + '\n1,0.2\n2,1');
    assert.deepEqual(result.m.table.values, [[.2], [1]], header);
    assert.match(result.tex, /\(1,0\.2\) \(2,1\)/, header);
    assert.match(result.py.replace(/\s/g, ''), /\[\[0\.2\],\[1\]\]/, header);
  }
  for (const header of ['CDF (%)', '模型（％）', 'A [%]', 'Rate %', 'Rate%', 'Loss=1% (%)']) {
    assert.deepEqual(cdf('x,' + header + '\n1,0.2\n2,1').m.table.values, [[.002], [.01]], header);
  }
});

test('累计概率的拆列、计数比后缀和置信区间不会改变其他数值的单位', () => {
  assert.deepEqual(cdf('x,A,B\n1,0.5,1/2\n2,2/2,1').m.table.values, [[.5, .5], [1, 1]]);
  assert.deepEqual(cdf('x,A\n1,0.25/50%\n2,1/100%').m.table.values, [[.25, .5], [1, 1]]);
  assert.deepEqual(cdf('x,A [95% CI]\n1,"0.5 [0.2,0.8]"\n2,1').m.table.values, [[.5], [1]]);
  assert.deepEqual(cdf('x,A\n1,1\n2,50\n3,100').m.table.values, [[.01], [.5], [1]]);
});

test('按换算后的概率验证单调性和范围，复用表格时保留原始样本', () => {
  for (const csv of ['1,0.8\n2,50%', '1,-5%', '1,101%', '1,120']) {
    assert.throws(() => cdf('x,A\n' + csv), /累计概率/);
  }
  const raw = parseTable('x,A\n1,0.25\n2,50%');
  assert.deepEqual(model(raw, cumulative).table.values, [[.25], [.5]]);
  assert.deepEqual(model(raw, { type: 'cdf' }).series[0].points, [[.25, 0], [.25, .5], [50, 1]]);
  assert.deepEqual(model(raw, { type: 'line' }).table.values, [[.25], [50]]);
});

test('新老索引均按图型匹配四张快捷参考，部分元数据优先覆盖推断', () => {
  for (const f of figures) {
    if (!f.chart_style) continue;
    const style = referenceStyle(f);
    for (const [key, value] of Object.entries(f.chart_style)) assert.equal(style[key], value, f.figure_id + ' · ' + key);
  }
  for (const source of [figures, figures.map(({ chart_style, ...f }) => f)]) {
    for (const type of ['line', 'grouped_bar', 'stacked_bar', 'scatter', 'heatmap', 'cdf']) {
      const list = recommendedFigures(source, type);
      assert.equal(list.length, 4);
      assert.ok(list.every(f => referenceStyle(f).chart_subtype === type));
      assert.equal(new Set(list.map(f => f.figure_id)).size, 4);
      for (const f of [safe, wing, flow, ccsLine, ccsHeat]) {
        if (referenceStyle(f).chart_subtype === type) assert.ok(list.some(x => x.figure_id === f.figure_id));
      }
    }
  }
  assert.equal(referenceStyle({ caption: 'WingFuzz variants' }).frame_style, 'box_light');
  assert.equal(referenceStyle({ tags: ['CDF'] }).chart_subtype, 'cdf');
  assert.equal(referenceStyle({ ...safe, chart_style: { frame_style: 'minimal' } }).frame_style, 'minimal');
  assert.equal(referenceStyle({ caption: 'SafeFetch performance' }).value_labels, 'inside_vertical');
});

test('表 6B 的八个系列保留原五色并在三端使用相同扩展色', () => {
  const { svg, py, tex, m } = fromReference(wing, paper(6, 1, 'grouped_bar'));
  assert.equal(new Set(m.colors).size, 8);
  assert.deepEqual(m.colors.slice(0, 5), referenceSettings(wing).colors);
  for (const color of m.colors) {
    for (const source of [svg, py, tex]) assert.ok(source.includes(color.slice(1)));
  }
});

test('SafeFetch 的黑边、无网格、竖排数值与无框图例', () => {
  const { svg, py, tex, m } = fromReference(safe);
  assert.equal(m.font, 'DejaVu / Matplotlib Sans');
  assert.match(svg, /class="bar"[^>]+stroke="#222222" stroke-width="0.5"/);
  assert.equal((svg.match(/<text [^>]+transform="rotate\(-90 [^>]+fill="(?:#262626|white)"/g) || []).length, 40);
  assert.doesNotMatch(svg, /class="(?:grid-[xy]|legend-box)"/);
  assert.match(py, /edgecolor="#222222", linewidth=0\.5, hatch=None/);
  assert.match(py, /ax\.annotate\(.+rotation=90/);
  assert.match(py, /pt = min\(6\.84, bar_width/);
  assert.match(py, /frameon=False/);
  assert.doesNotMatch(py, /ax\.grid/);
  assert.match(tex, /\\definecolor\{atlasOutline\}\{HTML\}\{222222\}/);
  assert.match(tex, /\\addplot\[draw=atlasOutline, line width=0\.5pt/);
  assert.match(tex, /rotate=90,anchor=east/);
  assert.match(tex, /legend style=\{draw=none/);
  assert.doesNotMatch(tex, /majorgrids/);
});

test('WingFuzz 的浅灰边框、水平实线、扁平柱与细框图例', () => {
  const { svg, py, tex } = fromReference(wing);
  assert.match(svg, /stroke="#CFD4DC" stroke-width="0.75" class="frame"/);
  assert.match(svg, /class="bar"[^>]+stroke="white" stroke-width="0.5"/);
  assert.match(svg, /fill="white" stroke="#D0D5DD" stroke-width="0.6" class="legend-box"/);
  assert.match(svg, /stroke="#E2E6EC" stroke-width="0.5" class="grid-y"/);
  assert.doesNotMatch(svg, /class="(?:grid-x|ticks)"|stroke-dasharray/);
  assert.match(py, /spine\.set_color\("#CFD4DC"\)/);
  assert.match(py, /"axes\.linewidth": 0\.75/);
  assert.match(py, /ax\.grid\(axis="y", linestyle="-", color="#E2E6EC", linewidth=0\.5/);
  assert.match(py, /w = 0\.68 \/ len\(names\)/);
  assert.match(py, /edgecolor="white", linewidth=0\.5, hatch=None/);
  assert.match(py, /facecolor="white", edgecolor="#D0D5DD"/);
  assert.match(py, /legend\.get_frame\(\).set_linewidth\(0\.6\)/);
  assert.match(py, /frameon=True/);
  assert.match(tex, /axis line style=\{draw=atlasFrame,line width=0\.75pt/);
  assert.match(tex, /legend style=\{draw=atlasLegend, rounded corners=1\.6pt, line width=0\.6pt/);
  assert.match(tex, /ymajorgrids, major grid style=\{atlasGrid,solid,line width=0\.5pt/);
  for (const color of ['CFD4DC', 'D0D5DD', 'E2E6EC']) assert.ok(tex.includes(color));
  assert.match(tex, /bar width=0\.17,/);
  assert.match(tex, /\\addplot\[draw=white, line width=0\.5pt, fill=atlas0/);
  assert.doesNotMatch(tex, /xmajorgrids/);
});

test('CCS 2026 图 8 的黑框、双向实线网格、四种折线和顶部图例盒', () => {
  const { svg, py, tex } = fromReference(ccsLine);
  assert.match(svg, /Z"[^>]+stroke="#222222" stroke-width="0.65" class="frame"/);
  for (const axis of ['x', 'y']) assert.ok(svg.includes('class="grid-' + axis + '">'));
  assert.match(svg, /class="legend-box"/);
  const curves = svg.match(/<path [^>]+class="series"[^>]*>/g);
  assert.ok(curves.every(c => c.includes('stroke-width="1.25"')));
  assert.match(svg, /<circle [^>]+stroke="white" stroke-width="0.45"[^>]*r="2"/);
  assert.deepEqual(curves.map(c => c.match(/stroke-dasharray="([^"]+)"/)?.[1]), [undefined, '5 2', '5 2 1 2', '1 2']);
  assert.match(svg, /v2\.5[^"]*"[^>]+class="ticks"/);
  assert.match(py, /side in \["left","bottom","right","top"\]/);
  assert.match(py, /"lines.linewidth": 1\.25, "lines.markersize": 4\.0/);
  assert.match(py, /markeredgecolor="white", markeredgewidth=0\.45/);
  assert.match(py, /"legend.handlelength": 1\.75/);
  assert.match(py, /ax\.grid\(axis="both", linestyle="-"/);
  assert.match(py, /frameon=True/);
  assert.match(py, /linestyles = \["-", "--", "-\.", ":"\]/);
  assert.match(py, /tick_params\(direction="out"/);
  assert.match(tex, /axis lines\*=box/);
  assert.match(tex, /xmajorgrids/);
  assert.match(tex, /ymajorgrids/);
  assert.match(tex, /tick align=outside/);
  assert.match(tex, /legend style=\{draw=atlasLegend/);
  assert.match(tex, /draw=atlasFrame,line width=0\.65pt/);
  assert.match(tex, /line width=1\.25pt, sharp plot.+mark size=2pt, mark options=\{solid,line width=0\.45pt,draw=white/);
  for (const line of ['solid', 'dashed', 'dashdotted', 'dotted']) assert.ok(tex.includes('sharp plot, ' + line));
});

test('图注推断与显式覆盖可组合，朝内刻度、双向虚线、隐藏标记同步导出', () => {
  const { svg, py, tex } = fromReference({
    ...ccsLine, chart_style: { tick_direction: 'in', grid_style: 'dashed', marker_style: 'none' },
  });
  assert.match(svg, /v-2\.5[^"]*"[^>]+class="ticks"/);
  for (const axis of ['x', 'y']) assert.ok(svg.includes('class="grid-' + axis + '" stroke-dasharray="2.4 2"'));
  assert.doesNotMatch(svg, /<(circle|polygon)/);
  assert.match(py, /tick_params\(direction="in"/);
  assert.match(py, /marker="None"/);
  assert.match(py, /ax\.grid\(axis="both", linestyle="--"/);
  assert.match(tex, /tick align=inside/);
  assert.match(tex, /atlasGrid,dashed/);
  assert.match(tex, /mark=none/);
});

test('CCS 2025 极简矩阵、格内原文和连续色标', () => {
  const { svg, py, tex } = fromReference(ccsHeat, paper(2));
  assert.doesNotMatch(svg, /class="(?:frame|ticks|grid-[xy])"/);
  assert.match(svg, />V \/ A<\/text>/);
  assert.match(py, /spine\.set_visible\(side in \[\]\)/);
  assert.match(py, /tick_params\(length=0/);
  assert.match(py, /isinstance\(v, str\) else cmap/);
  assert.match(tex, /axis line style=\{draw=none\}/);
  assert.match(tex, /tick style=\{draw=none\}/);
  assert.match(tex, /node\[midway[^\]]*\] \{V \/ A\}/);
  const continuous = fromReference(ccsHeat, parseTable(presets[3].data));
  assert.match(continuous.svg, /linearGradient/);
  assert.match(continuous.py, /fig\.colorbar\(.+location="right"/);
  assert.match(continuous.tex, /colorbar style=/);
});

test('FlowFusion 纹理、正负堆叠、柱顶数值、空心标记和图内图例', () => {
  const hatched = fromReference(flow);
  assert.match(hatched.svg, /fill="url\(#bar-hatch-0\)"/);
  assert.match(hatched.py, /hatch="\/\/\/"/);
  assert.match(hatched.tex, /pattern=north east lines/);
  const data = parseTable('x,y,z\n1,2,-4\n2,3,5');
  const stack = sources(data, { type: 'stacked_bar', style: { value_labels: 'top', legend_style: 'none' } });
  assert.match(stack.svg, /fill="#262626">-4<\/text>/);
  assert.match(stack.py, /np\.where\(y >= 0, pos, neg\)/);
  assert.match(stack.py, /ax\.annotate/);
  assert.doesNotMatch(stack.py, /ax\.legend\(/);
  assert.match(stack.tex, /stack negative=separate/);
  assert.match(stack.tex, /nodes near coords bar offset=1/);
  for (const type of ['line', 'cdf', 'scatter']) {
    const { svg, py, tex } = sources(data, { type, style: {
      frame_style: 'l_frame', grid_style: 'dashdot', marker_style: 'hollow', legend_pos: 'inside', legend_style: 'boxed',
    } });
    assert.match(svg, /<circle fill="white"/);
    assert.match(svg, /stroke="#262626" stroke-width="0.65" class="frame"/);
    assert.match(svg, /stroke-dasharray="3 1.5 .6 1.5"/);
    assert.match(py, /(?:markerfacecolor|facecolors)="white"/);
    assert.match(py, /loc="upper right"/);
    assert.match(py, /linestyle="-\."/);
    assert.match(tex, /axis lines\*=left/);
    assert.match(tex, /atlasGrid,dashdotted/);
    assert.match(tex, /mark options=\{solid,[^}]*draw=atlas0,fill=white/);
  }
});

test('图例字号随主字号减小 0.9 pt，扁长手柄与柱组宽度按实际几何核验', () => {
  const table = parseTable('任务,基线,方法\n甲,100,60\n乙,40,20');
  for (const size of [7, 9, 12]) {
    const { elements, py, tex, svg } = sources(table, { type: 'grouped_bar', size, style: { legend_style: 'boxed' } });
    const legend = +(size - .9).toFixed(2);
    const text = elements.find(e => e.tag === 'text' && e.textContent === '基线');
    assert.equal(+text.attrs['font-size'], legend);
    const handle = elements[elements.indexOf(text) - 1].attrs;
    assert.equal(+handle.width, +(legend * 1.25).toFixed(4));
    assert.equal(+handle.height, legend * .5);
    const [a, b] = elements.filter(e => e.attrs.class === 'bar').map(e => e.attrs);
    assert.ok(Math.abs(2 * a.width / (b.x - a.x) - .68) < .0001);
    assert.ok(py.includes(`"legend.fontsize": ${legend}, "legend.handlelength": 1.25, "legend.handleheight": 0.50`));
    assert.ok(tex.includes(`rectangle (${+(legend * 1.25).toFixed(3)}pt,${+(legend / 4).toFixed(3)}pt)`));
    for (const s of [svg, py, tex]) {
      const fonts = ['DengXian', 'Noto Sans CJK SC', 'PingFang SC', 'Microsoft YaHei', 'SimHei'];
      for (const [i, name] of fonts.entries()) {
        assert.ok(s.includes(name) && (!i || s.indexOf(name) > s.indexOf(fonts[i - 1])));
      }
      assert.doesNotMatch(s, /font-weight="bold"|fontweight="bold"|\\bfseries/);
      assert.ok(s.includes('262626'));
    }
  }
});

test('竖标对齐长柱内沿，短柱和零值按正负方向外置，堆叠短段错开', () => {
  const table = parseTable('组,实验\n甲,100\n乙,0.01\n丙,0\n丁,-60\n戊,-0.02');
  const style = { value_labels: 'inside_vertical', frame_style: 'box_dark', legend_style: 'none' };
  const { elements, tex, py } = sources(table, { type: 'grouped_bar', style });
  const bars = elements.filter(e => e.attrs.class === 'bar').map(e => e.attrs);
  const labels = elements.filter(e => e.attrs.transform?.startsWith('rotate(-90 '));
  const frame = elements.find(e => e.attrs.class === 'frame').attrs.d.match(/M\S+ (\S+?)V(\S+?)H/);
  assert.equal(labels.length, 5);
  for (const [i, { attrs, textContent }] of labels.entries()) {
    const v = table.values[i][0];
    const inside = Math.abs(v) >= 60;
    const down = (v >= 0) === inside;
    assert.equal(+attrs['font-size'], 6.84);
    assert.equal(attrs['text-anchor'], down ? 'end' : 'start');
    assert.equal(attrs.textLength, undefined);
    const end = +bars[i].y + (v < 0 ? +bars[i].height : 0);
    assert.ok(Math.abs(attrs.y - end - (down ? 2 : -2)) < .001);
    const far = +attrs.y + (down ? 1 : -1) * textContent.length * .55 * 6.84;
    assert.ok(far > +frame[1] && far < +frame[2]);
    assert.ok(tex.includes(`rotate=90,anchor=${down ? 'east' : 'west'},inner sep=2pt`));
  }
  assert.match(py, /length = label\.get_window_extent\(\).height/);
  assert.doesNotMatch(tex, /\\barlen/);
  const stack = sources(parseTable('组,甲,乙,丙\n一,100,0.01,0.02'), { type: 'stacked_bar', style });
  const outside = stack.elements.filter(e => e.attrs['text-anchor'] === 'start' && e.attrs.transform);
  assert.equal(outside.length, 2);
  assert.notEqual(outside[0].attrs.x, outside[1].attrs.x);
  assert.match(stack.tex, /reverse stacked plots=false/);
});

test('离散红阶、数值明度和格间白线独立于坐标网格，常数色标只有一个刻度', () => {
  const options = { type: 'heatmap' };
  const { m, svg, tex, py } = sources(parseTable('组,前,后\n甲,A,B\n乙,C,D'), options);
  const cells = m.heat.cells.flat();
  assert.deepEqual(cells.map(c => c.ink).filter((v, i, a) => a.indexOf(v) === i), ['white', '#262626']);
  for (const { fill } of cells) {
    const [r, g, b] = fill.slice(1).match(/../g).map(v => parseInt(v, 16));
    assert.ok(r > g && r > b && r - Math.min(g, b) < 80);
    assert.ok(svg.includes(fill) && py.includes(fill) && tex.includes(`red,${r};green,${g};blue,${b}`));
  }
  assert.equal((svg.match(/stroke="white" stroke-width="0\.7"/g) || []).length, 2);
  assert.equal((tex.match(/\\draw\[white,line width=0\.7pt\]/g) || []).length, 2);
  assert.equal((py.match(/colors="white", linewidth=0\.7/g) || []).length, 2);
  const mixed = sources(parseTable('组,判定,得分\n甲,A/A,50\n乙,R/A,100'), options);
  assert.notEqual(mixed.m.heat.cells[0][0].fill, mixed.m.heat.cells[1][1].fill);
  const constant = sources(parseTable('组,前,后\n甲,35,35\n乙,35,35'), options);
  assert.match(constant.svg, /width="4"[^>]*fill="url\(#intensity\)"/);
  assert.match(constant.py, /ticks=\[low\] if low == high/);
  assert.match(constant.tex, /width=4pt/);
  assert.match(constant.tex, /ytick=\{35\}/);
});

test('执行导出的 Matplotlib 脚本并核对 PDF 矢量文字和 PNG 的 600 DPI 元数据', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'secfig-studio-'));
  const table = parseTable(presets[2].data);
  const source = fromReference(safe, table).py;
  const script = path.join(dir, 'secchart.py');
  fs.writeFileSync(script, source);
  try {
    const run = spawnSync('uv', ['run', '--with', 'matplotlib', '--with', 'numpy', 'python', script], {
      cwd: dir, encoding: 'utf8', env: { ...process.env, MPLBACKEND: 'Agg', PYTHONUTF8: '1' },
      timeout: 180000, windowsHide: true,
    });
    assert.ifError(run.error);
    assert.equal(run.status, 0, run.stderr);
    for (const [file, magic] of [['secchart.pdf', '%PDF-'], ['secchart.png', '\x89PNG']]) {
      const bytes = fs.readFileSync(path.join(dir, file));
      assert.ok(bytes.length > 1000);
      assert.equal(bytes.toString('latin1', 0, magic.length), magic);
      if (file.endsWith('.pdf')) {
        assert.match(bytes.toString('latin1'), /\/FontFile2\b/);
        assert.doesNotMatch(bytes.toString('latin1'), /\/Subtype\s*\/Image\b/);
      } else {
        const pos = bytes.indexOf('pHYs');
        assert.ok(pos > 0);
        assert.equal(bytes[pos + 12], 1);
        for (const offset of [4, 8]) assert.equal(Math.round(bytes.readUInt32BE(pos + offset) * .0254), 600);
      }
    }
  } finally {
    for (const file of ['secchart.py', 'secchart.pdf', 'secchart.png']) {
      const target = path.join(dir, file);
      if (fs.existsSync(target)) fs.unlinkSync(target);
    }
    fs.rmdirSync(dir);
  }
});
