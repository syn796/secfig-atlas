import {
  createSearch, DEFAULT_FILTERS, readFilters, writeFilters, withFigureMetadata,
  PAPER_TIERS, VENUE_TIERS, VISUAL_PATTERNS,
} from './search.js';
import { createGallery, icon } from './gallery.js';
import { initAssetLoader, renderAssetSource } from './asset_loader.js';

const $ = selector => document.querySelector(selector);
const form = $('#filters');
const grid = $('#gallery');
const root = document.documentElement;

// 未生成索引时仍能查看完整的筛选维度，加载后以索引中的目录为准。
const venues = {
  usenix_sec: 'USENIX Security', ndss: 'NDSS', ieee_sp: 'IEEE S&P', acm_ccs: 'ACM CCS',
  popets: 'PoPETs', iacr_eprint: 'IACR ePrint', ieee_tifs: 'IEEE TIFS', ieee_tdsc: 'IEEE TDSC',
  eurosp: 'EuroS&P', acsac: 'ACSAC', raid: 'RAID', asiaccs: 'AsiaCCS',
};
// 方向沿用原索引的标识，工坊仍可据此选择模板。
const domains = {
  threat_model: { zh: '威胁模型', en: 'Threat models' },
  attack_flow: { zh: '攻击链', en: 'Attack chains' },
  system_arch: { zh: '系统防御', en: 'System defense' },
  protocol_seq: { zh: '密码协议', en: 'Cryptographic protocols' },
  analysis_pipeline: { zh: '分析与模糊测试', en: 'Analysis & fuzzing' },
  llm_ai_sec: { zh: 'LLM 与 AI 安全', en: 'LLM & AI security' },
  hardware_sidechannel: { zh: '硬件与侧信道', en: 'Hardware & side channels' },
  empirical_measurement: { zh: '实证测量', en: 'Empirical measurement' },
};
const patternNotes = {
  conceptual: ['并排画出两种方案，突出假设或思路的差异。', 'Place approaches side by side to show how their assumptions differ.'],
  framework: ['画出系统全貌，标明参与方和信任边界。', 'Map the system, its participants and the boundaries of trust.'],
  pipeline: ['用箭头串起攻击或分析的各个步骤。', 'Trace inputs through each stage of an analysis or attack.'],
  architecture: ['放大一个组件，展示内部模块、接口和连接。', 'Zoom into a component to show its modules and interfaces.'],
  sequence: ['每列代表一个参与方，按时间顺序画出消息往返。', 'Give each participant a column and show messages in time order.'],
  taxonomy: ['用树状图整理类别，用矩阵对照方案。', 'Group categories in a tree or compare features in a matrix.'],
  data_chart: ['用柱形比较数值，用折线看趋势，用散点看分布。', 'Use bars to compare values, lines for trends and dots for distributions.'],
};
const layouts = {
  single_column: ['单栏', 'Single column'], double_column: ['双栏通栏', 'Double column'],
  full_page: ['整页', 'Full page'],
};
const hues = {
  blue: ['蓝', 'Blue', '#2c69df'], teal: ['青', 'Teal', '#12acae'], amber: ['琥珀', 'Amber', '#eea225'],
  red: ['红', 'Red', '#e35454'], purple: ['紫', 'Purple', '#8662d8'],
  green: ['绿', 'Green', '#289e64'], neutral: ['中性', 'Neutral', '#8692a6'],
};

function readPreference(key) {
  try { return localStorage.getItem('secfig.' + key); } catch { return null; }
}
function savePreference(key, value) {
  try { localStorage.setItem('secfig.' + key, value); } catch {}
}

let lang = readPreference('lang') === 'en' ? 'en' : 'zh';
const t = (zh, en) => lang === 'zh' ? zh : en;
const format = value => value.toLocaleString(t('zh-CN', 'en-US'));
const emptyCatalog = {
  schema_version: '1.0.0',
  figures: [],
  venues: Object.fromEntries(Object.entries(venues).map(([id, short]) => [id, { short }])),
  categories: domains,
};
let catalog = emptyCatalog;
let byId = new Map();
let search = createSearch(catalog);
let filters = readFilters(location.search, catalog);
const savedView = () => new URLSearchParams(location.search).get('saved') === '1';
let savedOnly = savedView();
let status = 'loading';
const references = new Set();

