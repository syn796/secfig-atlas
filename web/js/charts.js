import { bindImageFallback, initAssetLoader, renderAssetSource } from './asset_loader.js';
import { initRankingNav } from './likes.js';

// 实验表格解析
function readDelimited(text, separator) {
  // 引号内的分隔符、换行和成对双引号均属于当前单元格。
  const rows = [];
  let row = [], field = '', quoted = false;
  for (let i = 0; i <= text.length; i++) {
    const char = text[i] ?? '\n';
    if (quoted) {
      if (char !== '"') field += char;
      else if (text[i + 1] === '"') { field += '"'; i++; }
      else {
        quoted = false;
        while (text[i + 1] === ' ') i++;
        if (i + 1 < text.length && text[i + 1] !== separator && text[i + 1] !== '\n') {
          throw new Error(t('结束引号后应为分隔符或换行。', 'Expected a delimiter or newline after the closing quote.'));
        }
      }
    } else if (char === '"' && !field.trim()) {
      quoted = true;
    } else if (char === separator || char === '\n') {
      row.push(field.trim());
      field = '';
      if (char !== separator) {
        if (row.length > 1 || row[0]) rows.push(row);
        row = [];
      }
    } else field += char;
  }
  if (quoted) throw new Error(t('单元格缺少结束引号。', 'Unclosed quotation mark in a cell.'));
  return rows;
}

function stripTexComments(text) {
  // 兼容从 PDF 复制的未转义百分号，同时去掉行末注释和整段注释掉的表格。
  return text.replace(/\\\\|\\%|\d%(?=[ \t]*$)|%(?![ \t]*(?:[}&)$]|\\\\|--|CI\b))[^\r\n]*/gm,
    token => token[0] === '%' ? '' : token);
}

function tabularBlocks(text) {
  const blocks = [];
  const source = stripTexComments(text);
  for (const match of source.matchAll(/\\begin\s*\{(tabular\*?)\}([\s\S]*?)(?:\\end\s*\{\1\}|$)/g)) {
    // tabular* 比 tabular 多一个宽度参数。列规格内允许嵌套的 @{} 和 \extracolsep{}。
    let body = match[2].trimStart();
    for (let n = match[1] === 'tabular*' ? 2 : 1; n; n--) {
      body = body.replace(/^\[[^\]]*\]\s*/, '');
      if (!body.startsWith('{')) break;
      let depth = 1, i = 1;
      for (; depth && i < body.length; i++) {
        if (body[i] === '\\') i++;
        else if (body[i] === '{') depth++;
        else if (body[i] === '}') depth--;
      }
      body = body.slice(i).trimStart();
    }
    blocks.push(body);
  }
  return blocks;
}

function texCell(cell) {
  return cell
    .replace(/\\(?:shortstack|makecell)\*?(?:\s*\[[^\]]*\])?/g, '')
    .replace(/\\(?:multicolumn|multirow)\{[^}]*\}\{[^}]*\}|\\(?:cellcolor|textcolor|color)\{[^}]*\}/g, '')
    .replace(/\\(?:text\w*|math\w*|bfseries|bf|emph|underline|num|ensuremath)\b/g, '')
    .replace(/\\(?:to|rightarrow)\b/g, '→')
    .replace(/\\([%&_#])/g, '$1')
    .replace(/\\(?:[,!; ()]|quad\b)|[{}$]/g, '')
    .replace(/\s*\\times\s*10\^/g, 'e')
    .replace(/[\s~]+/g, ' ').trim();
}

function tabularRows(body) {
  body = body.replace(/\\(?:cline|cmidrule)(?:\([^)]*\))?\{[^}]*\}/g, '')
    .replace(/\\(?:toprule|midrule|bottomrule|hline|addlinespace)\b(?:\[[^\]]*\])?/g, '');
  const rows = [];
  let row = [], cell = '', depth = 0, start = 0;
  const endRow = () => {
    row.push(texCell(cell));
    if (row.length > 1 || row[0]) rows.push(row);
    row = [];
    cell = '';
  };
  // 只有最外层的 & 和 \\ 是分隔符。短栈中的换行折叠为空格，转义符号按原文保留。
  for (const match of body.matchAll(/\\\\\*?(?:\[[^\]]*\])?|\\tabularnewline\b|\\[{}&]|[{}&]/g)) {
    cell += body.slice(start, match.index);
    const token = match[0];
    start = match.index + token.length;
    if (token === '{') depth++;
    if (token === '}') depth--;
    if (token.startsWith('\\\\') || token.startsWith('\\tabularnewline')) {
      if (depth) cell += ' ';
      else endRow();
    } else if (token === '&' && !depth) {
      row.push(texCell(cell));
      cell = '';
    } else cell += token;
  }
  if (depth) throw new Error(t('表格中的花括号不成对。', 'Unbalanced braces in the table.'));
  cell += body.slice(start);
  endRow();
  return rows;
}

function readTabular(text, index = 0, blocks = tabularBlocks(text)) {
  if (!Number.isInteger(index) || index < 0 || index >= (blocks.length || 1)) {
    throw new Error(t('所选子表不存在。', 'The selected subtable does not exist.'));
  }
  return tabularRows(blocks.length ? blocks[index] : stripTexComments(text));
}

function numericCell(cell) {
  const raw = cell.replace(/\\?[%％]$/, '').trim().replace(/^−/, '-');
  if (!/^[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(raw)) return NaN;
  return Number(raw.replaceAll(',', ''));
}

function measurement(cell, header) {
  const raw = cell.replace(/\\?[%％]/g, '%');
  const scalar = numericCell(raw);
  if (Number.isFinite(scalar)) return { numbers: [scalar], percent: raw.endsWith('%') };

  // 括号内为作者报告的百分比，保留其舍入结果；方括号内的置信区间不作为另一组测量值。
  const reported = raw.match(/^[\d,]+\s*\/\s*[\d,]+\s*[(（]\s*([^()]+%)\s*[)）]$/);
  if (reported && Number.isFinite(numericCell(reported[1]))) {
    return { numbers: [numericCell(reported[1])], percent: true, fraction: true };
  }
  const estimate = raw.match(/^(.+?)\s*\[([^\]]+),\s*([^\]]+)\]$/);
  if (estimate && estimate.slice(1).every(s => Number.isFinite(numericCell(s)))) {
    return { numbers: [numericCell(estimate[1])], percent: estimate[1].endsWith('%'), estimate: true };
  }
  const bounds = raw.split(/\s*(?:--|–|—|至)\s*/);
  const range = bounds.map(numericCell);
  if (range.length === 2 && range.every(Number.isFinite)) {
    return { numbers: range, range: true, percentParts: bounds.map(s => s.endsWith('%')) };
  }
  const tokens = raw.split(/\s*\/\s*/);
  const parts = tokens.map(numericCell);
  if (parts.length > 1 && parts.every(Number.isFinite)) {
    // 整数计数比按百分点换算。百分位对和有序多元组逐项拆列，不把时延当分子分母。
    if (parts.length === 2 && !/P50\s*\/\s*P95/i.test(header) && /^[\d,]+\s*\/\s*[\d,]+$/.test(raw)) {
      const percent = parts[0] / parts[1] * 100;
      if (!Number.isFinite(percent)) throw new Error(t('分母不能为零。', 'The denominator cannot be zero.'));
      return { numbers: [percent], percent: true, fraction: true };
    }
    return { numbers: parts, percentParts: tokens.map(s => s.endsWith('%')) };
  }
  return { text: cell };
}

function groupLabels(rows, headers) {
  if (!rows[0][0]) throw new Error(t('首行缺少标签。', 'The first row needs a label.'));
  const merged = rows.filter(row => !row[0]);
  if (!merged.length) return 0;
  // 只有各组延续行中都留空的前缀才按合并列处理。至少留出一列作为观测值。
  let key = 1;
  while (key < headers.length - 2 && merged.every(row => !row[key])) key++;
  rows.forEach((row, i) => {
    if (!row[0]) for (let j = 0; j < key; j++) row[j] = rows[i - 1][j];
    if (!row[key]) throw new Error(t('分组行需要次级标签或数值。', 'A grouped row needs a sublabel or a value.'));
  });
  if (key >= headers.length - 1) return 0;
  const unit = headers[key].match(/\((ms|s|min|h|μs|ns)\)$/i)?.[1];
  rows.forEach(row => {
    row[0] += ' · ' + row[key] + (unit && Number.isFinite(numericCell(row[key])) ? ' ' + unit : '');
  });
  return key;
}

// 表头里的 Loss=1% 或 95% CI 描述实验条件。只把明确的单位标记用于整列换算。
function hasPercentUnit(name) {
  const header = name.normalize('NFKC').trim();
  return /\(\s*%\s*\)|\[\s*%\s*\]/.test(header) ||
    (header.endsWith('%') && !/\d\s*%$/.test(header));
}

function parseTable(text, { index = 0, type = 'heatmap' } = {}) {
  text = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').replace(/^(?:[ \t]*\n)+/, '');
  const first = text.split('\n', 1)[0];
  const blocks = tabularBlocks(text);
  let format, rows;
  if (blocks.length || /\\toprule/.test(text) || (first.includes('&') && first.includes('\\\\'))) {
    format = 'LaTeX';
    rows = readTabular(text, index, blocks);
  } else if (/^\s*\|/.test(first) || (first.includes('|') && /\n[ \t]*:?-+:?[ \t]*\|/.test(text))) {
    format = 'Markdown';
    rows = text.trim().split('\n').filter(line => line.trim()).map(line =>
      line.trim().replace(/^\||(?<!\\)\|$/g, '').split(/(?<!\\)\|/).map(cell =>
        cell.trim().replace(/\\\|/g, '|').replace(/^(\*{1,2}|__|\x60)(.+)\1$/, '$2').trim()));
    if (rows[1]?.every(cell => /^:?-+:?$/.test(cell))) rows.splice(1, 1);
  } else {
    format = first.includes('\t') ? 'TSV' : 'CSV';
    rows = readDelimited(text, format === 'TSV' ? '\t' : ',');
  }
  const headers = rows.shift();
  if (!rows.length || headers.length < 2) {
    throw new Error(t('请提供表头、首列标签和至少一行数值。', 'Include a header, row labels and at least one row of values.'));
  }
  if (headers.slice(1).some(name => !name)) {
    throw new Error(t('请为每个数值列填写表头。', 'Provide a header for each numeric column.'));
  }
  rows.forEach((row, i) => {
    if (row.length !== headers.length) {
      throw new Error(t('第 ' + (i + 2) + ' 行的列数应为 ' + headers.length + ' 列。',
        'Row ' + (i + 2) + ' must have ' + headers.length + ' columns.'));
    }
  });

  const key = groupLabels(rows, headers);
  const warnings = [];
  const records = rows.map((row, i) => ({
    label: row[0], line: i + 2,
    cells: row.map((cell, j) => j && j !== key ? measurement(cell, headers[j]) : null),
  }));
  // 区间合计不是单个观测值，避免将上下界的均值冒充合计。常规区间列则拆出上下界。
  const data = records.filter(r => !(/^(合计|总计|total|overall)$/i.test(r.label) && r.cells.some(c => c?.range)));
  if (!data.length) data.push(...records);
  else if (data.length < records.length) {
    warnings.push(t('已跳过含区间的合计行', 'Skipped totals containing ranges'));
  }
  const discrete = !data.some(r => r.cells.some(c => c?.numbers));
  if (discrete && type !== 'heatmap') {
    throw new Error(t('这是一张分类矩阵，请切换至热力图显示原标签。', 'Switch to Heatmap to display categorical labels.'));
  }

  let ignoredColumns = 0, hiddenCategories = false, estimates = false, mixedRange = false;
  const percentUnits = [];
  const names = [headers[0]];
  const values = data.map(() => []);
  for (let j = 1; j < headers.length; j++) {
    if (j === key) continue;
    const cells = data.map(r => r.cells[j]);
    const header = headers[j];
    if (cells.every(c => c.text)) {
      const category = discrete || cells.every(c => /^[^\s/]+\s*\/\s*[^\s/]+$/.test(c.text));
      if (!category || type !== 'heatmap') {
        ignoredColumns++;
        hiddenCategories ||= category;
      } else {
        names.push(header);
        cells.forEach((c, i) => values[i].push(c.text));
      }
      continue;
    }

    if (cells.some(c => c.range)) {
      for (const cell of cells) {
        if (cell.numbers?.length !== 1) continue;
        cell.numbers = [cell.numbers[0], cell.numbers[0]];
        cell.range = true;
        mixedRange = true;
      }
    }
    const first = cells[0];
    const bad = cells.findIndex(c => !c.numbers || c.numbers.length !== first.numbers.length || c.range !== first.range);
    if (bad >= 0) {
      const line = data[bad].line;
      throw new Error(t('第 ' + line + ' 行的「' + header + '」需要相同格式的数值。',
        'Row ' + line + ', “' + header + '” needs a number in the same format.'));
    }
    const count = first.numbers.length;
    let name = header;
    if (cells.some(c => c.estimate)) {
      estimates = true;
      name = name.replace(/\s*\[[^\]]*(?:CI|置信区间)[^\]]*\]/i, '');
    }
    // 记录原始单位。计数比自动补上的显示后缀不改变同列其他数值的含义。
    const percentHeader = hasPercentUnit(name);
    for (let k = 0; k < count; k++) {
      const marked = cells.map(c => c.percentParts?.[k] ?? c.percent);
      percentUnits[names.length - 1 + k] = { percentHeader, marked };
    }
    if (cells.some(c => c.fraction) && !percentHeader) name += ' (%)';
    if (count === 1) names.push(name);
    else {
      const base = name.replace(/\s*\(?P50\s*\/\s*P95\)?/i, '').trim();
      const suffixes = first.range ? [t('下界', 'low'), t('上界', 'high')] :
        count === 2 ? ['P50', 'P95'] : first.numbers.map((_, i) => i + 1);
      names.push(...suffixes.map(s => base ? base + ' (' + s + ')' : s));
    }
    cells.forEach((c, i) => values[i].push(...c.numbers));
  }
  if (hiddenCategories) warnings.push(t('切换至热力图可查看分类列', 'Switch to Heatmap to see categorical columns'));
  if (estimates) warnings.push(t('置信区间仅取点估计', 'Used point estimates without confidence intervals'));
  if (mixedRange) warnings.push(t('区间列中的单值同时用作上下界', 'Single values in range columns serve as both bounds'));
  return {
    format, headers: names, labels: data.map(r => r.label), values, percentUnits,
    ignoredColumns, warnings, discrete, subtableCount: blocks.length || 1,
  };
}