const toastElement = $('#toast');
let toastTimer;
function toast(message) {
  const el = toastElement;
  clearTimeout(toastTimer);
  // 原生对话框处于顶层，提示也要放进当前对话框。
  (document.querySelector('dialog[open]') ?? document.body).append(el);
  el.textContent = message;
  el.hidden = false;
  toastTimer = setTimeout(() => { el.hidden = true; }, 2400);
}

async function copy(text, message) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // 局域网的普通 HTTP 页面可能没有异步剪贴板接口。
    const field = document.createElement('textarea');
    const active = document.activeElement;
    field.value = text;
    field.className = 'copy-buffer';
    (document.querySelector('dialog[open]') ?? document.body).append(field);
    field.select();
    let copied = false;
    try { copied = document.execCommand('copy'); } catch {}
    field.remove();
    active?.focus({ preventScroll: true });
    if (!copied) return toast(t('无法访问剪贴板，请手动复制', 'Clipboard unavailable. Please copy manually.'));
  }
  toast(message);
}

function selectedFigures() {
  return [...references].map(id => byId.get(id)).filter(Boolean);
}

function onReferenceChange() {
  savePreference('references', JSON.stringify([...references]));
  $('#saved-count').textContent = format(references.size);
  gallery.syncReferences();
  if (savedOnly) renderResults();
}

function setReferenceIds(ids) {
  // 画廊持有同一个集合，原地替换内容以保持双向同步。
  const validIds = [...ids].filter(id => byId.has(id));
  references.clear();
  for (const id of validIds) references.add(id);
  onReferenceChange();
}

// 工坊可以直接替换 openStudio，也可以注册 window.SecFigStudio.open。
let studioReady;
async function openStudio(figures = selectedFigures(), options = {}) {
  const app = window.SecFigApp;
  if (!window.SecFigStudio?.open && app.openStudio === openStudio) {
    studioReady ??= new Promise(resolve => {
      const script = document.importNode($('#studio-module').content.querySelector('script'), true);
      script.onload = script.onerror = () => resolve();
      document.head.append(script);
    });
    await studioReady;
  }
  if (app.openStudio !== openStudio) return app.openStudio(figures, options);
  if (window.SecFigStudio?.open) return window.SecFigStudio.open(figures, options);
  toast(t('蓝图工坊尚未接入，仍可在画廊中收藏和对比配图。',
    'Blueprint Studio is not installed. You can still save and compare figures.'));
  return false;
}
window.SecFigApp = {
  getSelectedReferenceFigures: selectedFigures,
  getAllFigures: () => catalog.figures.slice(),
  getCatalogMeta: () => ({ venues: catalog.venues, categories: catalog.categories }),
  setReferenceIds,
  addReferenceIds: ids => setReferenceIds([...references, ...ids]),
  removeReferenceId: id => setReferenceIds([...references].filter(savedId => savedId !== id)),
  openStudio,
};

window.addEventListener('secfig:open-studio', event => {
  const { detail } = event;
  if (window.SecFigStudio?.open) {
    // 工坊加载后也会监听此事件。带选项时由这里接管，避免重复打开并丢失选项。
    if (detail?.options === undefined) return;
    event.stopImmediatePropagation();
  }
  const wrapped = detail && ['selectedFigures', 'figures', 'options'].some(key => Object.hasOwn(detail, key));
  const figures = wrapped ? detail.selectedFigures ?? detail.figures : detail ?? undefined;
  window.SecFigApp.openStudio(figures, detail?.options);
}, { capture: true });

function categoryName(id) {
  return catalog.categories[id]?.[lang] || id || t('未标注', 'Unspecified');
}
function patternName(id, compact = false) {
  if (!id) return t('全部', 'All');
  const pattern = VISUAL_PATTERNS[id];
  return t(compact ? pattern.short : pattern.zh, pattern.en);
}
function layoutName(id) {
  return t(...(layouts[id] ?? layouts.double_column));
}
const gallery = createGallery({
  t, toast, copy, categoryName, patternName, layoutName, references, onReferenceChange,
  venueName: figure => catalog.venues[figure.venue]?.short || figure.venue_name,
});

function label(el, text) {
  el.title = text;
  el.setAttribute('aria-label', text);
}
function updateTheme() {
  const dark = root.dataset.theme === 'dark';
  $('#theme use').setAttribute('href', dark ? '#i-sun' : '#i-moon');
  label($('#theme'), dark ? t('切换到浅色', 'Light theme') : t('切换到暗色蓝图', 'Dark blueprint'));
}

function options(name, title, choices, placeholder) {
  const select = form.elements[name];
  select.setAttribute('aria-label', title);
  select.replaceChildren(...choices.map(([key, text]) => new Option(text, key)));
  if (placeholder) select.prepend(new Option(placeholder, ''));
}

function radioGroup(container, name, choices) {
  const fieldset = $(container);
  fieldset.replaceChildren(fieldset.querySelector('legend'));
  for (const [key, [zh, en, color]] of Object.entries({ '': [ '全部', 'All' ], ...choices })) {
    const caption = t(zh, en);
    const item = document.createElement('label');
    const radio = document.createElement('input');
    radio.type = 'radio';
    radio.name = name;
    radio.value = key;
    radio.setAttribute('aria-label', caption);
    const chip = document.createElement('span');
    if (color) {
      chip.style.setProperty('--hue', color);
      item.title = caption;
    } else {
      chip.textContent = caption;
    }
    item.append(radio, chip);
    fieldset.append(item);
  }
}

function populateTiers() {
  const all = { icon: 'grid', label: ['全部', 'All'] };
  $('#paper-tiers').innerHTML = Object.entries({ '': all, ...PAPER_TIERS }).map(([id, tier]) => {
    const name = t(...tier.label);
    const hint = id === 'spotlight'
      ? 'Spotlight · Honorable Mention / Distinguished Artifact / Artifact Evaluated'
      : name;
    return `<label data-paper-tier="${id}" title="${hint}">
      <input type="radio" name="paper_tier" value="${id}">
      <span class="tier-chip">${icon(tier.icon)}
        <span class="tier-name">${name}</span><span class="tier-short">${t(...(tier.short ?? tier.label))}</span>
        <span class="counter"></span>
      </span>
    </label>`;
  }).join('');
  options('venue_tier', $('#venue-tier-title').textContent,
    Object.entries(VENUE_TIERS).map(([id, name]) => [id, t(...name)]), t('全部层级', 'All tiers'));
}

function updateTiers(counts) {
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  for (const input of form.elements.paper_tier) {
    const id = input.value;
    const name = id ? t(...PAPER_TIERS[id].label) : t('全部', 'All');
    const value = status === 'loading' ? '—' : format(id ? counts[id] ?? 0 : total);
    input.setAttribute('aria-label', name + t(` · ${value} 张配图`, ` · ${value} figures`));
    input.parentElement.querySelector('.counter').textContent = value;
  }
}

function populatePatterns() {
  const ids = Object.keys(VISUAL_PATTERNS);
  const buttons = ['', ...ids].map(id =>
    `<button type="button" class="pattern-chip" data-pattern="${id}" title="${patternName(id)}">
      ${icon(id || 'grid')}<span>${patternName(id, true)}</span><span class="counter"></span>
    </button>`);
  // 窄屏或计数位数较多时整组换行，避免最后一个按钮单独占一行。
  $('#pattern-chips').innerHTML = [buttons.slice(0, 4), buttons.slice(4)]
    .map(group => `<div>${group.join('')}</div>`).join('');
  $('#pattern-legend').innerHTML = ids.map(id =>
    `<article><div class="pattern-sketch">${icon(id)}</div>
      <h3>${patternName(id)}</h3><p>${t(...patternNotes[id])}</p></article>`).join('');
}

function updatePatterns(counts) {
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  for (const button of document.querySelectorAll('#pattern-chips button')) {
    const id = button.dataset.pattern;
    const count = id ? counts[id] ?? 0 : total;
    const value = status === 'loading' ? '—' : format(count);
    button.setAttribute('aria-pressed', filters.visual_pattern === id);
    button.setAttribute('aria-label', `${patternName(id)} · ${value}`);
    button.querySelector('.counter').textContent = value;
  }
}