// 图表数据与样式
const doc = globalThis.document;
const $ = selector => doc?.querySelector(selector);
const root = doc?.documentElement;
const editor = $('#data-input');
let lang = 'zh';
try { if (localStorage.getItem('secfig.lang') === 'en') lang = 'en'; } catch {}
const t = (zh, en) => lang === 'zh' ? zh : en;
const defaultColors = ['#2364D9', '#E97A30', '#109984', '#8558C9', '#CF4769'];
// 物理尺寸统一用排版点，图例柄和间距以图例字号为单位。
const ink = '#262626', outline = '#222222', gridColor = '#E2E6EC', legendEdge = '#D0D5DD';
const frames = {
  box_dark: { color: outline, width: .65 },
  box_light: { color: '#CFD4DC', width: .75 },
  l_frame: { color: ink, width: .65 },
  minimal: { color: ink, width: 0 },
};
const cjkFonts = ['DengXian', 'Noto Sans CJK SC', 'PingFang SC', 'Microsoft YaHei', 'SimHei'];
const groupWidth = .68, labelPad = 2, cellRule = .7, scaleWidth = 4;
const heatStart = '#F7F8FA', heatEnd = '#426B99';
const rounded = n => +n.toFixed(3);

function legendMetrics(type, size) {
  const swatch = type.endsWith('_bar') || type === 'heatmap';
  return {
    size: rounded(size - .9), handle: swatch ? 1.25 : 1.75, height: .5,
    textPad: .42, columnGap: 1.05, rowGap: .35, borderPad: .36,
  };
}
const defaultFont = 'Helvetica / Arial';
const families = {
  [defaultFont]: ['Helvetica', 'Arial', 'Liberation Sans', 'DejaVu Sans'],
  'Times / Nimbus Roman': ['Times New Roman', 'Nimbus Roman', 'Liberation Serif', 'DejaVu Serif'],
  'DejaVu / Matplotlib Sans': ['DejaVu Sans', 'Arial'],
  'Computer Modern (LaTeX)': ['Latin Modern Roman', 'CMU Serif', 'Times New Roman', 'DejaVu Serif'],
  'Calibri / Segoe UI': ['Calibri', 'Segoe UI', 'Arial', 'DejaVu Sans'],
  'Linux Libertine / Biolinum': ['Linux Libertine O', 'Linux Biolinum O', 'Times New Roman', 'DejaVu Serif'],
  'Liberation / Noto Sans': ['Liberation Sans', 'Noto Sans', 'Arial', 'DejaVu Sans'],
  'Monospace / Code': ['DejaVu Sans Mono', 'Consolas', 'Courier New'],
  'Math / Symbol': ['Cambria Math', 'STIX Two Math', 'Times New Roman', 'DejaVu Serif'],
};
let type = 'line';
let width = 3.35;
let colors = [...defaultColors];
let engine = 'python';
let selectedFigure;
let current;

// 控件和三种导出共用同一份样式。只接受契约枚举，缺项从图型默认值补齐。
const chartTypes = ['line', 'grouped_bar', 'stacked_bar', 'cdf', 'heatmap', 'scatter'];
const styleValues = {
  chart_subtype: [...chartTypes, 'box_violin', 'mixed'],
  panel_layout: ['single', 'multi_horizontal', 'multi_grid'],
  frame_style: ['l_frame', 'box_dark', 'box_light', 'minimal'],
  grid_mode: ['y_only', 'both', 'none'],
  grid_style: ['dashed', 'solid', 'dashdot', 'none'],
  tick_direction: ['out', 'in', 'none'],
  legend_style: ['frameless', 'boxed', 'none'],
  legend_pos: ['top', 'inside', 'right', 'bottom'],
  bar_edge: ['clean_flat', 'black_outline', 'hatched'],
  line_style_mix: ['solid', 'mixed'],
  marker_style: ['filled', 'hollow', 'none'],
  value_labels: ['none', 'inside_vertical', 'top', 'cell'],
  subcaption_pos: ['none', 'bottom', 'top'],
};
function normalizeStyle(kind, ...sources) {
  const style = Object.fromEntries(Object.entries(styleValues).map(([k, values]) => [k, values[0]]));
  if (kind === 'heatmap') Object.assign(style, {
    frame_style: 'minimal', grid_mode: 'none', grid_style: 'none', tick_direction: 'none',
    value_labels: 'cell', legend_pos: 'right',
  });
  if (kind === 'cdf') style.marker_style = 'none';
  for (const source of sources) {
    if (!source) continue;
    for (const [key, allowed] of Object.entries(styleValues)) {
      if (allowed.includes(source[key])) style[key] = source[key];
    }
    if (source.grid_mode === 'none' || source.grid_style === 'none') style.grid_style = style.grid_mode = 'none';
    else if (source.grid_mode && style.grid_style === 'none') style.grid_style = 'dashed';
    else if (source.grid_style && style.grid_mode === 'none') style.grid_mode = 'y_only';
  }
  style.chart_subtype = kind;
  return style;
}

// 超出五色色板时，从原色派生深浅变体，避免多列实验在图例中重色。
function paletteColor(colors, i) {
  const base = colors[i % colors.length];
  const cycle = Math.floor(i / colors.length);
  if (!cycle) return base;
  const target = cycle % 2 ? 255 : 0;
  const amount = 1 - .63 ** Math.ceil(cycle / 2);
  return '#' + rgb(base).map(v => Math.round(v + (target - v) * amount).toString(16).padStart(2, '0')).join('');
}

// 在线性光空间比较深灰与白字的对比度，避免中间色阶上的文字发虚。
function contrastInk(fill) {
  const light = rgb(fill).map(v => v <= 10 ? v / 3294.6 : ((v / 255 + .055) / 1.055) ** 2.4);
  const luminance = .2126 * light[0] + .7152 * light[1] + .0722 * light[2];
  return luminance < .22 ? 'white' : ink;
}

// 默认分类色按实际类别数均匀取样。参考图和手调色板仍可逐色覆盖。
function heatPalette(values) {
  const categories = new Set(values.flat().filter(v => typeof v === 'string').map(categoryKey));
  if (!categories.size) return [heatEnd, ...defaultColors.slice(1)];
  const count = Math.max(2, categories.size);
  return Array.from({ length: count }, (_, i) => heatColor(i, 0, count - 1, '#F9EDE9', '#813C44'));
}

const categoryKey = value => value.replace(/\s*\/\s*/g, '/');

// 数值用连续色阶，裁决按首次出现顺序分色，避免把类别序号当作测量值。
function heatMatrix(values, colors, showValues) {
  const all = values.flat(), numbers = all.filter(Number.isFinite);
  // 混合表中的数字用独立的蓝阶，以免最高分被误读成第一种裁决。
  const numericColor = numbers.length === all.length ? colors[0] : heatEnd;
  const [min, max] = numbers.length ? extent(numbers) : [null, null];
  const categories = new Map();
  const cells = values.map(row => row.map(value => {
    const numeric = Number.isFinite(value);
    const key = numeric ? '' : categoryKey(value);
    if (!numeric && !categories.has(key)) {
      categories.set(key, { name: value, color: paletteColor(colors, categories.size) });
    }
    const fill = numeric ? heatColor(value, min, max, numericColor) : categories.get(key).color;
    const label = showValues ? (numeric ? formatNumber(value) : value) : '';
    return { fill, ink: contrastInk(fill), label };
  }));
  return { min, max, cells, numericColor, categories: [...categories.values()] };
}

function extent(numbers) {
  let min = Infinity, max = -Infinity;
  for (const n of numbers) { min = Math.min(min, n); max = Math.max(max, n); }
  return [min, max];
}

const textSpan = (str, size) => Array.from(str).reduce((n, ch) => n + (ch.charCodeAt(0) > 255 ? 1 : .55), 0) * size;

// 三端按相同的图例列宽换行，中文按全角估算。各列取本列最宽项，避免长短名称混排时溢出。
function chartLayout(width, size, legend, keys, labels, metrics) {
  const page = width * 72;
  const widths = keys.map(({ name }) => textSpan(name, metrics.size) +
    (metrics.handle + metrics.textPad + metrics.columnGap) * metrics.size);
  const available = legend === 'inside' ? page * .58 : page - 16;
  let columns = legend === 'right' ? 1 : Math.min(widths.length, Math.floor(available / (3 * size)));
  for (; columns > 1; columns--) {
    const slots = Array(columns).fill(0);
    widths.forEach((w, i) => { slots[i % columns] = Math.max(slots[i % columns], w); });
    if (slots.reduce((a, b) => a + b, 0) <= available) break;
  }
  const sideWidth = legend === 'right' ? Math.min(page * .35, widths.reduce((a, b) => Math.max(a, b), 4.5 * size)) : 0;
  const plotWidth = Math.max(60, page - 48 - sideWidth);
  const rotate = labels.some(s => (textSpan(s, size * .9) + 2) * labels.length > plotWidth);
  return { columns: columns || 1, rotate, plotWidth };
}

// 在绘制前只换算一次。显式百分号只作用于该值，表头单位或 0–100 数值只影响所在列。
function cumulativeTable(table) {
  const warnings = [...(table.warnings ?? [])];
  const values = table.values.map(() => []);
  table.headers.slice(1).forEach((name, j) => {
    const { percentHeader = false, marked = [] } = table.percentUnits?.[j] ?? {};
    const bare = table.values.filter((_, i) => !marked[i]).map(row => row[j]);
    const percentScale = percentHeader || bare.some(y => y > 1);
    if (!percentHeader && bare.some(y => y > 0 && y <= 1) && (marked.some(Boolean) || percentScale)) {
      const unit = percentScale ? '0–100' : '0–1';
      warnings.push(t(name + ' 未标 % 的值按 ' + unit + ' 处理', name + ': unmarked values use ' + unit));
    }
    table.values.forEach((row, i) => {
      const y = percentScale || marked[i] ? row[j] / 100 : row[j];
      if (!Number.isFinite(y) || y < 0 || y > 1 || (i && y < values[i - 1][j])) {
        throw new Error(t('「' + name + '」累计概率须单调不减且在 0–1 内，请检查百分号和单位。',
          name + ': cumulative probabilities must be nondecreasing in [0, 1]. Check percent signs and units.'));
      }
      values[i].push(y);
    });
  });
  return { ...table, values, warnings };
}

function model(table, {
  type = 'line', width = 3.35, colors = defaultColors, font = defaultFont, size = 9,
  cdfMode = 'samples', title = '', xLabel = '', yLabel = '', style: overrides,
} = {}) {
  const cumulative = type === 'cdf' && cdfMode === 'cumulative';
  if (cumulative) table = cumulativeTable(table);
  const { headers, labels, values } = table;
  font ||= defaultFont;
  const style = normalizeStyle(type, overrides);
  if (type === 'heatmap' && colors.every((c, i) => c === defaultColors[i])) colors = heatPalette(values);
  const heat = type === 'heatmap' ? heatMatrix(values, colors, style.value_labels === 'cell') : null;
  if (!heat && headers.length - 1 > colors.length) {
    colors = Array.from({ length: headers.length - 1 }, (_, i) => paletteColor(colors, i));
  }
  const rawX = labels.map(numericCell);
  const categorical = type !== 'cdf' && (type.endsWith('_bar') || type === 'heatmap' || !rawX.every(Number.isFinite));
  const xValues = categorical ? labels.map((_, i) => i) : rawX;
  if (cumulative && (!rawX.every(Number.isFinite) || rawX.some((x, i) => i && x < rawX[i - 1]))) {
    throw new Error(t('累计概率表的首列应为递增的数值横轴。', 'Cumulative data needs a nondecreasing numeric first column.'));
  }
  const series = headers.slice(1).map((name, j) => {
    const ys = values.map(row => row[j]);
    if (type === 'cdf' && !cumulative) {
      // 各列是独立样本。经验分布在观测值处向上跳跃，重复值共用同一横坐标。
      ys.sort((a, b) => a - b);
      return { name, points: [[ys[0], 0], ...ys.map((y, i) => [y, (i + 1) / ys.length])] };
    }
    return { name, points: heat ? [] : ys.map((y, i) => [xValues[i], y]) };
  });
  const legend = style.legend_style === 'none' ? 'none' : style.legend_pos;
  const metrics = legendMetrics(type, size);
  const layout = chartLayout(width, size, legend, heat ? heat.categories : series, heat ? headers.slice(1) : categorical ? labels : [], metrics);
  return {
    table, series, type, categorical, xValues, cdfMode, colors, font, fonts: families[font] || [font], size,
    width, height: width === 7 ? 3.3 : 2.25,
    title, xLabel, yLabel, heat, style, grid: style.grid_style, legend, layout, metrics,
  };
}

function formatNumber(value) {
  return String(+value.toPrecision(5));
}

function rgb(hex) {
  return hex.slice(1).match(/../g).map(x => parseInt(x, 16));
}

function heatColor(value, min, max, base, from = heatStart) {
  const f = max === min ? 0 : (value - min) / (max - min);
  const start = rgb(from);
  return '#' + rgb(base).map((v, i) => Math.round(start[i] + (v - start[i]) * f)
    .toString(16).padStart(2, '0')).join('').toUpperCase();
}

// 刻度取整到便于阅读的间距，常数列也留出绘图范围。
function numericScale([low, high], count, pad = true) {
  if (low === high) {
    const gap = Math.abs(low) * .1 || 1;
    low -= gap;
    high += gap;
  }
  const spacing = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(spacing));
  const step = [1, 2, 2.5, 4, 5, 10].find(v => v >= spacing / power - 1e-9) * power;
  if (!Number.isFinite(step) || step <= 0) throw new Error(t('数值范围过大或过小，请调整单位。', 'Rescale the values before plotting.'));
  const margin = (high - low) * (pad ? .04 : 0);
  if (low !== 0) low -= margin;
  if (high !== 0) high += margin;
  if (pad && low > 0 && low < step * .5) low = 0;
  if (pad && high < 0 && high > -step * .5) high = 0;
  // 同一轴共用精度，保留间距的两位有效数字（包括 2.5 倍的刻度）。
  const magnitude = Math.max(Math.abs(low), Math.abs(high));
  const digits = Math.min(17, Math.max(5, 2 + Math.floor(Math.log10(magnitude)) - Math.floor(Math.log10(step))));
  const format = value => String(+value.toPrecision(digits));
  const ticks = [];
  const start = Math.ceil(low / step - 1e-9);
  for (let i = 0; i <= count + 2; i++) {
    const n = +format((start + i) * step);
    if (n > high + step * 1e-8) break;
    if (n !== ticks.at(-1)) ticks.push(n);
  }
  return { low, high, ticks, format };
}

function barRange(values, stacked) {
  return extent(stacked ? values.flatMap(row => [
    row.reduce((s, v) => s + Math.min(0, v), 0), row.reduce((s, v) => s + Math.max(0, v), 0),
  ]) : [0, ...values.flat()]);
}