function populateFilters() {
  populateTiers();
  options('venue', t('会议与期刊', 'Venue'),
    Object.entries(catalog.venues).map(([id, info]) => [id, info.short || info.name || id]),
    t('会议 / 期刊', 'All venues'));
  const years = new Set(catalog.figures.map(f => f.year));
  if (filters.year) years.add(+filters.year);
  options('year', t('年份', 'Year'), [...years].sort((a, b) => b - a).map(y => [y, y]), t('全部年份', 'All years'));
  options('category', t('研究方向', 'Security domain'),
    Object.keys(catalog.categories).map(id => [id, categoryName(id)]), t('全部研究方向', 'All domains'));
  options('sort', t('排序', 'Sort'), [
    ['quality', t('质量分优先', 'Top quality')],
    ['paper_tier', t('荣誉分级优先（Best Paper 置顶）', 'Honors (Best Paper first)')],
    ['year', t('最新年份', 'Newest first')],
    ['figure', t('图号顺序', 'Figure number')],
  ]);
  radioGroup('#layouts', 'layout', layouts);
  radioGroup('#hues', 'hue', hues);
  syncForm();
}

function syncForm() {
  for (const [key, value] of Object.entries(filters)) {
    if (key === 'visual_pattern') continue;
    const control = form.elements[key];
    // 给单选组赋空字符串不能可靠选中“全部”，重置与历史导航都显式同步选中项。
    if (control instanceof RadioNodeList) {
      for (const radio of control) radio.checked = radio.value === value;
    } else if (typeof value === 'boolean') control.checked = value;
    else control.value = value;
  }
}

function renderShell() {
  root.lang = t('zh-CN', 'en');
  for (const el of document.querySelectorAll('[data-en]')) {
    el.dataset.zh ??= el.textContent;
    el.textContent = t(el.dataset.zh, el.dataset.en);
  }
  document.title = 'SecFig Atlas · ' + $('h1').textContent;
  $('#tabs').setAttribute('aria-label', t('主导航', 'Main navigation'));
  $('#language span').textContent = t('EN', '中文');
  label($('#language'), t('Switch to English', '切换到中文'));
  label($('#studio'), t('蓝图工坊', 'Blueprint Studio'));
  renderAssetSource();
  updateTheme();
  $('#q').placeholder = t('搜索论文、作者、图注、标签或会议…', 'Search titles, authors, captions, tags or venues…');
  $('#q').setAttribute('aria-label', t('搜索配图', 'Search figures'));
  label($('#grid-view'), t('网格视图', 'Grid view'));
  label($('#list-view'), t('列表视图', 'List view'));
  label($('#clear'), t('重置筛选', 'Reset filters'));
  $('#saved-count').textContent = format(references.size);
  const figures = catalog.figures;
  const numbers = [
    catalog.total_figures ?? figures.length,
    catalog.total_papers ?? new Set(figures.map(f => f.paper_id)).size,
    new Set(figures.map(f => f.venue)).size,
  ];
  document.querySelectorAll('.stats dd').forEach((el, i) => {
    el.textContent = status === 'loading' ? '—' : format(numbers[i]);
  });
  const date = new Date(catalog.generated_at);
  $('#edition').textContent = Number.isFinite(date.getTime())
    ? t('索引更新于 ', 'Index updated ') + date.toLocaleDateString(root.lang) + '  ·  v' + catalog.schema_version
    : '';
  populatePatterns();
  populateFilters();
  renderResults();
}

const emptyArt = `<svg class="empty-art" viewBox="0 0 132 90" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">
  <path d="M7 72h118M21 15v63m88-63v63M9 31h114" opacity=".35" stroke-dasharray="3 4"/>
  <path d="M16 31h10m-5-5v10m83 36h10m-5-5v10M95 14h8m-4-4v8" opacity=".7"/>
  <g transform="rotate(-12 61 43)"><rect x="34" y="15" width="46" height="56" rx="3" fill="var(--tint)" stroke-width="1.5"/></g>
  <path d="M49 10h29l12 12v49H49z" fill="var(--surface)" stroke-width="1.8"/>
  <path d="M78 10v13h12M57 30h23m-23 6h17m-17 6h9" stroke-width="1.5"/>
  <path d="M57 50h11v11H57z" fill="var(--tint)"/>
  <circle cx="85" cy="57" r="15" stroke-width="2.5" fill="var(--tint)"/>
  <path d="m96 68 11 11" stroke-width="5"/><path d="M78 57h14m-7-7v14" stroke-width="2"/>
</svg>`;