// 按成图的物理尺寸排竖标。短柱保持字号，堆叠中的短段并排移至同侧总柱的外沿。
function verticalLabels(m, plotWidth, plotHeight, measureText) {
  const { values } = m.table;
  const stacked = m.type === 'stacked_bar';
  const width = groupWidth / (stacked ? 1 : m.series.length);
  const barPt = width * plotWidth / values.length;
  const pt = Math.min(m.size * .76, barPt * .88);
  const [lo, max] = barRange(values, stacked);
  const hi = max === lo ? 1 : max;
  const span = hi - lo;
  const labels = [];
  values.forEach((row, j) => {
    const totals = [0, 0], outside = [0, 0];
    row.forEach((v, i) => {
      const side = v < 0 ? 0 : 1;
      const x = stacked ? j : j + (i - (row.length - 1) / 2) * width;
      const end = stacked ? (totals[side] += v) : v;
      const text = formatNumber(v);
      const length = measureText(text, pt);
      labels.push({ x, end, text, side, length, v, i, totals, outside });
    });
  });
  // 只在外置标注将撞到轴框时扩大对应一侧的范围。换算后重新检查临界高度的柱段。
  const margins = [lo < 0 ? .04 * plotHeight : 0, hi > 0 ? .04 * plotHeight : 0];
  let unit, changed;
  do {
    changed = false;
    unit = (plotHeight - margins[0] - margins[1]) / span;
    for (const item of labels) {
      const { length, side, end, v, totals } = item;
      item.inside = Math.abs(v) * unit >= length + 2 * labelPad;
      item.y = item.inside || !stacked ? end : totals[side];
      if (item.inside) continue;
      const room = (side ? hi - item.y : item.y - lo) * unit + margins[side];
      const need = Math.min(length + 2 * labelPad, .42 * plotHeight);
      if (room + .001 < need) {
        margins[side] = need;
        changed = true;
      }
    }
  } while (changed);
  for (const item of labels) {
    if (!item.inside && stacked) item.slot = item.outside[item.side]++;
  }
  for (const item of labels) {
    const { outside, inside, side, length, i } = item;
    item.pt = pt;
    if (!inside) {
      item.pt *= Math.min(1, (.42 * plotHeight - 2 * labelPad) / length);
      if (outside[side] > 1) {
        item.x += ((item.slot + .5) / outside[side] - .5) * width;
        item.pt = Math.min(item.pt, .88 * barPt / outside[side]);
      }
    }
    item.down = inside === Boolean(side);
    item.color = inside ? contrastInk(m.colors[i]) : ink;
  }
  return { labels, low: lo - margins[0] / unit, high: hi + margins[1] / unit };
}

// 矢量预览
const ns = 'http://www.w3.org/2000/svg';
const measure = doc?.createElement('canvas').getContext('2d');
function svgNode(parent, tag, attrs = {}, content) {
  const node = document.createElementNS(ns, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, typeof v === 'number' ? +v.toFixed(4) : v);
  if (content !== undefined) node.textContent = content;
  if (parent) parent.append(node);
  return node;
}

// 画布用排版点作内部坐标，导出时保留英寸尺寸和可编辑的文字。
function drawChart(m) {
  const { type, table, series, colors, size, legend, grid, style } = m;
  const { labels, values, headers } = table;
  const heat = type === 'heatmap', stacked = type === 'stacked_bar';
  const bars = stacked || type === 'grouped_bar';
  const tick = size * .9, rowHeight = size * 1.37;
  const w = m.width * 72;
  const family = [...new Set([...m.fonts, ...cjkFonts])].map(f => '"' + f + '"').join(', ') + ', sans-serif';
  const svg = svgNode(null, 'svg', {
    width: m.width + 'in', 'font-family': family, 'font-size': size, 'font-weight': 400, fill: ink,
    role: 'img', 'aria-label': m.title || type, 'data-type': type,
  });
  svgNode(svg, 'title', {}, m.title || type);
  svgNode(svg, 'rect', { width: '100%', height: '100%', fill: '#fff' });
  const path = (d, stroke = ink, weight = .5, attrs = {}) =>
    svgNode(svg, 'path', { d, fill: 'none', stroke, 'stroke-width': weight, ...attrs });
  const textWidth = (str, pt = tick) => {
    if (!measure) return textSpan(str, pt);
    measure.font = pt + 'px ' + family;
    return measure.measureText(str).width;
  };
  const longest = arr => arr.reduce((n, s) => Math.max(n, textWidth(s)), 0);
  function text(x, y, str, pt = tick, anchor = 'middle', rotation = 0, limit = Infinity) {
    const attrs = { x, y, 'text-anchor': anchor, 'font-size': pt, 'dominant-baseline': 'central' };
    if (rotation) attrs.transform = 'rotate(' + rotation + ' ' + x + ' ' + y + ')';
    if (textWidth(str, pt) > limit) Object.assign(attrs, { textLength: limit, lengthAdjust: 'spacingAndGlyphs' });
    return svgNode(svg, 'text', attrs, str);
  }
  const color = i => colors[i % colors.length];
  const dash = pattern => pattern ? { 'stroke-dasharray': pattern } : {};
  const gridDash = dash({ dashed: '2.4 2', dashdot: '3 1.5 .6 1.5' }[grid]);
  const lineDash = i => dash(style.line_style_mix === 'mixed' && ['', '5 2', '5 2 1 2', '1 2'][i % 4]);
  const hatched = bars && style.bar_edge === 'hatched';
  if (hatched) {
    const defs = svgNode(svg, 'defs');
    colors.forEach((fill, i) => {
      const pattern = svgNode(defs, 'pattern', {
        id: 'bar-hatch-' + i, patternUnits: 'userSpaceOnUse', width: 4, height: 4,
      });
      svgNode(pattern, 'rect', { width: 4, height: 4, fill });
      svgNode(pattern, 'path', { d: 'M-1 1L1 -1M0 4L4 0M3 5L5 3', stroke: outline, 'stroke-width': .45 });
    });
  }
  const barStyle = i => ({
    fill: hatched ? 'url(#bar-hatch-' + i % colors.length + ')' : color(i),
    stroke: style.bar_edge === 'clean_flat' ? 'white' : outline, 'stroke-width': .5,
  });
  const marker = (x, y, i, r) => {
    if (style.marker_style === 'none') {
      if (type === 'scatter') return svgNode(svg, 'circle', { cx: x, cy: y, r: 1, fill: color(i) });
      return;
    }
    const hollow = style.marker_style === 'hollow';
    const attrs = { fill: hollow ? 'white' : color(i), stroke: hollow ? color(i) : 'white',
      'stroke-width': hollow ? .65 : .45, transform: 'translate(' + x + ' ' + y + ')' };
    const shapes = ['', '-1,-1 1,-1 1,1 -1,1', '0,-1.3 1.22,1 -1.22,1', '0,-1.35 1.15,0 0,1.35 -1.15,0', '0,1.3 -1.2,-1 1.2,-1'];
    const shape = shapes[i % shapes.length];
    if (!shape) return svgNode(svg, 'circle', { ...attrs, r });
    return svgNode(svg, 'polygon', { ...attrs, points: shape.replace(/-?[\d.]+/g, v => v * r) });
  };
  let top = size * .94;
  if (m.title) {
    text(w / 2, top + size * .48, m.title, size + 1, 'middle', 0, w - 22);
    top += size * 1.85;
  }
  // 横向图例按测量宽度换行，右侧图例单独预留版面。
  const side = legend === 'right', inside = legend === 'inside';
  const scale = heat && !m.heat.categories.length;
  const boxed = style.legend_style === 'boxed';
  const legendRows = [];
  const { size: leg, handle, height: handleHeight, textPad, columnGap, borderPad, rowGap } = m.metrics;
  const key = (handle + textPad) * leg, gap = columnGap * leg, pad = borderPad * leg;
  const rowStep = leg * (1 + rowGap), clearance = 4;
  if (!scale && legend !== 'none') {
    const available = side ? w * .32 : inside ? w * .58 : w - 24;
    (heat ? m.heat.categories : series).forEach(({ name }, i) => {
      const length = key + Math.min(textWidth(name, leg), available - key);
      let row = legendRows.at(-1);
      if (!row || row.items.length === m.layout.columns || row.width + gap + length > available) {
        row = { width: 0, items: [] };
        legendRows.push(row);
      }
      row.items.push({ name, i, length });
      row.width += length + (row.items.length > 1 ? gap : 0);
    });
  }
  const legendH = legend === 'none' ? 0 : 2 * pad + clearance + (scale
    ? scaleWidth + rowStep * (m.yLabel ? 2 : 1) : legendRows.length * rowStep - rowGap * leg);
  const keysWidth = legendRows.reduce((max, row) => Math.max(max, row.width), 0);
  const scaleLabels = scale ? [m.heat.min, (m.heat.min + m.heat.max) / 2, m.heat.max].map(formatNumber) : [];
  const scoreWidth = Math.min(w * .17, Math.max(0, ...scaleLabels.map(s => textWidth(s, leg))));
  const legendW = side ? clearance + 2 * pad + (scale
    ? scaleWidth + 2 + scoreWidth + (m.yLabel ? rowStep : 0) : keysWidth) : 0;
  const legendY = top;
  if (legend === 'top') top += legendH;
  const columns = heat ? headers.slice(1) : labels;
  let yScale, xScale;
  if (!heat) {
    const range = bars ? barRange(values, stacked) : extent(series.flatMap(s => s.points.map(p => p[1])));
    if (bars && style.value_labels === 'top') {
      const margin = (range[1] - range[0] || 1) * .12;
      if (range[0] < 0) range[0] -= margin;
      if (range[1] >= 0) range[1] += margin;
    }
    yScale = type === 'cdf' ? numericScale([0, 1], 5, false) : numericScale(range, 6);
    if (!m.categorical) {
      const xs = series.flatMap(s => s.points.map(p => p[0]));
      xScale = numericScale(extent(xs), m.width === 7 ? 9 : 6, type === 'scatter');
    }
  }
  const tickWidth = () => Math.min(w * .24, longest(heat ? labels : yScale.ticks.map(yScale.format)));
  const leftPad = 5 + (heat ? 4 : 6) + ((heat ? m.xLabel : m.yLabel) ? rowHeight : 0);
  const right = w - legendW - (xScale ? Math.min(w * .1, Math.max(10, longest(xScale.ticks.map(xScale.format)) / 2 + 5)) : 8);
  const labelLength = Math.min(longest(columns), w * .24);
  const insetHeight = inside ? legendH + 7 : 0;
  const minPlot = Math.max(8 * size, heat ? labels.length * rowHeight : 0, side ? legendH + 10 : 0) + insetHeight;
  function plotArea(labelWidth) {
    const left = leftPad + labelWidth, plotW = right - left, step = plotW / columns.length;
    const rotate = m.layout.rotate || (m.categorical && longest(columns) + 2 > step);
    const below = (rotate ? labelLength * .72 + tick * .65 : tick) + 10 + (!heat && m.xLabel ? rowHeight : 0);
    const extra = below + (legend === 'bottom' ? legendH : 0);
    const h = Math.max(m.height * 72, top + minPlot + extra);
    const bottom = h - extra, plotH = bottom - top;
    const vertical = bars && style.value_labels === 'inside_vertical'
      ? verticalLabels(m, plotW, plotH - insetHeight, textWidth) : null;
    if (vertical) yScale = numericScale([vertical.low, vertical.high], 6, false);
    return { labelWidth, left, plotW, step, rotate, below, h, bottom, plotH, vertical };
  }
  let area = plotArea(tickWidth());
  // 短柱外置可能改变刻度的小数位数，按最终刻度补足左侧宽度。
  if (area.vertical && tickWidth() > area.labelWidth) area = plotArea(tickWidth());
  const { labelWidth, left, plotW, step, rotate, below, h, bottom, plotH, vertical } = area;
  m.height = +(h / 72).toFixed(4);
  svg.setAttribute('height', m.height + 'in');
  svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
  const midX = (left + right) / 2, midY = (top + bottom) / 2;
  const categoryX = i => left + (i + .5) * step;
  const inset = type === 'line' || type === 'scatter' ? size * .42 : 0;
  const X = v => m.categorical ? categoryX(v) : left + inset + (v - xScale.low) / (xScale.high - xScale.low) * (plotW - inset * 2);
  const Y = v => bottom - (v - yScale.low) / (yScale.high - yScale.low) * (plotH - insetHeight);
  const legendStart = side ? midY - (legendH - clearance) / 2 : inside ? top + 4 : legend === 'top' ? legendY : h - legendH;
  // 图内图例预留顶部空间，色块与线型共用绘图参数。
  function drawLegend() {
    if (legend === 'none') return;
    const box = (x, y, width, height) => {
      if (boxed || inside) svgNode(svg, 'rect', {
        x, y, width, height, rx: 1.6, fill: 'white',
        stroke: boxed ? legendEdge : 'none', 'stroke-width': .6, class: 'legend-box',
      });
    };
    if (scale) {
      const { min, max } = m.heat;
      const grad = svgNode(svgNode(svg, 'defs'), 'linearGradient', {
        id: 'intensity', x1: 0, y1: 1, x2: side ? 0 : 1, y2: side ? 0 : 1,
      });
      svgNode(grad, 'stop', { offset: '0%', 'stop-color': heatStart });
      svgNode(grad, 'stop', { offset: '100%', 'stop-color': min === max ? heatStart : color(0) });
      const endPad = leg / 2 + pad;
      const len = side ? plotH - 2 * endPad : plotW * (inside ? .42 : .64);
      const widest = Math.max(textWidth(formatNumber(min), leg), textWidth(formatNumber(max), leg));
      const gutter = pad + Math.min(len / 2.2, widest) / 2;
      const x = side ? right + clearance + pad : inside ? right - len - gutter - clearance : midX - len / 2;
      const y = side ? top + endPad : legendStart + pad;
      if (side) box(right + clearance, top, legendW - clearance, plotH);
      else box(x - gutter, legendStart, len + 2 * gutter, legendH - clearance);
      svgNode(svg, 'rect', { x, y, width: side ? scaleWidth : len, height: side ? len : scaleWidth, fill: 'url(#intensity)' });
      for (const f of min === max ? [.5] : [0, .5, 1]) {
        const s = scaleLabels[2 * f];
        if (side) text(x + scaleWidth + 2, y + (1 - f) * len, s, leg, 'start', 0, scoreWidth);
        else text(x + f * len, y + scaleWidth + 2 + leg / 2, s, leg, 'middle', 0, len / 2.2);
      }
      if (m.yLabel) {
        if (side) text(right + legendW - pad - leg / 2, midY, m.yLabel, leg, 'middle', -90, plotH);
        else text(x + len / 2, y + scaleWidth + 2 + leg / 2 + rowStep, m.yLabel, leg, 'middle', 0, len);
      }
      return;
    }
    const start = side ? right + clearance + pad : inside ? right - keysWidth - pad - clearance : (w - keysWidth) / 2;
    box(start - pad, legendStart, keysWidth + 2 * pad, legendH - clearance);
    legendRows.forEach((row, j) => {
      let x = start + (side ? 0 : (keysWidth - row.width) / 2);
      const y = legendStart + pad + leg / 2 + j * rowStep;
      row.items.forEach(({ name, i, length }) => {
        if (bars || heat) svgNode(svg, 'rect', { x, y: y - leg * handleHeight / 2, width: leg * handle, height: leg * handleHeight,
          ...(heat ? { fill: m.heat.categories[i].color } : barStyle(i)) });
        else {
          if (type !== 'scatter') path('M' + x + ' ' + y + 'h' + leg * handle, color(i), 1.25, lineDash(i));
          marker(x + leg * handle / 2, y, i, 2);
        }
        text(x + key, y, name, leg, 'start', 0, length - key);
        x += length + gap;
      });
    });
  }
  const tickLength = { out: 2.5, in: -2.5, none: 0 }[style.tick_direction];
  const tickPaths = [];
  function drawFrame() {
    const frame = frames[style.frame_style];
    if (frame.width) path('M' + left + ' ' + top + 'V' + bottom + 'H' + right +
      (style.frame_style === 'l_frame' ? '' : 'V' + top + 'Z'), frame.color, frame.width, { class: 'frame' });
    if (tickLength) path(tickPaths.join(''), ink, .5, { class: 'ticks' });
    drawLegend();
  }
  function gridLine(direction, pos) {
    if (grid === 'none' || (direction === 'x' && style.grid_mode !== 'both')) return;
    path(direction === 'x' ? 'M' + pos + ' ' + top + 'V' + bottom : 'M' + left + ' ' + pos + 'H' + right,
      gridColor, .5, { class: 'grid-' + direction, ...gridDash });
  }
  if (!heat && m.xLabel) text(midX, bottom + below - .94 * size, m.xLabel, size, 'middle', 0, plotW + 10);
  const sideLabel = heat ? m.xLabel : m.yLabel;
  if (sideLabel) text(size, midY, sideLabel, size, 'middle', -90, plotH + 10);
  const xTicks = m.categorical ? columns : xScale.ticks;
  // 数值刻度在窄栏中保持最小间距，分类标签过密时抽样显示。
  const stride = m.categorical && rotate ? Math.ceil(tick * 1.22 / step) : 1;
  let prev = -Infinity;
  xTicks.forEach((v, i) => {
    const x = m.categorical ? categoryX(i) : X(v);
    const str = m.categorical ? v : xScale.format(v);
    const half = Math.min(textWidth(str) / 2, w * .1);
    if (i % stride || (!m.categorical && x - half < prev + 3)) return;
    prev = x + half;
    tickPaths.push('M' + x + ' ' + bottom + 'v' + tickLength);
    if (!heat) gridLine('x', x);
    if (rotate) text(x + 1, bottom + 5, str, tick, 'end', -44, Math.min(labelLength, (x - 4) * 1.28));
    else text(x, bottom + tick * .5 + 4, str, tick, 'middle', 0, m.categorical ? step : w * .2);
  });
  if (heat) {
    const cellH = (plotH - insetHeight) / labels.length;
    const matrixTop = top + insetHeight;
    m.heat.cells.forEach((row, j) => {
      const y = matrixTop + (j + .5) * cellH;
      text(left - 5, y, labels[j], tick, 'end', 0, labelWidth);
      tickPaths.push('M' + left + ' ' + y + 'h' + -tickLength);
      row.forEach(({ fill, ink, label }, i) => {
        const rect = svgNode(svg, 'rect', {
          x: left + i * step, y: y - cellH / 2, width: step, height: cellH, fill, class: 'cell',
        });
        svgNode(rect, 'title', {}, labels[j] + ' · ' + columns[i] + ' = ' + values[j][i]);
        if (label) text(categoryX(i), y, label, tick, 'middle', 0, step * .8).setAttribute('fill', ink);
      });
    });
    // 格间白线独立于坐标网格，每条公共边只画一次。
    for (let j = 1; j < labels.length; j++) path('M' + left + ' ' + (matrixTop + j * cellH) + 'H' + right, 'white', cellRule);
    for (let i = 1; i < columns.length; i++) path('M' + (left + i * step) + ' ' + matrixTop + 'V' + bottom, 'white', cellRule);
    drawFrame();
    return svg;
  }
  yScale.ticks.forEach(v => {
    const y = Y(v);
    text(left - 5, y, yScale.format(v), tick, 'end', 0, labelWidth);
    tickPaths.push('M' + left + ' ' + y + 'h' + -tickLength);
    gridLine('y', y);
  });
  const pos = labels.map(() => 0), neg = [...pos];
  const annotations = [];
  series.forEach(({ name, points }, i) => {
    const fill = color(i);
    if (bars) {
      const bw = step * groupWidth / (stacked ? 1 : series.length);
      points.forEach(([j, v]) => {
        const sums = v < 0 ? neg : pos;
        const from = stacked ? sums[j] : 0;
        sums[j] += v;
        const x = categoryX(j) - groupWidth * step / 2 + (stacked ? 0 : i * bw);
        const height = Math.abs(Y(from + v) - Y(from));
        const rect = svgNode(svg, 'rect', {
          x, y: Y(from + Math.max(0, v)), width: bw, height, class: 'bar', ...barStyle(i),
        });
        svgNode(rect, 'title', {}, name + ' · ' + labels[j] + ' = ' + v);
        if (style.value_labels === 'top') {
          const pt = tick * .9;
          const y = Y(from + v) + (v < 0 ? 1 : -1) * (pt / 2 + 1.3);
          annotations.push([x + bw / 2, y, formatNumber(v), pt, 'middle', 0, bw * .97]);
        }
      });
      return;
    }
    if (type !== 'scatter') {
      const d = points.map(([x, y], j) => {
        const px = +X(x).toFixed(4), py = +Y(y).toFixed(4);
        return j && type === 'cdf' ? 'H' + px + 'V' + py : (j ? 'L' : 'M') + px + ' ' + py;
      }).join('');
      const curve = path(d, fill, 1.25, { class: 'series', 'stroke-linejoin': 'round', ...lineDash(i) });
      svgNode(curve, 'title', {}, name);
    }
    if (type !== 'scatter' && style.marker_style === 'none') return;
    points.forEach(([x, y], j) => {
      const point = marker(X(x), Y(y), i, 2);
      svgNode(point, 'title', {}, name + ' · ' + (type === 'cdf' ? x : labels[j]) + ' = ' + y);
    });
  });
  annotations.forEach(args => text(...args).setAttribute('fill', ink));
  for (const label of vertical?.labels || []) {
    const { x, y, down, pt, color } = label;
    text(categoryX(x), Y(y) + (down ? labelPad : -labelPad), label.text, pt, down ? 'end' : 'start', -90)
      .setAttribute('fill', color);
  }
  drawFrame();
  return svg;
}

// Matplotlib 运行时重新测量字形和轴区，便于修改导出脚本中的数据或图幅。
function pythonVertical(m) {
  const stacked = m.type === 'stacked_bar';
  return `# 以排版点比较字宽与柱高，短段统一排到同侧柱端
fig.canvas.draw()
px = fig.dpi / 72
pad = ${labelPad}
reserved = ${m.legend === 'inside' ? 'legend.get_window_extent().height / px + 8' : '0'}
height = ax.bbox.height / px - reserved
bar_width = ax.patches[0].get_window_extent().width / px
pt = min(${rounded(m.size * .76)}, bar_width * 0.88)
lo, hi = ${stacked ? 'neg.min(), pos.max()' : 'min(0, data.min()), max(0, data.max())'}
if lo == hi:
    hi = 1
items = []
for i, rect in enumerate(ax.patches):
    value = rect.get_height()
    x = rect.get_x() + rect.get_width() / 2
    end = rect.get_y() + value
    sign = -1 if value < 0 else 1
    tip = ${stacked ? '(neg if value < 0 else pos)[i % len(labels)]' : 'end'}
    label = ax.annotate(f"{value:.5g}", (x, end), rotation=90, fontsize=pt, ha="center",
                        textcoords="offset points", xytext=(0, 0), annotation_clip=False)
    label.set_in_layout(False)
    length = label.get_window_extent().height / px
    items.append((label, rect, x, end, tip, sign, length))

# 只给可能碰到轴框的外置文字留白，正负两侧分别计算
bottom = height * 0.04 if lo < 0 else 0
top = height * 0.04 if hi > 0 else 0
while True:
    unit = (height - bottom - top) / (hi - lo)
    before = bottom, top
    outside = {}
    for label, rect, x, end, tip, sign, length in items:
        if abs(rect.get_height()) * unit >= length + 2 * pad:
            continue
        outside.setdefault((x, sign), []).append(label)
        need = min(length + 2 * pad, height * 0.42)
        if sign > 0 and (hi - tip) * unit + top < need:
            top = need
        if sign < 0 and (tip - lo) * unit + bottom < need:
            bottom = need
    if before == (bottom, top):
        break
ax.set_ylim(lo - bottom / unit, hi + (top + reserved) / unit)
for label, rect, x, end, tip, sign, length in items:
    row = outside.get((x, sign), [])
    if label in row:
        x += rect.get_width() * ((row.index(label) + 0.5) / len(row) - 0.5)
        label.xy = (x, tip)
        label.set_fontsize(min(pt, bar_width * 0.88 / len(row), pt * (height * 0.42 - 2 * pad) / length))
    else:
        label.set_color(text_color(rect.get_facecolor()))
        sign = -sign
    label.set_position((0, sign * pad))
    label.set_va("bottom" if sign > 0 else "top")`;
}