function showEmpty() {
  const noIndex = status !== 'ready' || !catalog.figures.length;
  let title, description, action, onClick;
  if (noIndex) {
    title = status === 'error' ? t('无法加载配图索引', 'Unable to load the figure index')
      : t('暂无收录配图', 'No figures indexed yet');
    description = status === 'error'
      ? t('请检查 data/figures.json 的路径和内容，确认本地 HTTP 服务已启动。', 'Check data/figures.json and make sure your HTTP server is running.')
      : t('在仓库根目录用 data/papers.jsonl 生成 data/figures.json，再启动本地服务。',
        'From the repository root, build data/figures.json from data/papers.jsonl and start the server.');
    if (status === 'missing') title = t('尚未生成配图索引', 'Figure index not found');
    action = t('重新加载', 'Reload index');
    onClick = loadIndex;
  } else if (savedOnly && !references.size) {
    title = t('还没有参考图', 'No references yet');
    description = t('点击配图右上角的书签，将它加入蓝图参考。', 'Use the bookmark on a figure to save it as a reference.');
    action = t('浏览配图', 'Browse gallery');
    onClick = () => setSaved(false);
  } else {
    title = t('没有匹配的配图', 'No matching figures');
    description = t('试试其他关键词，或减少筛选条件。', 'Try another search or remove a filter.');
    action = t('重置筛选', 'Reset filters');
    onClick = resetFilters;
  }
  grid.innerHTML = `<div class="empty">${emptyArt}<h3>${title}</h3><p>${description}</p>
    ${noIndex ? `<div class="commands"><code>uv run python -m pipeline.build_index<br>uv run python -m http.server 8000 --bind 127.0.0.1</code>
      <button class="plain square" type="button" aria-label="${t('复制命令', 'Copy commands')}">${icon('copy')}</button></div>` : ''}
    <button class="outline empty-action" type="button">${icon(noIndex ? 'reset' : 'arrow')}${action}</button></div>`;
  $('.empty-action').onclick = onClick;
  const copyButton = $('.commands button');
  if (copyButton) copyButton.onclick = () => copy($('.commands code').innerText, t('已复制命令', 'Commands copied'));
}

function renderResults() {
  $('#browse').setAttribute('aria-pressed', !savedOnly);
  $('#saved').setAttribute('aria-pressed', savedOnly);
  const counts = {};
  const tierCounts = {};
  const items = search(filters, { saved: savedOnly ? references : null, counts, tierCounts });
  updateTiers(tierCounts);
  updatePatterns(counts);
  const title = savedOnly ? t('我的参考', 'References') : t('全部配图', 'All figures');
  const active = Object.keys(filters).some(k => k !== 'sort' && filters[k] !== DEFAULT_FILTERS[k]);
  const name = active && !savedOnly ? t('筛选结果', 'Results') : title;
  $('#results-title').innerHTML = `${name}<span class="counter">${format(items.length)}</span>`;
  $('#clear').hidden = !active;
  const count = ['award', 'artifact', 'layout', 'hue'].filter(k => filters[k]).length;
  $('#advanced-count').hidden = !count;
  $('#advanced-count').textContent = count;
  for (const select of form.querySelectorAll('select')) {
    select.parentElement.classList.toggle('filtered', Boolean(filters[select.name]));
    select.title = select.selectedOptions[0]?.text || '';
  }
  form.elements.sort.title = form.elements.sort.selectedOptions[0].text;
  grid.setAttribute('aria-busy', status === 'loading');
  gallery.render(items);
  if (status === 'loading') {
    grid.innerHTML = '<div class="placeholder skeleton"></div>'.repeat(4);
  } else if (!items.length) {
    showEmpty();
  }
}

function setSaved(value) {
  savedOnly = value;
  applyFilters();
}

function applyFilters(replace = false) {
  const url = writeFilters(filters, new URL(location.href));
  if (savedOnly) url.searchParams.set('saved', '1');
  else url.searchParams.delete('saved');
  if (url.href !== location.href) {
    history[replace ? 'replaceState' : 'pushState'](null, '', url);
  }
  renderResults();
}

function resetFilters() {
  filters = { ...DEFAULT_FILTERS };
  syncForm();
  applyFilters();
}