// 生成 Matplotlib 脚本
function pythonSource(m) {
  const { headers, labels, values } = m.table;
  const { style, heat, type, legend, size } = m;
  const names = headers.slice(1);
  const bars = type.endsWith('_bar'), stacked = type === 'stacked_bar';
  const samples = type === 'cdf' && m.cdfMode === 'samples';
  const q = JSON.stringify;
  const grid = { solid: '-', dashed: '--', dashdot: '-.' }[m.grid];
  const cjk = /[\u3000-\u9fff]/.test([m.title, m.xLabel, m.yLabel, ...headers, ...labels, ...(heat?.categories || []).map(c => c.name)].join(''));
  const fonts = [...new Set([...m.fonts, 'DejaVu Sans', ...(cjk ? cjkFonts : [])])];
  const { metrics } = m;
  const vertical = bars && style.value_labels === 'inside_vertical';
  const { rotate, columns: ncol } = m.layout;
  const keys = heat ? heat.categories.map(c => c.name) : names;
  const location = {
    top: 'ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1)',
    bottom: 'fig.legend(loc="upper center", bbox_to_anchor=(0.5, 0)',
    right: 'ax.legend(loc="center left", bbox_to_anchor=(1, 0.5)',
    inside: 'ax.legend(loc="upper right"',
  };
  const frame = style.frame_style;
  const spine = frames[frame];
  const spines = frame === 'minimal' ? [] : frame === 'l_frame' ? ['left', 'bottom'] : ['left', 'bottom', 'right', 'top'];
  const boxed = style.legend_style === 'boxed';
  const code = [`# 实验数据绘图，使用 Matplotlib 3.6 或更高版本
import numpy as np
import matplotlib.pyplot as plt
from matplotlib import font_manager${heat ? '\nfrom matplotlib.colors import LinearSegmentedColormap, Normalize, to_rgb\nfrom matplotlib.patches import Patch, Rectangle' : vertical ? '\nfrom matplotlib.colors import to_rgb' : ''}

# 只使用本机已安装的字体，保留可编辑的矢量文字
fonts = ${q(fonts)}
installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams.update({
    "font.family": [f for f in fonts if f in installed] or ["DejaVu Sans"],
    "font.size": ${size}, "figure.titlesize": ${size + 1}, "axes.labelsize": ${size},
    "font.weight": "normal", "axes.labelweight": "normal", "figure.titleweight": "normal",
    "text.color": "${ink}", "axes.labelcolor": "${ink}", "xtick.color": "${ink}", "ytick.color": "${ink}",
    "axes.linewidth": ${spine.width}, "axes.axisbelow": True, "axes.grid": False, "text.parse_math": False,
    "lines.linewidth": 1.25, "lines.markersize": 4.0, "hatch.linewidth": 0.45,
    "legend.fontsize": ${metrics.size}, "legend.handlelength": ${metrics.handle}, "legend.handleheight": 0.50,
    "legend.columnspacing": ${metrics.columnGap}, "legend.handletextpad": ${metrics.textPad},
    "legend.labelspacing": ${metrics.rowGap}, "legend.borderpad": ${metrics.borderPad}, "legend.borderaxespad": 0.45,
    "figure.constrained_layout.w_pad": 0.03, "figure.constrained_layout.h_pad": 0.03,
    "pdf.fonttype": 42, "ps.fonttype": 42,
})
colors = ${q(m.colors)}
names = ${q(names)}
labels = ${q(labels)}
data = np.array([
    ${values.map(row => q(row)).join(',\n    ')}
], dtype=${heat?.categories.length ? 'object' : 'float'})

fig, ax = plt.subplots(figsize=(${m.width}, ${m.height}), layout="constrained")
for side, spine in ax.spines.items():
    spine.set_visible(side in ${q(spines)})
    spine.set_color("${spine.color}")
ax.tick_params(${style.tick_direction === 'none' ? 'length=0' : 'direction="' + style.tick_direction + '", length=2.5'}, width=0.5, labelsize=${+(size * .9).toFixed(2)})`];
  if (m.title) code.push(`fig.suptitle(${q(m.title)})`);
  if (vertical || (heat && style.value_labels === 'cell')) code.push(`
def text_color(fill):
    rgb = np.array(to_rgb(fill))
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return "white" if linear @ [0.2126, 0.7152, 0.0722] < 0.22 else "${ink}"
`);
  if (heat) {
    // 分类与数值分开映射，原文保留在数据数组中，编辑数据后重新运行即可。
    const categories = Object.fromEntries(heat.categories.map(({ name, color }) => [categoryKey(name), color]));
    if (heat.categories.length) code.push(`classes = ${q(categories)}
handles = [Patch(facecolor=c, label=name) for name, c in zip(${q(keys)}, classes.values())]`);
    if (heat.min !== null) code.push(`numbers = [float(v) for v in data.flat if not isinstance(v, str)]
low, high = min(numbers), max(numbers)
norm = Normalize(low, high) if low != high else Normalize(low - 0.5, high + 0.5)
cmap = LinearSegmentedColormap.from_list("heat", ["${heatStart}", ${heat.categories.length ? q(heat.numericColor) : 'colors[0]'} if low != high else "${heatStart}"], N=1024)`);
    const continuous = 'cmap(norm(v))';
    const discrete = 'classes["/".join(part.strip() for part in v.split("/"))]';
    code.push(`ax.set_xlim(0, len(names))
ax.set_ylim(len(labels), 0)
ax.set_xticks(np.arange(len(names)) + 0.5, names)
ax.set_yticks(np.arange(len(labels)) + 0.5, labels)
ax.set_ylabel(${q(m.xLabel)})
for (r, c), v in np.ndenumerate(data):
    fill = ${!heat.categories.length ? continuous : heat.min === null ? discrete : discrete + ' if isinstance(v, str) else ' + continuous}
    ax.add_patch(Rectangle((c, r), 1, 1, facecolor=fill, edgecolor="none"))`);
    if (style.value_labels === 'cell') code.push(`    label = v if isinstance(v, str) else f"{v:.5g}"
    ax.text(c + 0.5, r + 0.5, label, ha="center", va="center", color=text_color(fill), fontsize=${rounded(size * .9)})`);
    code.push(`ax.hlines(np.arange(1, len(labels)), 0, len(names), colors="white", linewidth=${cellRule})
ax.vlines(np.arange(1, len(names)), 0, len(labels), colors="white", linewidth=${cellRule})`);
    if (legend !== 'none' && !heat.categories.length) {
      if (legend === 'inside') code.push('cax = ax.inset_axes([0.50, 0.91, 0.42, 0.035])');
      const position = legend === 'inside' ? 'cax=cax, orientation="horizontal"'
        : `ax=ax, location="${legend}", fraction=0.045, pad=0.025, aspect=32${legend === 'right' ? '' : ', shrink=0.64'}`;
      code.push(`scale = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
bar = fig.colorbar(scale, ${position}, ticks=[low] if low == high else [low, (low + high) / 2, high])
bar.ax.tick_params(length=0, pad=2, labelsize=${metrics.size})
bar.set_label(${q(m.yLabel)}, fontsize=${metrics.size}, labelpad=2)
bar.outline.set_visible(${boxed ? 'True' : 'False'})
bar.outline.set_edgecolor("${legendEdge}")
bar.outline.set_linewidth(0.6)
bar.solids.set_rasterized(False)
bar.solids.set_edgecolor("face")`);
    }
  } else {
    if (!samples) code.push(m.categorical ? 'x = np.arange(len(labels))' : `x = np.array(${q(m.xValues)})`);
    if (stacked) code.push('pos, neg = np.zeros(len(x)), np.zeros(len(x))');
    if (type === 'line' || type === 'cdf') code.push(`linestyles = ${style.line_style_mix === 'mixed' ? '["-", "--", "-.", ":"]' : '["-"]'}`);
    code.push(`for i, y in enumerate(data.T):
    color = colors[i % len(colors)]
    style = dict(label=names[i], color=color)`);
    if (bars) {
      const edge = style.bar_edge === 'clean_flat' ? 'white' : outline;
      const hatch = style.bar_edge === 'hatched' ? '"///"' : 'None';
      if (!stacked) code.push(`    w = ${groupWidth} / len(names)`);
      const coords = stacked ? `x, y, width=${groupWidth}, bottom=np.where(y >= 0, pos, neg)` : 'x + (i - (len(names) - 1) / 2) * w, y, width=w';
      code.push(`    bars = ax.bar(${coords}, edgecolor="${edge}", linewidth=0.5, hatch=${hatch}, **style)`);
      if (stacked) code.push('    pos += np.maximum(y, 0)\n    neg += np.minimum(y, 0)');
      if (style.value_labels === 'top') {
        code.push(`    for rect, v in zip(bars, y):
        center = rect.get_x() + rect.get_width() / 2
        ax.annotate(f"{v:.5g}", (center, rect.get_y() + v), xytext=(0, 1 if v >= 0 else -1),
                    textcoords="offset points", va="bottom" if v >= 0 else "top", ha="center",
                    fontsize=${rounded(size * .81)})`);
        code.push('ax.margins(y=0.16)');
      }
    } else {
      const mark = style.marker_style === 'none' ? (type === 'scatter' ? '"."' : '"None"') : '"os^Dv"[i % 5]';
      const face = style.marker_style === 'hollow' ? '"white"' : 'color';
      const hollow = style.marker_style === 'hollow';
      if (type === 'scatter') code.push(`    ax.scatter(x, y, s=16, marker=${mark}, facecolors=${face}, edgecolors=${hollow ? 'color' : '"white"'}, linewidths=${hollow ? .65 : .45}, label=names[i])`);
      else {
        const edge = hollow ? 'color, markeredgewidth=0.65' : '"white", markeredgewidth=0.45';
        code.push(`    style.update(linestyle=linestyles[i % len(linestyles)], marker=${mark},
                 markerfacecolor=${face}, markeredgecolor=${edge})`);
        if (samples) code.push(`    ordered = np.sort(y)
    ax.step(np.r_[ordered[0], ordered], np.arange(len(y) + 1) / len(y), where="post", **style)`);
        else code.push(type === 'cdf' ? '    ax.step(x, y, where="post", **style)' : '    ax.plot(x, y, **style)');
      }
    }
    code.push(`ax.set_xlabel(${q(m.xLabel)})
ax.set_ylabel(${q(m.yLabel)})`);
    if (type === 'cdf') code.push('ax.set_ylim(0, 1)\nax.set_yticks(np.linspace(0, 1, 6))');
    if (m.categorical) code.push('ax.set_xticks(x, labels)\nax.set_xlim(-0.5, len(labels) - 0.5)');
    if (grid) code.push(`ax.grid(axis="${style.grid_mode === 'both' ? 'both' : 'y'}", linestyle="${grid}", color="${gridColor}", linewidth=0.5)`);
  }
  if (legend !== 'none' && keys.length) {
    const reorder = ncol > 1 && keys.length > ncol;
    if (reorder) {
      if (!heat) code.push('handles, _ = ax.get_legend_handles_labels()');
      code.push(`# Matplotlib 按列填充图例，先按行序重排
handles = [item for i in range(${ncol}) for item in handles[i::${ncol}]]`);
    }
    code.push(`legend = ${location[legend]}, ${heat || reorder ? 'handles=handles, ' : ''}ncols=${ncol}, frameon=${boxed ? 'True' : 'False'},
                   fancybox=True, framealpha=1, facecolor="white", edgecolor="${legendEdge}")`);
    if (boxed) code.push('legend.get_frame().set_linewidth(0.6)');
  }
  if ((heat || m.categorical) && rotate) code.push('plt.setp(ax.get_xticklabels(), rotation=44, ha="right", rotation_mode="anchor")');
  if (vertical) code.push(pythonVertical(m));
  else if (legend === 'inside') {
    code.push(`# 给图内图例留出空间
fig.canvas.draw()
reserved = ${keys.length ? 'legend.get_window_extent().height + 8 * fig.dpi / 72' : 'ax.bbox.ymax - bar.ax.get_tightbbox(fig.canvas.get_renderer()).ymin + 4 * fig.dpi / 72'}
low, high = ax.get_ylim()
ax.set_ylim(low, high + (high - low) * reserved / max(ax.bbox.height - reserved, ax.bbox.height * 0.25))`);
  }
  if ((heat && style.value_labels === 'cell') || (bars && style.value_labels === 'top')) {
    code.push(`# 按最终布局测量字号，避免窄柱和矩阵中的标注相互遮盖
fig.canvas.draw()
for label${bars ? ', rect' : ''} in ${bars ? 'zip(ax.texts, ax.patches)' : 'ax.texts'}:
    bounds = label.get_window_extent()
    width = ${heat ? 'ax.bbox.width / len(names) * 0.85' : 'rect.get_window_extent().width * 0.9'}
    scale = min(1, width / max(1, bounds.width)${heat ? ', abs(ax.transData.transform((0, 1))[1] - ax.transData.transform((0, 0))[1]) * 0.85 / bounds.height' : ''})
    label.set_fontsize(max(1, label.get_fontsize() * scale))`);
  }
  code.push(`
fig.savefig("secchart.pdf", bbox_inches="tight", pad_inches=0.03)
fig.savefig("secchart.png", dpi=600, bbox_inches="tight", pad_inches=0.03)
plt.close(fig)
`);
  return code.join('\n');
}

// 生成 PGFPlots 源码
function texText(value) {
  const commands = {
    '\\': '\\textbackslash{}', '~': '\\textasciitilde{}', '^': '\\textasciicircum{}',
    'µ': '$\\mu$', 'μ': '$\\mu$', 'ε': '$\\varepsilon$', '±': '$\\pm$',
    '×': '$\\times$', '≤': '$\\leq$', '≥': '$\\geq$', '−': '$-$',
  };
  return value.replace(/\s+/g, ' ').replace(/[\\{}%&$_#~^µμε±×≤≥−]/g, c => commands[c] || '\\' + c);
}

// 用字体族匹配可移植的 TeX 字体，Unicode 引擎优先选用本机原字体。
function texFonts(m, chinese) {
  const raw = String.raw;
  const [pkg, family, fallback] = {
    'Times / Nimbus Roman': ['tgtermes', 'rm', 'TeX Gyre Termes'],
    'Computer Modern (LaTeX)': ['lmodern', 'rm', 'Latin Modern Roman'],
    'Linux Libertine / Biolinum': ['libertine', 'rm', 'Linux Libertine O'],
    'DejaVu / Matplotlib Sans': ['DejaVuSans', 'sf', 'DejaVu Sans'],
    'DejaVu Serif': ['DejaVuSerif', 'rm', 'DejaVu Serif'],
    'Monospace / Code': ['tgcursor', 'tt', 'TeX Gyre Cursor'],
  }[m.font] || ['tgheros', 'sf', 'TeX Gyre Heros'];
  // 默认字体族同时包含 Helvetica 和 Arial，后者在 Windows 上可直接供 XeLaTeX 使用。
  const font = m.font === defaultFont ? 'Arial' : m.fonts.find(name => /^[\w .-]+$/.test(name)) || fallback;
  const cjk = cjkFonts.reduceRight((next, name) =>
    raw`\IfFontExistsTF{${name}}{\setCJKmainfont{${name}}}{${next}}`, raw`\setCJKmainfont{FandolHei-Regular.otf}`);
  const unicode = chinese ? raw`\usepackage[scheme=plain,fontset=none]{ctex}
  ${cjk}` : raw`\usepackage{fontspec}`;
  return raw`\usepackage{iftex}
\ifPDFTeX
  \usepackage[T1]{fontenc}
  \usepackage{${pkg}}
  \renewcommand{\familydefault}{${'\\' + family}default}
\else
  ${unicode}
  \IfFontExistsTF{${font}}{\setmainfont{${font}}}{\setmainfont{${fallback}}}
\fi`;
}

function pgfSource(m) {
  const raw = String.raw;
  const { type, width, height, size, series, legend, colors, style, grid } = m;
  const { labels, headers, values } = m.table;
  const heat = type === 'heatmap', stacked = type === 'stacked_bar';
  const bars = stacked || type === 'grouped_bar', hatch = bars && style.bar_edge === 'hatched';
  const lineTypes = ['solid', 'dashed', 'dashdotted', 'dotted'];
  const gridLine = grid === 'dashdot' ? 'dashdotted' : grid;
  const colorSpec = hex => {
    const [r, g, b] = rgb(hex);
    return `{rgb,255:red,${r};green,${g};blue,${b}}`;
  };
  // 中文按全角估算，给旋转的横轴标签、外置图例和标题留白。
  const span = str => textSpan(str, size);
  const cols = heat ? headers.slice(1) : labels;
  const longest = cols.reduce((w, s) => Math.max(w, span(s)), 0);
  const { plotWidth, rotate, columns } = m.layout;
  const offset = Math.round(2.5 * size + (rotate ? longest * .72 : 0) + (!heat && m.xLabel ? 1.5 * size : 0));
  const entries = heat ? m.heat.categories : series;
  const legendRows = !['top', 'bottom'].includes(legend) ? 0 : !entries.length ? 2 : Math.ceil(entries.length / columns);
  const extra = (m.title ? 1.8 : 0) + (legendRows ? 1.4 * legendRows + 1 : 0);
  // 图内图例独占顶部空间，避免遮住曲线、柱顶和首行矩阵。
  const insideHeight = legend === 'inside'
    ? size * (entries.length ? Math.ceil(entries.length / columns) * 1.4 + 1.2 : m.yLabel ? 4.2 : 3) : 0;
  const axisHeight = Math.max(1.6, height - size * extra / 72, heat ? (45 + labels.length * size * 1.35) / 72 : 0,
    insideHeight ? (45 + insideHeight + size * 8) / 72 : 0);
  const plotHeight = axisHeight * 72 - 45;
  const font = pt => raw`\fontsize{${+pt.toFixed(2)}pt}{${+(pt * 1.2).toFixed(2)}pt}\selectfont`;
  const frame = frames[style.frame_style];
  const { metrics } = m;
  const leg = metrics.size;
  const boxed = style.legend_style === 'boxed';
  const options = [
    raw`scale only axis, width=\atlasWidth, height=${rounded(plotHeight)}pt`,
    `font=${font(size)}, ticklabel style={font=${font(.9 * size)}}`,
    style.frame_style === 'l_frame' ? 'axis lines*=left' : 'axis lines*=box',
    `axis line style={draw=${frame.width ? 'atlasFrame,line width=' + frame.width + 'pt' : 'none'}}`,
    raw`xlabel={${texText(heat ? '' : m.xLabel)}}, ylabel={${texText(heat ? m.xLabel : m.yLabel)}}`,
  ];
  const ticks = (axis, items) => {
    const ids = items.map((_, i) => i);
    const names = items.map(text => `{${texText(text)}}`);
    options.push(`${axis}tick={${ids}}, ${axis}ticklabels={${names}}`);
  };
  const plots = [];
  const spaceAbove = +(insideHeight / (plotHeight - insideHeight)).toFixed(3);
  if (insideHeight && !heat && !bars && type !== 'cdf') options.push(`enlarge y limits={upper,value=${spaceAbove}}`);
  if (rotate) options.push('xticklabel style={rotate=44, anchor=north east}');
  if (legend !== 'none' && entries.length) {
    const location = {
      top: 'at={(0.5,1)}, anchor=south, yshift=4pt',
      bottom: `at={(0.5,0)}, anchor=north, yshift=-${offset}pt`,
      right: 'at={(1,0.5)}, anchor=west, xshift=4pt',
      inside: 'at={(0.98,0.98)}, anchor=north east',
    }[legend];
    const box = boxed ? 'draw=atlasLegend, rounded corners=1.6pt, line width=0.6pt' : 'draw=none';
    options.push(`legend columns=${columns}, legend cell align=left, legend style={${box}, fill=white, font=${font(leg)},
    inner sep=${rounded(leg * metrics.borderPad)}pt, nodes={inner sep=0pt,text depth=.15em},
    row sep=${rounded(leg * metrics.rowGap)}pt, column sep=${rounded(leg * metrics.textPad)}pt,
    even column/.append style={column sep=${rounded(leg * metrics.columnGap)}pt}, ${location}}`);
  }

  if (heat) {
    const { min, max, cells, categories } = m.heat;
    ticks('x', cols);
    ticks('y', labels);
    options.push('axis on top', `xmin=-0.5, xmax=${cols.length - .5}, ymin=${-.5 - spaceAbove * labels.length}, ymax=${labels.length - .5}, y dir=reverse`);
    if (legend !== 'none' && categories.length) {
      for (const { name, color } of categories) {
        plots.push(raw`\addlegendimage{draw=none, fill=${colorSpec(color)}}`);
        plots.push(raw`\addlegendentry{{${texText(name)}}}`);
      }
    } else if (legend !== 'none') {
      const horizontal = legend !== 'right';
      const location = {
        top: `at={(0.5,${rounded(1 + 4 / plotHeight)})}, anchor=south, axis x line*=top, xlabel`,
        bottom: `at={(0.5,-${(offset / plotHeight).toFixed(3)})}, anchor=north, xlabel`,
        right: `at={(${rounded(1 + 4 / plotWidth)},0.5)}, anchor=west, ylabel`,
        inside: 'at={(0.93,0.96)}, anchor=north east, xlabel',
      }[legend];
      const constant = min === max;
      const marks = constant ? [min] : [min, (min + max) / 2, max];
      const dimensions = horizontal
        ? raw`height=${scaleWidth}pt, width=${legend === 'inside' ? .42 : .64}*\pgfkeysvalueof{/pgfplots/parent axis width}`
        : `width=${scaleWidth}pt`;
      options.push(
        `colormap={atlas}{rgb255=(${rgb(heatStart)}) rgb255=(${rgb(constant ? heatStart : colors[0])})}`,
        `point meta min=${constant ? min - .5 : min}, point meta max=${constant ? max + .5 : max}`,
        `colorbar${horizontal ? ' horizontal' : ''}, colorbar style={${location}={${texText(m.yLabel)}}, ${dimensions},
    font=${font(leg)}, ticklabel style={font=${font(leg)}}, ${horizontal ? 'x' : 'y'}tick={${marks}},
    tick style={draw=none}, axis line style={draw=${boxed ? 'atlasLegend,line width=0.6pt' : 'none'}}}`,
      );
    }
    // 与预览共享每一格的颜色和原始值标签，分隔线只画在格子之间。
    const widest = cells.flat().reduce((w, c) => Math.max(w, span(c.label)), size);
    const cellSize = Math.min(size * .9, .88 * plotWidth / cols.length * size / widest);
    cells.forEach((row, y) => row.forEach(({ fill, ink, label }, x) => {
      const text = label ? raw` node[midway,text=${ink === 'white' ? 'white' : 'atlasInk'},font=${font(cellSize)}] {${texText(label)}}` : '';
      plots.push(raw`\path[fill=${colorSpec(fill)}] (axis cs:${x - .5},${y - .5}) rectangle (axis cs:${x + .5},${y + .5})${text};`);
    }));
    const rule = raw`\draw[white,line width=${cellRule}pt]`;
    for (let y = .5; y < labels.length - .5; y++) plots.push(raw`${rule} (axis cs:-.5,${y}) -- (axis cs:${cols.length - .5},${y});`);
    for (let x = .5; x < cols.length - .5; x++) plots.push(raw`${rule} (axis cs:${x},-.5) -- (axis cs:${x},${labels.length - .5});`);
  } else {
    if (grid !== 'none') {
      if (style.grid_mode === 'both') options.push('xmajorgrids');
      options.push(`ymajorgrids, major grid style={atlasGrid,${gridLine},line width=0.5pt}`);
    }
    if (m.categorical) {
      ticks('x', labels);
      options.push(`xmin=-0.5, xmax=${labels.length - .5}`);
    }
    if (type === 'cdf') options.push(`ymin=0, ymax=${1 + spaceAbove}, ytick={0,0.2,0.4,0.6,0.8,1}`);
    const vertical = bars && style.value_labels === 'inside_vertical'
      ? verticalLabels(m, plotWidth, plotHeight - insideHeight, (s, pt) => textSpan(s, pt) * 1.12) : null;
    if (bars) {
      const bar = groupWidth / (stacked ? 1 : series.length);
      options.push(`${stacked ? 'ybar stacked, stack negative=separate, reverse stacked plots=false' : 'ybar=0pt'}, bar width=${+bar.toFixed(6)}`);
      const [lo, hi] = barRange(values, stacked);
      const margin = style.value_labels === 'none' ? (hi - lo) * .04 : 0;
      const low = vertical?.low ?? (lo < 0 ? lo - margin : 0);
      const high = vertical?.high ?? (hi > 0 ? hi + margin : lo < 0 ? 0 : 1);
      options.push(`ymin=${+low.toPrecision(10)}, ymax=${+(high + (high - low) * spaceAbove).toPrecision(10)}`);
      if (style.value_labels === 'top') {
        if (!stacked) options.push('nodes near coords ybar stacked configuration');
        const barWidth = plotWidth * bar / labels.length;
        const number = raw`\pgfmathprintnumber[fixed relative,precision=5,1000 sep={}]{\pgfplotspointmeta}`;
        const expand = !lo ? '{upper,value=0.15}' : !hi ? '{lower,value=0.15}' : '0.15';
        options.push(`enlarge y limits=${expand}`);
        const limit = (.95 * barWidth).toFixed(3) + 'pt';
        const text = raw`\sbox0{${number}}\ifdim\wd0>${limit}\resizebox{${limit}}{\ht0}{\usebox0}\else\usebox0\fi`;
        const labelSize = Math.max(1, Math.min(size * .81, barWidth * .83));
        options.push(
          raw`nodes near coords={${text}}`,
          'nodes near coords bar offset=1, nodes near coords align=vertical',
          `every node near coord/.append style={text=atlasInk,inner sep=1pt,font=${font(labelSize)}}`,
        );
      }
    }
    series.forEach(({ name, points }, i) => {
      const c = `atlas${i % colors.length}`;
      let plot;
      if (bars) {
        const edge = style.bar_edge === 'clean_flat' ? 'white' : 'atlasOutline';
        plot = `draw=${edge}, line width=0.5pt, fill=${c}` + (hatch ? ', postaction={pattern=north east lines,pattern color=atlasOutline}' : '');
      } else {
        const mark = ['*', 'square*', 'triangle*', 'diamond*', 'triangle*'][i % 5];
        const lines = style.line_style_mix === 'mixed' ? lineTypes[i % 4] : 'solid';
        const kind = type === 'scatter' ? 'only marks' : `${type === 'cdf' ? 'const plot' : 'sharp plot'}, ${lines}`;
        const hollow = style.marker_style === 'hollow';
        const marker = style.marker_style === 'none' ? (type === 'scatter' ? 'mark=*, mark size=0.8pt' : 'mark=none')
          : `mark=${mark}, mark size=2pt, mark options={solid,line width=${hollow ? .65 : .45}pt,draw=${hollow ? c : 'white'},fill=${hollow ? 'white' : c}${i % 5 === 4 ? ',rotate=180' : ''}}`;
        plot = `${c}, line width=1.25pt, ${kind}, ${marker}`;
      }
      const coords = points.map(([x, y]) => `(${x},${y})`).join(' ');
      plots.push(raw`\addplot[${plot}] coordinates {${coords}};`);
      if (legend !== 'none') plots.push(raw`\addlegendentry{{${texText(name)}}}`);
    });
    // 在所有柱段之后标字，以免相邻堆叠段盖住短柱标注。
    for (const { x, y, text, pt, color, down } of vertical?.labels || []) {
      plots.push(raw`\node[rotate=90,anchor=${down ? 'east' : 'west'},inner sep=${labelPad}pt,outer sep=0pt,text=${color === 'white' ? 'white' : 'atlasInk'},font=${font(pt)}] at (axis cs:${+x.toFixed(6)},${+y.toPrecision(10)}) {${texText(text)}};`);
    }
  }
  if (entries.length && legend !== 'none') {
    const handle = rounded(leg * metrics.handle), half = rounded(leg * metrics.height / 2);
    options.push(bars || heat
      ? raw`legend image code/.code={\path[##1,sharp corners] (0pt,-${half}pt) rectangle (${handle}pt,${half}pt);}`
      : raw`legend image code/.code={\draw[mark repeat=2,mark phase=2,##1${type === 'cdf' ? ',sharp plot' : ''}] plot coordinates {(0pt,0pt) (${rounded(handle / 2)}pt,0pt) (${handle}pt,0pt)};}`);
  }
  // 柱状图的内置样式会重设刻度方向，故在其后统一指定。
  options.push('tick pos=left', style.tick_direction === 'none' ? 'tick style={draw=none}'
    : `tick align=${style.tick_direction === 'in' ? 'inside' : 'outside'}, major tick length=2.5pt, tick style={draw=atlasInk,line width=0.5pt}`);
  const palette = colors.map((hex, i) => raw`\definecolor{atlas${i}}{HTML}{${hex.slice(1)}}`);
  const title = m.title ? raw`\node[anchor=south,font=${font(size + 1)}] at (current bounding box.north) {${texText(m.title)}};` : '';
  const body = raw`${palette.join('\n')}
\definecolor{atlasFrame}{HTML}{${frame.color.slice(1)}}
\definecolor{atlasGrid}{HTML}{${gridColor.slice(1)}}
\definecolor{atlasInk}{HTML}{${ink.slice(1)}}
\definecolor{atlasOutline}{HTML}{${outline.slice(1)}}
\definecolor{atlasLegend}{HTML}{${legendEdge.slice(1)}}
\newlength{\atlasWidth}
\setlength{\atlasWidth}{${rounded(plotWidth)}pt}
\newcommand{\atlasChart}{%
\begin{tikzpicture}[text=atlasInk]
\begin{axis}[
  ${options.join(',\n  ')}
]
${plots.join('\n')}
\end{axis}
${title}
\end{tikzpicture}%
}
\begin{document}
% 先测量轴外文字及图例，再调轴宽，保留字体与线条的实际磅值
\sbox0{\atlasChart}%
\addtolength{\atlasWidth}{\dimexpr${width}in-\wd0\relax}%
\ifdim\atlasWidth<60pt \atlasWidth=60pt\fi
\atlasChart
\end{document}`;
  const unicode = /[^\x00-\x7f]/.test(body.replace(/^%.*$/gm, ''));
  return raw`% ${unicode ? '请使用 XeLaTeX 编译' : '可使用 pdfLaTeX 或 XeLaTeX 编译'}
\RequirePackage{fix-cm}
\documentclass[border=0pt]{standalone}
${texFonts(m, unicode)}
\usepackage{pgfplots}
${hatch ? raw`\usetikzlibrary{patterns}` + '\n' : ''}\pgfplotsset{compat=1.18}
${body}
`;
}

// 工坊交互
const presetsPath = './web/templates/chart_presets.json';
const library = $('#library');
let presets = [], figures = [];
let limit = 12;
let toastTimer;
const strings = Array.from(doc?.querySelectorAll('[data-en]') || [], node => [node, node.textContent]);
const fields = { title: $('#chart-title'), xLabel: $('#x-label'), yLabel: $('#y-label') };
const styleControls = {
  frame_style: '#frame-style', tick_direction: '#tick-direction', grid_mode: '#grid-mode', grid_style: '#grid',
  legend_style: '#legend-style', legend_pos: '#legend', bar_edge: '#bar-edge',
  line_style_mix: '#line-style-mix', marker_style: '#marker-style', value_labels: '#value-labels',
};
const savedStyles = new Map();
let lastHeader, sampleType, subtableIndex = 0;

function readStyle() {
  const style = Object.fromEntries(Object.entries(styleControls).map(([key, id]) => [key, $(id).value]));
  if (style.legend_pos === 'none') style.legend_style = 'none';
  return normalizeStyle(type, style);
}

function writeStyle(style) {
  for (const [key, id] of Object.entries(styleControls)) $(id).value = style[key];
  if (style.legend_style === 'none') {
    $('#legend').value = 'none';
    $('#legend-style').value = 'frameless';
  }
  if (type === 'heatmap' && style.chart_subtype !== type) $('#value-labels').value = 'cell';
  if (type !== 'heatmap' && style.value_labels === 'cell') $('#value-labels').value = 'none';
}

function changeType(next) {
  if (next === type) return;
  savedStyles.set(type, readStyle());
  type = next;
  const reference = selectedFigure && referenceStyle(selectedFigure);
  writeStyle(savedStyles.get(type) || reference || normalizeStyle(type));
  updateCdfLabels();
}

function save(key, value) {
  try { localStorage.setItem('secfig.' + key, value); } catch {}
}

function notify(message) {
  const toast = $('#toast');
  clearTimeout(toastTimer);
  toast.textContent = message;
  toast.hidden = false;
  toastTimer = setTimeout(() => { toast.hidden = true; }, 3200);
}

function element(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content != null) node.textContent = content;
  return node;
}

function label(selector, str) {
  const node = $(selector);
  node.setAttribute('aria-label', str);
  node.title = str;
}

function updateTheme() {
  const dark = root.dataset.theme === 'dark';
  $('#theme use').setAttribute('href', dark ? '#i-sun' : '#i-moon');
  label('#theme', dark ? t('切换到浅色', 'Light theme') : t('切换到暗色蓝图', 'Dark blueprint'));
}

function updateLanguage() {
  root.lang = t('zh-CN', 'en');
  document.title = 'SecChart Studio · ' + t('实验数据表格一键图形化工坊', 'Experimental Data Studio') + ' | SecFig Atlas';
  strings.forEach(([node, zh]) => { node.textContent = t(zh, node.dataset.en); });
  $('#language span').textContent = t('EN', '中文');
  label('#language', t('Switch to English', '切换到中文'));
  renderAssetSource();
  label('#tabs', t('主导航', 'Main navigation'));
  label('#chart-types', t('图表类型', 'Chart type'));
  label('#width-switch', t('论文栏宽', 'Column width'));
  label('#close-library', t('关闭参考图库', 'Close library'));
  label('#venue', t('按会议筛选', 'Filter by venue'));
  label('#ref-subtype', t('按图型筛选', 'Filter by chart type'));
  label('.source-panel', t('绘图源码', 'Chart source'));
  label('#engines', t('绘图引擎', 'Plotting engine'));
  $('#search').placeholder = t('搜索论文标题、图注或作者', 'Search titles, captions or authors');
  label('#search', $('#search').placeholder);
  editor.placeholder = t('在此粘贴表格，首行为表头，首列为标签或横轴值。', 'Paste a table with headers and a first column of labels or x values.');
  if (presets.length) {
    const selected = $('#preset').value;
    $('#preset').replaceChildren(new Option(t('自定义表格', 'Custom table'), ''),
      ...presets.map(p => new Option(p[lang], p.id)));
    $('#preset').value = selected;
  }
  if ($('#venue').options.length) $('#venue').options[0].textContent = t('全部会议与期刊', 'All venues');
  updateTheme();
  showPalette();
  sampleType = null;
  updateSubtables();
  render();
}

function showPalette(palette = colors) {
  const swatches = $('#swatches');
  const shown = palette.slice(0, defaultColors.length);
  swatches.replaceChildren(...shown.map((color, i) => {
    const holder = element('label');
    const picker = element('input');
    const hex = element('span', '', color);
    picker.type = 'color';
    picker.value = color;
    picker.setAttribute('aria-label', t('颜色 ', 'Color ') + (i + 1));
    picker.oninput = () => {
      palette = [...palette];
      palette[i] = hex.textContent = picker.value.toUpperCase();
      colors = palette;
      render();
    };
    holder.append(picker, hex);
    return holder;
  }));
}

// 原始样本的测量值改作横轴，切回其他图表时恢复原题注。
let originalLabels;
function updateCdfLabels() {
  const samples = type === 'cdf' && $('#cdf-mode').value === 'samples';
  if (samples && !originalLabels) {
    originalLabels = { x: fields.xLabel.value, y: fields.yLabel.value, title: fields.title.value };
    fields.xLabel.value = originalLabels.y === 'CDF' ? originalLabels.x : originalLabels.y;
    fields.yLabel.value = 'CDF';
    if (presets.some(p => p.title === originalLabels.title)) fields.title.value = '';
  } else if (!samples && originalLabels) {
    fields.xLabel.value = originalLabels.x;
    fields.yLabel.value = originalLabels.y;
    fields.title.value = originalLabels.title;
    originalLabels = null;
  }
}

function updateTypes() {
  document.querySelectorAll('#chart-types button').forEach(b => b.setAttribute('aria-pressed', b.dataset.type === type));
  document.querySelectorAll('[data-width]').forEach(b => b.setAttribute('aria-pressed', +b.dataset.width === width));
  const bars = type.endsWith('_bar'), heat = type === 'heatmap';
  $('#bar-edge').parentElement.hidden = !bars;
  $('#line-style-mix').parentElement.hidden = type !== 'line' && type !== 'cdf';
  $('#marker-style').parentElement.hidden = heat || bars;
  $('#value-labels').parentElement.hidden = !heat && !bars;
  for (const option of $('#value-labels').options) {
    option.hidden = option.value !== 'none' && (heat !== (option.value === 'cell'));
  }
  $('#legend-style').disabled = $('#legend').value === 'none';
  if (sampleType !== type) refreshSamples();
  referenceNote();
  $('.cdf-field').hidden = type !== 'cdf';
  $('#x-caption').textContent = type === 'heatmap' ? t('行标签', 'Row label') : t('横轴', 'X axis');
  $('#y-caption').textContent = type === 'heatmap' ? t('色标', 'Scale') : t('纵轴', 'Y axis');
}

function updateSubtables(reset = false) {
  const count = tabularBlocks(editor.value).length;
  if (reset || subtableIndex >= count) subtableIndex = 0;
  $('#subtable-field').hidden = count < 2;
  $('#subtable').replaceChildren(...Array.from({ length: count }, (_, i) =>
    new Option(t('子表 ', 'Subtable ') + (i + 1) + ' / ' + count, i)));
  $('#subtable').value = subtableIndex;
}

function setEditor(str) {
  editor.value = str;
  editor.scrollTop = editor.scrollLeft = 0;
  updateLines();
  updateSubtables(true);
}

function updateLines() {
  $('#line-numbers').textContent = editor.value.split('\n').map((_, i) => i + 1).join('\n');
  $('#line-numbers').scrollTop = editor.scrollTop;
}

// 示例在编辑器内对齐数值，保留可直接复制的 CSV 分隔符。
function loadPreset(p) {
  const rows = p.data.split('\n').map(line => line.split(','));
  const sizes = rows[0].map((_, i) => Math.max(...rows.map(row => row[i].length)));
  setEditor(rows.map(row => row.map((cell, i) => i === row.length - 1 ? cell : (cell + ',').padEnd(sizes[i] + 2)).join('')).join('\n'));
  $('#preset').value = p.id;
  changeType(p.type);
  originalLabels = null;
  $('#cdf-mode').value = p.type === 'cdf' ? 'cumulative' : 'samples';
  for (const [key, field] of Object.entries(fields)) field.value = p[key];
  render();
}

function showCode() {
  const code = $('#source code');
  const python = engine === 'python';
  const ext = python ? '.py' : '.tex';
  $('#download-code span').textContent = ext;
  label('#download-code', t('下载 ', 'Download ') + ext);
  $('#source').setAttribute('aria-labelledby', engine);
  if (!current) { code.textContent = ''; return; }
  const source = python ? pythonSource(current) : pgfSource(current);
  // 只按词法着色。文本节点保留原始空格，复制和下载共用同一份源码。
  const pattern = python ? /#[^\n]*|"(?:\\.|[^"\\])*"|\b(?:import|from|as|if|for|in|else|True|False)\b/g
    : /^%[^\n]*|\\[a-zA-Z]+/gm;
  if (source.length > 60000) { code.textContent = source; return; }
  const fragment = document.createDocumentFragment();
  let pos = 0;
  for (const match of source.matchAll(pattern)) {
    const s = match[0];
    const kind = s.startsWith('"') ? 'str' : /^[#%]/.test(s) ? 'comment' : 'keyword';
    fragment.append(source.slice(pos, match.index), element('span', kind, s));
    pos = match.index + s.length;
  }
  fragment.append(source.slice(pos));
  code.replaceChildren(fragment);
}

function render(dataChanged = false) {
  updateTypes();
  const status = $('#data-status');
  let error;
  current = null;
  if (editor.value.trim()) {
    try {
      const table = parseTable(editor.value, { index: subtableIndex, type });
      if (dataChanged === true) {
        if (originalLabels) {
          originalLabels.x = table.headers[0];
        } else if (!fields.xLabel.value || fields.xLabel.value === lastHeader) {
          fields.xLabel.value = table.headers[0];
        }
      }
      lastHeader = table.headers[0];
      const m = model(table, {
        type, width, colors, style: readStyle(), font: $('#font').value,
        size: Math.min(16, Math.max(6, $('#font-size').valueAsNumber || 9)), cdfMode: $('#cdf-mode').value,
        title: fields.title.value, xLabel: fields.xLabel.value, yLabel: fields.yLabel.value,
      });
      const svg = drawChart(m);
      const palette = m.heat ? m.colors : colors;
      const swatches = $('#swatches').children;
      if (swatches.length !== Math.min(palette.length, defaultColors.length) ||
          Array.from(swatches).some((node, i) => node.textContent !== palette[i])) showPalette(palette);
      $('#chart').replaceChildren(svg);
      $('#sheet').classList.toggle('wide', width === 7);
      $('#measurement').textContent = (width === 7 ? '7.0' : '3.35') + ' in  ×  ' + m.height.toFixed(2) + ' in';
      const summary = [table.format, table.values.length + t(' 行 × ', ' rows × ') + table.headers.length + t(' 列', ' cols')];
      if (table.ignoredColumns) summary.push(t('已自动忽略 ' + table.ignoredColumns + ' 列文本列',
        'Skipped ' + table.ignoredColumns + ' text column(s)'));
      status.textContent = [...summary, ...m.table.warnings].join(' · ');
      current = m;
    } catch (err) {
      error = err.message;
    }
  }
  if (!current) {
    $('#chart').replaceChildren();
    status.textContent = error || t('等待输入', 'Awaiting data');
    $('#chart-message').textContent = error || t('粘贴实验表格或选择一组示例数据。', 'Paste a table or choose an example.');
  }
  status.classList.toggle('error', !!error);
  editor.setAttribute('aria-invalid', !!error);
  $('#chart-message').hidden = !!current;
  $('#sheet').hidden = !current;
  for (const id of ['#download-svg', '#copy-code', '#download-code']) $(id).disabled = !current;
  showCode();
}

function download(content, extension, mime) {
  const url = URL.createObjectURL(new Blob([content], { type: mime + ';charset=utf-8' }));
  const link = element('a');
  link.href = url;
  link.download = 'secchart-' + type + '.' + extension;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

async function copyCode() {
  const source = $('#source code').textContent;
  const success = t('已复制绘图源码。', 'Source copied.');
  try {
    await navigator.clipboard.writeText(source);
    notify(success);
  } catch {
    // 兼容不提供剪贴板接口的本地网络环境。
    const buffer = element('textarea', 'copy-buffer');
    buffer.value = source;
    document.body.append(buffer);
    buffer.select();
    let copied = false;
    try { copied = document.execCommand('copy'); } catch {}
    buffer.remove();
    $('#copy-code').focus();
    if (!copied) window.getSelection().selectAllChildren($('#source code'));
    notify(copied ? success : t('已选中源码，请手动复制。', 'Source selected. Copy with the keyboard.'));
  }
}

// 图库使用原始 paper_tier 判断获奖状态，保留未能识别字体的参考图。
function figureFont(f) {
  const family = f.font_info?.primary_font;
  if (families[family]) return family;
  if (family !== 'Other') return null;
  // 少数矢量字没有归入图库字体族，尝试从已识别的原始字体名还原。
  const raw = f.font_info.fonts?.[0]?.raw_name?.split('-')[0];
  const names = ['DejaVu Serif', 'Georgia', 'Verdana', 'Tahoma', 'Open Sans', 'SimSun',
    'PingFang SC', 'Comic Sans MS', 'Red Hat Text', 'Montserrat'];
  return names.find(name => name.replaceAll(' ', '') === raw);
}

// 已核对过的论文图用于旧索引回退和同图型推荐。其余旧图只按图注和标签识别。
const referenceExamples = new Map([
  ['usenix_sec-2024-duta-fig9', { chart_subtype: 'grouped_bar', frame_style: 'box_dark', grid_mode: 'none',
    bar_edge: 'black_outline', value_labels: 'inside_vertical', marker_style: 'none' }],
  ['usenix_sec-2024-wang-mingzhe-fig8', { chart_subtype: 'grouped_bar', frame_style: 'box_light',
    grid_style: 'solid', bar_edge: 'clean_flat', legend_style: 'boxed', tick_direction: 'none', marker_style: 'none' }],
  ['usenix_sec-2025-jiang-yuancheng-fig4', { chart_subtype: 'grouped_bar', frame_style: 'minimal',
    grid_mode: 'y_only', grid_style: 'solid', bar_edge: 'hatched', tick_direction: 'none', legend_style: 'none' }],
  ['acm_ccs-2026-arxiv-2608.03737-fig8', { chart_subtype: 'line', frame_style: 'box_dark',
    grid_mode: 'both', grid_style: 'solid', line_style_mix: 'mixed', legend_style: 'boxed' }],
  ['acm_ccs-2024-0001024-fig5', { chart_subtype: 'line', frame_style: 'box_dark',
    grid_mode: 'both', grid_style: 'dashdot', line_style_mix: 'solid', legend_style: 'boxed' }],
  ['acm_ccs-2026-doi-3830454.3832677-fig7', { chart_subtype: 'line', frame_style: 'box_dark',
    grid_mode: 'both', grid_style: 'dashed', line_style_mix: 'mixed', tick_direction: 'none' }],
  ['acm_ccs-2026-doi-3830454.3846793-fig5', { chart_subtype: 'line', frame_style: 'box_dark',
    grid_mode: 'both', grid_style: 'solid', line_style_mix: 'mixed', legend_style: 'none', legend_pos: 'inside' }],
  ['acm_ccs-2025-YuldoshkhujaevJ25-fig8', { chart_subtype: 'heatmap' }],
  ['acm_ccs-2024-AmjadMSG24-fig7', { chart_subtype: 'cdf', frame_style: 'box_dark', grid_mode: 'both',
    grid_style: 'solid', line_style_mix: 'mixed', legend_style: 'boxed', legend_pos: 'inside' }],
]);
const inferredTypes = [
  ['heatmap', /heat[\s_-]*maps?|confusion matrix|correlation matrix|热力图|热图/i],
  ['cdf', /\b(?:e?cdf|ccdf)s?\b|cumulative distribution|累积分布/i],
  ['box_violin', /box[\s_-]*plots?|violin|箱线图|小提琴图/i],
  ['stacked_bar', /\bstacked\b|stacked_bar|(?:latency|runtime) breakdown|堆叠/i],
  ['scatter', /scatter|散点/i],
  ['grouped_bar', /\bbars?\b|barplot|grouped_bar|histogram|safefetch|wingfuzz|flowfusion|柱状图|柱形图/i],
  ['line', /\b(?:lines?|curves?|trends?|roc|epochs?)\b|over time|as a function of|lineplot|折线图|曲线/i],
];

function referenceStyle(f) {
  const hint = [f.caption, ...(f.tags || [])].join(' ');
  const sample = referenceExamples.get(f.figure_id);
  const subtype = f.chart_style?.chart_subtype;
  const kind = styleValues.chart_subtype.includes(subtype) ? subtype
    : sample?.chart_subtype || inferredTypes.find(([, re]) => re.test(hint))?.[0] || 'mixed';
  const inferred = {};
  if (kind === 'line' || kind === 'cdf') {
    Object.assign(inferred, { frame_style: 'box_dark', grid_mode: 'both', line_style_mix: 'mixed' });
    if (/hollow|open (?:circles?|markers?)/i.test(hint)) inferred.marker_style = 'hollow';
  } else if (kind.endsWith('_bar')) {
    if (/safefetch/i.test(hint)) Object.assign(inferred, { frame_style: 'box_dark', grid_mode: 'none', bar_edge: 'black_outline', value_labels: 'inside_vertical' });
    if (/wingfuzz/i.test(hint)) Object.assign(inferred, { frame_style: 'box_light', grid_style: 'solid', legend_style: 'boxed' });
    if (/flowfusion|hatch|striped/i.test(hint)) inferred.bar_edge = 'hatched';
  }
  return normalizeStyle(kind, inferred, sample?.chart_subtype === kind ? sample : null, f.chart_style);
}

function referenceSettings(f) {
  const colors = defaultColors.map((fallback, i) => {
    const hex = f.palette?.[i]?.hex;
    return /^#[\da-f]{6}$/i.test(hex) ? hex.toUpperCase() : fallback;
  });
  return { style: referenceStyle(f), colors, font: figureFont(f) || null };
}

function recommendedFigures(figures, kind, selected) {
  const candidates = figures.filter(f => (f.subtype || referenceStyle(f).chart_subtype) === kind);
  // 图注直接说明图型的记录优先，避免把只提到某条基准线的图当作折线图推荐。
  const evidence = {
    line: /line (?:chart|plot)|\bcurves\b|over time/i, scatter: /scatter ?plots?/i,
    heatmap: /\bheatmaps?\b/i, cdf: /\bcdf\b/i,
    grouped_bar: /\bbars?\b/i, stacked_bar: /stacked|(?:latency|runtime) breakdown/i,
  }[kind];
  const rank = f => (selected === f ? 1000 : 0) + (referenceExamples.has(f.figure_id) ? 200 : 0)
    + (f.venue_tier === 'big4' ? 100 : 0) + (evidence?.test(f.caption) ? 25 : 0) + (f.quality_score || 0);
  candidates.sort((a, b) => rank(b) - rank(a));
  const seen = new Set();
  const unique = [], repeated = [];
  for (const f of candidates) {
    const id = f.paper_id || f.figure_id;
    (seen.has(id) ? repeated : unique).push(f);
    seen.add(id);
    if (unique.length === 4) break;
  }
  return unique.concat(repeated).slice(0, 4);
}

const subtypeLabel = kind => $('#ref-subtype').querySelector('option[value="' + kind + '"]').textContent;

function refreshSamples() {
  sampleType = type;
  if ($('#match-type').checked) $('#ref-subtype').value = type;
  $('#samples').replaceChildren(...recommendedFigures(figures, type, selectedFigure).map(f => referenceCard(f, true)));
}

function referenceNote() {
  for (const button of $('#samples').children) {
    button.setAttribute('aria-pressed', selectedFigure?.figure_id === button.dataset.id);
  }
  const note = $('#reference-note');
  note.hidden = !selectedFigure;
  if (!selectedFigure) return;
  const f = selectedFigure;
  const kind = referenceStyle(f).chart_subtype;
  const font = figureFont(f);
  const heading = element('strong', '', f.venue_name + ' ' + f.year + ' · Fig. ' + f.figure_number + ' · ' + subtypeLabel(kind));
  if (kind !== type && chartTypes.includes(kind)) {
    const sync = element('button', '', t('切换至', 'Switch to ') + subtypeLabel(kind));
    sync.id = 'sync-type';
    sync.onclick = () => { changeType(kind); writeStyle(referenceStyle(f)); render(); };
    heading.append(sync);
  }
  const option = id => $(id).selectedOptions[0].textContent;
  const details = [option('#frame-style'), option('#grid-mode')];
  if ($('#grid-mode').value !== 'none') details.push(option('#grid'));
  if (type.endsWith('_bar')) details.push(option('#bar-edge'));
  if (type === 'line' || type === 'cdf') details.push(option('#line-style-mix'));
  if (!$('#marker-style').parentElement.hidden) details.push($('#marker-style').value === 'none' ?
    t('无标记', 'No markers') : option('#marker-style') + t('标记', ' markers'));
  if (!$('#value-labels').parentElement.hidden && $('#value-labels').value !== 'none') details.push(option('#value-labels'));
  const box = $('#legend-style').value === 'boxed' ? t('细框', 'boxed') : t('无框', 'frameless');
  details.push($('#legend').value === 'none' ? t('无图例', 'No legend') :
    option('#legend') + t('', ' ') + box + t('图例', ' legend'));
  details.push($('#tick-direction').value === 'none' ? t('无刻度线', 'No ticks') : option('#tick-direction') + t('刻度', ' ticks'));
  details.push(font ? $('#font').value : t('主字体未识别，沿用当前字体', 'Unidentified font, current family retained'));
  note.replaceChildren(heading, details.join(' · '));
  note.title = f.title;
}

function applyReference(f, sync = false) {
  const settings = referenceSettings(f);
  selectedFigure = f;
  const kind = settings.style.chart_subtype;
  if (sync && chartTypes.includes(kind)) changeType(kind);
  savedStyles.clear();
  colors = settings.colors;
  const font = settings.font;
  if (font && !families[font]) {
    families[font] = [font, ...families[f.font_info.font_style === 'serif' ? 'Times / Nimbus Roman' : defaultFont]];
    $('#font').add(new Option(font, font));
  }
  if (font) $('#font').value = font;
  writeStyle(settings.style);
  showPalette();
  refreshSamples();
  library.close();
  render();
  notify(t('已应用参考样式，保留当前数据。', 'Reference style applied. Your data is unchanged.'));
}

function referenceCard(f, compact = false) {
  const card = element('button', compact ? '' : 'reference');
  card.dataset.id = f.figure_id;
  card.dataset.subtype = f.subtype;
  card.setAttribute('aria-pressed', selectedFigure === f);
  card.title = f.venue_name + ' ' + f.year + ' · Fig. ' + f.figure_number + '\n' + f.title + '\n' + f.caption;
  card.setAttribute('aria-label', subtypeLabel(f.subtype) + ' · ' + card.title);
  card.onclick = () => applyReference(f);
  const image = element('img');
  image.loading = 'lazy';
  image.alt = '';
  image.referrerPolicy = 'no-referrer';
  bindImageFallback(image, f.thumb_path);
  image.onload = () => { image.alt = ''; };
  image.onerror = () => { image.alt = t('暂无缩略图', 'No thumbnail'); };
  card.append(image);
  if (compact) return card;
  const info = element('span', 'ref-info');
  info.append(element('b', '', f.venue_name + ' ' + f.year));
  if (f.paper_tier === 'best_paper') {
    const award = svgNode(info, 'svg', { class: 'icon', 'aria-label': t('论文奖', 'Paper award'), role: 'img' });
    svgNode(award, 'use', { href: '#i-award' });
  }
  info.append('Fig. ' + f.figure_number);
  const style = element('span', 'ref-style', subtypeLabel(f.subtype) + ' · ' + (figureFont(f) || t('沿用当前字体', 'Keep current font')));
  const palette = element('span', 'mini-palette');
  for (const { hex } of f.palette || []) {
    const chip = element('i');
    chip.style.backgroundColor = hex;
    palette.append(chip);
  }
  style.append(palette);
  card.append(info, element('span', 'ref-title', f.title), style);
  return card;
}

function filterFigures(append = false) {
  const venue = $('#venue').value;
  const subtype = $('#ref-subtype').value;
  const best = $('#best').getAttribute('aria-pressed') === 'true';
  const terms = $('#search').value.trim().toLowerCase().split(/\s+/);
  const list = figures.filter(f => (!subtype || subtype === f.subtype) &&
    (!venue || f.venue === venue) && (!best || f.paper_tier === 'best_paper') &&
    terms.every(word => f.searchText.includes(word)));
  $('#matches').textContent = list.length;
  const results = $('#results');
  if (!append) {
    results.replaceChildren();
    $('.ref-scroll').scrollTop = 0;
    limit = 12;
  } else limit += 12;
  results.append(...list.slice(limit - 12, limit).map(f => referenceCard(f)));
  if (!list.length) results.append(element('p', '', t('未找到参考图，请调整检索条件。', 'No matching figures. Try another filter.')));
  $('#more').hidden = list.length <= limit;
}

async function fetchJSON(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

async function loadReferences() {
  const open = $('#references');
  open.disabled = true;
  try {
    const index = await fetchJSON('./data/figures.json');
    await initAssetLoader(index.figures[0]?.thumb_path);
    figures = index.figures.filter(f => f.visual_pattern === 'data_chart');
    const venues = new Map();
    for (const f of figures) {
      venues.set(f.venue, f.venue_name);
      f.subtype = referenceStyle(f).chart_subtype;
      f.searchText = [f.title, f.caption, f.venue_name, f.figure_id, f.font_info?.primary_font, ...(f.authors || [])].join(' ').toLowerCase();
    }
    figures.sort((a, b) => b.quality_score - a.quality_score);
    const ref = new URLSearchParams(location.search).get('ref');
    const match = ref && figures.find(f => f.figure_id === ref);
    refreshSamples();
    $('#venue').replaceChildren(new Option(t('全部会议与期刊', 'All venues'), ''),
      ...[...venues].map(([id, name]) => new Option(name, id)));
    $('#references .count').textContent = figures.length;
    open.onclick = () => { filterFigures(); library.showModal(); $('#search').focus(); };
    if (match) applyReference(match, true);
    else if (ref) notify(t('未找到对应的实验数据图，请重新选择参考图。', 'Chart not found. Choose another reference.'));
  } catch {
    $('#references .count').textContent = t('重试', 'Retry');
    open.onclick = loadReferences;
    notify(t('参考图库加载失败，可点击重试。', 'Reference library failed to load. Click to retry.'));
  } finally {
    open.disabled = false;
  }
}

async function start() {
  for (const font of Object.keys(families)) $('#font').add(new Option(font, font));
  updateLanguage();
  try {
    presets = await fetchJSON(presetsPath);
    $('#preset').disabled = false;
    updateLanguage();
    if (!editor.value) loadPreset(presets[0]);
  } catch {
    $('#preset').replaceChildren(new Option(t('暂无示例', 'Examples unavailable')));
    notify(t('示例未能加载，仍可粘贴表格。', 'Examples unavailable. You can still paste data.'));
  }
  // 等示例初始化完毕再处理画廊链接，避免异步加载覆盖已同步的图型。
  loadReferences();
}

function bindStudio() {
  $('#language').onclick = () => {
    lang = t('en', 'zh');
    save('lang', lang);
    updateLanguage();
  };
  $('#theme').onclick = () => {
    root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
    save('theme', root.dataset.theme);
    updateTheme();
  };
  $('#preset').onchange = e => {
    const choice = presets.find(p => p.id === e.target.value);
    if (choice) loadPreset(choice);
    else $('#clear-data').click();
  };
  $('#clear-data').onclick = () => {
    originalLabels = null;
    $('#preset').value = '';
    setEditor('');
    for (const field of Object.values(fields)) field.value = '';
    $('#cdf-mode').value = 'samples';
    updateCdfLabels();
    render();
    editor.focus();
  };
  editor.onscroll = () => { $('#line-numbers').scrollTop = editor.scrollTop; };
  $('#subtable').onchange = e => {
    subtableIndex = Number(e.target.value);
    render(true);
  };
  let replacingTable = false;
  editor.onbeforeinput = () => {
    replacingTable = editor.selectionStart === 0 && editor.selectionEnd === editor.value.length;
  };
  editor.oninput = e => {
    const example = presets.find(p => p.id === $('#preset').value);
    $('#preset').value = '';
    updateLines();
    updateSubtables(replacingTable || e.data?.replace(/\r\n?/g, '\n') === editor.value);
    replacingTable = false;
    if (example && !editor.value.startsWith(example.data.split(',')[0])) {
      for (const [key, field] of Object.entries(fields)) if (field.value === example[key]) field.value = '';
      if (originalLabels) {
        originalLabels.title = originalLabels.y = '';
        fields.yLabel.value = 'CDF';
      }
    }
    render(true);
  };
  $('#chart-types').onclick = e => {
    const button = e.target.closest('[data-type]');
    if (!button || type === button.dataset.type) return;
    changeType(button.dataset.type);
    render();
  };
  $('#width-switch').onclick = e => {
    const button = e.target.closest('[data-width]');
    if (button) { width = Number(button.dataset.width); render(); }
  };
  $('#reset-style').onclick = () => {
    colors = [...defaultColors];
    selectedFigure = null;
    width = 3.35;
    $('#font-size').value = '9';
    $('#font').value = defaultFont;
    savedStyles.clear();
    writeStyle(normalizeStyle(type));
    showPalette();
    refreshSamples();
    render();
  };
  $('#cdf-mode').oninput = () => { updateCdfLabels(); render(); };
  for (const control of [$('#font-size'), $('#font'), ...Object.values(styleControls).map($), ...Object.values(fields)]) {
    control.oninput = () => {
      if (control.id === 'grid-mode' || control.id === 'grid') {
        const other = control.id === 'grid-mode' ? $('#grid') : $('#grid-mode');
        if (control.value === 'none') other.value = 'none';
        else if (other.value === 'none') other.value = other.id === 'grid' ? 'dashed' : 'y_only';
      }
      render();
    };
  }
  $('#font-size').onchange = e => { e.target.value = Math.min(16, Math.max(6, e.target.valueAsNumber || 9)); render(); };
  $('#search').oninput = $('#venue').onchange = () => filterFigures();
  $('#match-type').onchange = e => {
    $('#ref-subtype').value = e.target.checked ? type : '';
    filterFigures();
  };
  $('#ref-subtype').onchange = e => {
    $('#match-type').checked = e.target.value === type;
    filterFigures();
  };
  $('#best').onclick = e => {
    const button = e.currentTarget;
    button.setAttribute('aria-pressed', button.getAttribute('aria-pressed') !== 'true');
    filterFigures();
  };
  $('#more').onclick = () => filterFigures(true);
  $('#close-library').onclick = () => library.close();
  library.onclick = e => {
    if (e.target === library && !library.matches(':hover')) library.close();
  };
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  for (const tab of tabs) {
    tab.onclick = () => {
      engine = tab.id;
      tabs.forEach(node => {
        node.tabIndex = node === tab ? 0 : -1;
        node.setAttribute('aria-selected', node === tab);
      });
      showCode();
      $('#source').scrollTop = $('#source').scrollLeft = 0;
    };
    tab.onkeydown = e => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
      e.preventDefault();
      const next = e.key === 'Home' ? tabs[0] : e.key === 'End' ? tabs[1] : tabs.find(n => n !== tab);
      next.focus();
      next.click();
    };
  }
  $('#download-svg').onclick = () => download(new XMLSerializer().serializeToString($('#chart svg')), 'svg', 'image/svg+xml');
  $('#copy-code').onclick = copyCode;
  $('#download-code').onclick = () => download($('#source code').textContent, engine === 'python' ? 'py' : 'tex', 'text/plain');
}

if (doc) {
  initRankingNav();
  bindStudio();
  start();
}

export { tabularBlocks, readTabular, parseTable, model, referenceStyle, referenceSettings, recommendedFigures,
  drawChart, pythonSource, pgfSource };