form.addEventListener('submit', event => event.preventDefault());
function changeFilter({ target }) {
  const key = target.name;
  if (!Object.hasOwn(filters, key)) return;
  filters[key] = target.type === 'checkbox' ? target.checked : target.value;
  applyFilters(key === 'q');
}
form.addEventListener('input', changeFilter);
form.elements.sort.addEventListener('input', changeFilter);
$('#pattern-chips').addEventListener('click', event => {
  const button = event.target.closest('[data-pattern]');
  if (!button || filters.visual_pattern === button.dataset.pattern) return;
  filters.visual_pattern = button.dataset.pattern;
  applyFilters();
});
window.addEventListener('popstate', () => {
  savedOnly = savedView();
  filters = readFilters(location.search, catalog);
  populateFilters();
  renderResults();
});
document.addEventListener('keydown', event => {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.isComposing ||
      event.target.matches('input:not([type="checkbox"],[type="radio"]),textarea,[contenteditable]') || $('dialog[open]')) return;
  event.preventDefault();
  $('#q').focus();
  $('#q').select();
});

$('#studio').onclick = () => {
  const figures = selectedFigures();
  return window.SecFigApp.openStudio(figures, { openCompare: figures.length > 0 });
};
$('#browse').onclick = () => setSaved(false);
$('#saved').onclick = () => setSaved(true);
for (const button of [$('#advanced'), $('#pattern-guide')]) {
  button.onclick = () => {
    const panel = document.getElementById(button.getAttribute('aria-controls'));
    panel.hidden = !panel.hidden;
    button.setAttribute('aria-expanded', !panel.hidden);
  };
}
$('#clear').onclick = resetFilters;
$('#theme').onclick = () => {
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  savePreference('theme', root.dataset.theme);
  updateTheme();
};
$('#language').onclick = () => {
  lang = t('en', 'zh');
  savePreference('lang', lang);
  renderShell();
};
for (const view of ['grid', 'list']) {
  $('#' + view + '-view').onclick = () => {
    grid.classList.toggle('list', view === 'list');
    $('#grid-view').setAttribute('aria-pressed', view === 'grid');
    $('#list-view').setAttribute('aria-pressed', view === 'list');
  };
}

// 先检查视图会遍历的字段，避免格式损坏的索引进入检索和渲染阶段。
function validIndex(index) {
  const lists = ['authors', 'awards', 'artifact_badges', 'secondary_categories', 'tags', 'reviewer_notes', 'suggested_tools'];
  for (const catalog of [index?.venues, index?.categories]) {
    if (catalog === undefined) continue;
    if (!catalog || typeof catalog !== 'object' || Array.isArray(catalog) ||
        Object.values(catalog).some(item => !item || typeof item !== 'object')) return false;
  }
  return Array.isArray(index?.figures) && index.figures.every(f =>
    f?.figure_id && f.paper_id && f.thumb_path && f.preview_path &&
    typeof f.title === 'string' && Number.isFinite(f.quality_score) &&
    lists.every(key => f[key] == null || Array.isArray(f[key])) &&
    (f.palette == null || (Array.isArray(f.palette) && f.palette.every(c => typeof c?.hex === 'string')))
  );
}

async function loadIndex() {
  status = 'loading';
  renderResults();
  let index;
  try {
    const response = await fetch('./data/figures.json');
    if (!response.ok) {
      status = response.status === 404 ? 'missing' : 'error';
    } else {
      const data = await response.json();
      if (!validIndex(data)) throw new Error('配图索引格式有误');
      await initAssetLoader(data.figures[0]?.thumb_path);
      index = data;
      status = 'ready';
    }
  } catch {
    status = 'error';
  }
  catalog = { ...emptyCatalog, ...index, categories: { ...index?.categories, ...domains } };
  // 只补全内存中的配图对象，收藏、灯箱与工坊共用同一份图式和分级。
  catalog.figures = catalog.figures.map(withFigureMetadata);
  byId = new Map(catalog.figures.map(f => [f.figure_id, f]));
  try {
    const ids = JSON.parse(readPreference('references'));
    if (Array.isArray(ids)) ids.forEach(id => { if (byId.has(id)) references.add(id); });
  } catch {}
  search = createSearch(catalog, index?.categories);
  filters = readFilters(location.search, catalog);
  renderShell();
}

renderShell();
loadIndex();
