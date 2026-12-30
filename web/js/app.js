import {
  createSearch, DEFAULT_FILTERS, readFilters, writeFilters, toggleChoice, withFigureMetadata,
  PAPER_TIERS, VENUE_TIERS, VISUAL_PATTERNS, POPULAR,
} from './search.js';
import { createGallery, icon } from './gallery.js';
import { createRecent, searchRecent } from './recent.js';
import { createLikes, initRankingNav } from './likes.js';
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
let filtersOpen;
// 沿用旧热门链接，画廊排序和榜单时段各自记录。
let galleryOrder = DEFAULT_FILTERS.sort;
let rankPeriod = 'hot7';
const rankingView = () => !savedOnly && Object.hasOwn(POPULAR, filters.sort);
let status = 'loading';
const references = new Set();

const toastElement = $('#toast');
let toastTimer;
function toast(message, undo) {
  const el = toastElement;
  clearTimeout(toastTimer);
  // 原生对话框处于顶层，提示也要放进当前对话框。
  (document.querySelector('dialog[open]') ?? document.body).append(el);
  el.textContent = message;
  if (undo) {
    const action = document.createElement('button');
    action.type = 'button';
    action.textContent = t('撤销', 'Undo');
    action.onclick = () => { el.hidden = true; undo(); };
    el.append(action);
  }
  el.hidden = false;
  toastTimer = setTimeout(() => { el.hidden = true; }, undo ? 6000 : 2400);
}

async function copy(text, message, manualLabel) {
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
    if (!copied && manualLabel) return window.prompt(manualLabel, text);
    if (!copied) return toast(t('无法访问剪贴板，请手动复制', 'Clipboard unavailable. Please copy manually.'));
  }
  toast(message);
}

function selectedFigures() {
  return [...references].map(id => byId.get(id)).filter(Boolean);
}

function storedReferences() {
  try {
    const ids = JSON.parse(readPreference('references'));
    if (Array.isArray(ids)) return new Set(ids.filter(id => byId.has(id)));
  } catch {}
  return null;
}

function showReferences(ids) {
  references.clear();
  for (const id of ids) references.add(id);
  $('#saved-count').textContent = format(references.size);
  gallery.syncReferences();
  if (savedOnly) renderResults({ keepRecent: true });
}

function setReferenceIds(ids, previousIds) {
  const next = new Set([...ids].filter(id => byId.has(id)));
  if (previousIds) {
    // 工坊打开时的快照可能已过时。只应用用户这次增删的图号。
    const before = new Set(previousIds);
    const latest = storedReferences() ?? references;
    for (const id of before) if (!latest.has(id)) next.delete(id);
    for (const id of latest) if (!before.has(id)) next.add(id);
  }
  savePreference('references', JSON.stringify([...next]));
  showReferences(next);
}

function onReferenceChange(id, saved) {
  const next = storedReferences() ?? new Set(references);
  if (saved) next.add(id);
  else next.delete(id);
  setReferenceIds(next);
}

window.addEventListener('storage', event => {
  if (status !== 'ready' || (event.key !== null && event.key !== 'secfig.references')) return;
  showReferences(storedReferences() ?? []);
});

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
  addReferenceIds: ids => setReferenceIds([...(storedReferences() ?? references), ...ids]),
  removeReferenceId: id => onReferenceChange(id, false),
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
const venueName = figure => catalog.venues[figure.venue]?.short || figure.venue_name;
const recent = createRecent(id => byId.get(id), refreshRecent);
const likes = createLikes({
  endpoint: initRankingNav(), t, toast,
  onChange(reorder) {
    gallery.syncLikes();
    if (reorder && rankingView() && status === 'ready') {
      renderResults({ keepRecent: true, updateRanking: true });
    }
  },
});
const gallery = createGallery({
  t, toast, copy, categoryName, patternName, layoutName, references, onReferenceChange, likes,
  venueName, recent, onRemoveRecent: removeRecent, onRecentClose: refreshRecent,
});

function openSharedFigure() {
  if (status !== 'ready') return;
  const url = new URL(location.href);
  if (!url.searchParams.has('fig')) return;
  const figure = byId.get(url.searchParams.get('fig'));
  if (figure) return gallery.openShared(figure);
  url.searchParams.delete('fig');
  history.replaceState(history.state, '', url);
  toast(t('这张配图不存在或已下架', 'This figure is no longer available.'));
}

function label(el, text) {
  el.title = text;
  el.setAttribute('aria-label', text);
}
function updateTheme() {
  const dark = root.dataset.theme === 'dark';
  $('#theme use').setAttribute('href', dark ? '#i-sun' : '#i-moon');
  label($('#theme'), dark ? t('切换到浅色', 'Light theme') : t('切换到暗色蓝图', 'Dark blueprint'));
}

const menus = new Map();
function multiChoice(name, symbol, title, choices, placeholder) {
  const el = $('#filter-' + name);
  el.innerHTML = `<summary>${icon(symbol)}<span class="pick-name"></span><span class="counter"></span>
    <svg class="icon caret" aria-hidden="true"><use href="#i-down"/></svg></summary>
    <div class="filter-panel">
      <div class="filter-head"><strong>${t('可多选', 'Select any')}</strong>
        <button type="button" class="plain">${t('清空', 'Clear')}</button>
      </div>
      <div class="filter-options" role="group"></div>
    </div>`;
  const list = el.querySelector('.filter-options');
  list.setAttribute('aria-label', title);
  for (const [id, text] of choices) {
    const item = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.name = name;
    input.value = id;
    const caption = document.createElement('span');
    caption.textContent = text;
    item.append(input, caption);
    list.append(item);
  }
  el.querySelector('button').onclick = () => changeChoice(name, '');
  menus.set(name, { el, title, placeholder, labels: new Map(choices) });
}

function updateMenus() {
  const tags = $('#filter-tags');
  tags.replaceChildren();
  for (const [name, { el, title, placeholder, labels }] of menus) {
    const ids = filters[name];
    const selected = ids.map(id => labels.get(id) ?? id);
    el.classList.toggle('filtered', ids.length > 0);
    el.querySelector('.pick-name').textContent = ids.length > 1 ? title : selected[0] || placeholder;
    const count = el.querySelector('.counter');
    count.hidden = ids.length < 2;
    count.textContent = ids.length;
    el.querySelector('button').disabled = !ids.length;
    label(el.querySelector('summary'), [title, ...selected].join(' · '));
    ids.forEach((id, index) => {
      const tag = document.createElement('button');
      tag.type = 'button';
      tag.innerHTML = `<span></span>${icon('close')}`;
      tag.querySelector('span').textContent = selected[index];
      label(tag, t('移除 ', 'Remove ') + selected[index]);
      tag.onclick = () => changeChoice(name, id);
      tags.append(tag);
    });
  }
  tags.hidden = !tags.childElementCount;
}

function closeMenusOutside(event) {
  const current = event.target.closest('.multi');
  for (const { el } of menus.values()) if (el !== current) el.open = false;
}
document.addEventListener('click', closeMenusOutside);
document.addEventListener('focusin', closeMenusOutside);
document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  for (const { el } of menus.values()) {
    if (!el.open) continue;
    el.open = false;
    el.querySelector('summary').focus();
  }
});

function checkboxGroup(container, name, choices) {
  const fieldset = $(container);
  fieldset.replaceChildren(fieldset.querySelector('legend'));
  for (const [key, [zh, en, color]] of Object.entries({ '': [ '全部', 'All' ], ...choices })) {
    const caption = t(zh, en);
    const item = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.name = name;
    input.value = key;
    input.setAttribute('aria-label', caption);
    const chip = document.createElement('span');
    if (color) {
      chip.style.setProperty('--hue', color);
      item.title = caption;
    } else {
      chip.textContent = caption;
    }
    item.append(input, chip);
    fieldset.append(item);
  }
}

function populateTiers() {
  const all = { icon: 'grid', label: ['全部', 'All'] };
  $('#paper-tiers').innerHTML = Object.entries({ '': all, ...PAPER_TIERS }).map(([id, tier]) => {
    const name = t(...tier.label);
    const hint = tier.hint ? t(...tier.hint) : name;
    return `<label data-paper-tier="${id}" title="${hint}">
      <input type="checkbox" name="paper_tier" value="${id}">
      <span class="tier-chip">${icon(tier.icon)}
        <span class="tier-name">${name}</span><span class="tier-short">${t(...(tier.short ?? tier.label))}</span>
        <span class="counter"></span>
      </span>
    </label>`;
  }).join('');
}

function updateTiers(counts) {
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  for (const input of document.querySelectorAll('#paper-tiers input')) {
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
    button.setAttribute('aria-pressed', id ? filters.visual_pattern.includes(id) : !filters.visual_pattern.length);
    button.setAttribute('aria-label', `${patternName(id)} · ${value}`);
    button.querySelector('.counter').textContent = value;
  }
}

function populateFilters() {
  populateTiers();
  multiChoice('venue', 'venue', t('会议与期刊', 'Venues'),
    Object.entries(catalog.venues).map(([id, info]) => [id, info.short || info.name || id]),
    t('全部会议与期刊', 'All venues'));
  const years = new Set(catalog.figures.map(f => String(f.year)));
  for (const year of filters.year) years.add(year);
  multiChoice('year', 'calendar', t('年份', 'Years'),
    [...years].sort((a, b) => b - a).map(y => [y, y]), t('全部年份', 'All years'));
  multiChoice('category', 'category', t('研究方向', 'Domains'),
    Object.keys(catalog.categories).map(id => [id, categoryName(id)]), t('全部研究方向', 'All domains'));
  multiChoice('venue_tier', 'category', $('#venue-tier-title').textContent,
    Object.entries(VENUE_TIERS).map(([id, name]) => [id, t(...name)]), t('全部层级', 'All tiers'));
  form.elements.sort.setAttribute('aria-label', t('排序', 'Sort'));
  if ((!likes || savedOnly) && Object.hasOwn(POPULAR, filters.sort)) filters.sort = galleryOrder;
  form.elements.sort.replaceChildren(...[
    ['quality', t('质量分优先', 'Top quality')],
    ['paper_tier', t('论文奖优先', 'Awards first')],
    ['year', t('最新年份', 'Newest first')],
    ['figure', t('图号顺序', 'Figure number')],
  ].map(([key, text]) => new Option(text, key)));
  checkboxGroup('#layouts', 'layout', layouts);
  checkboxGroup('#hues', 'hue', hues);
  syncForm();
}

function syncForm() {
  for (const input of form.querySelectorAll('input')) {
    const value = filters[input.name];
    if (Array.isArray(value)) input.checked = input.value ? value.includes(input.value) : !value.length;
    else if (input.type === 'checkbox') input.checked = value;
    else input.value = value;
  }
  form.elements.sort.value = rankingView() ? galleryOrder : filters.sort;
  updateMenus();
}

const columns = $('#grid-columns');
const columnOptions = ['auto', '1', '2', '3', '4', '5'];
let preferredColumns = readPreference('columns');
if (!columnOptions.includes(preferredColumns)) preferredColumns = 'auto';

function fitColumns() {
  // 缩窄窗口时只调整实际列数，回到宽屏后恢复用户的选择。
  const width = window.innerWidth;
  const limit = width < 720 ? 2 : width < 1000 ? 3 : width < 1240 ? 4 : 5;
  for (const option of columns.children) option.disabled = Number(option.value) > limit;
  columns.value = preferredColumns === 'auto' ? 'auto' : String(Math.min(+preferredColumns, limit));
  grid.dataset.columns = columns.value;
  grid.style.setProperty('--gallery-columns', columns.value);
}
columns.addEventListener('change', () => {
  preferredColumns = columns.value;
  savePreference('columns', preferredColumns);
  fitColumns();
});
window.addEventListener('resize', fitColumns);

function renderShell() {
  root.lang = t('zh-CN', 'en');
  for (const el of document.querySelectorAll('[data-en]')) {
    el.dataset.zh ??= el.textContent;
    el.textContent = t(el.dataset.zh, el.dataset.en);
  }
  $('#tabs').setAttribute('aria-label', t('主导航', 'Main navigation'));
  $('#ranking-periods').setAttribute('aria-label', t('排行时段', 'Ranking period'));
  $('#language span').textContent = t('EN', '中文');
  label($('#language'), t('Switch to English', '切换到中文'));
  label($('#studio'), t('蓝图工坊', 'Blueprint Studio'));
  renderAssetSource();
  updateTheme();
  $('#q').placeholder = t('搜索论文、作者、图注、标签或会议…', 'Search titles, authors, captions, tags or venues…');
  $('#q').setAttribute('aria-label', t('搜索配图', 'Search figures'));
  label($('#grid-view'), t('网格视图', 'Grid view'));
  label($('#list-view'), t('列表视图', 'List view'));
  label(columns, t('网格列数', 'Grid columns'));
  columns.replaceChildren(...columnOptions.map(n => new Option(n === 'auto'
    ? t('自动列数', 'Auto') : t(`${n} 列`, n === '1' ? '1 col' : `${n} cols`), n)));
  fitColumns();
  label($('#clear'), t('重置筛选', 'Reset filters'));
  label($('#recent-q'), t('搜索最近浏览', 'Search recent figures'));
  $('#recent-q').placeholder = t('搜索论文、会议或图号', 'Search papers, venues or figures');
  label($('#hover-toggle'), t('鼠标悬停高清预览', 'High-resolution preview on hover'));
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

function showEmpty(active) {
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
  } else if (rankingView() && likes.state === 'offline') {
    title = t('热门排行暂不可用', 'Rankings unavailable');
    description = t('请稍后重试，或前往配图画廊继续浏览。', 'Try again later or browse the gallery.');
    action = t('重新加载', 'Retry');
    onClick = likes.refresh;
  } else if (rankingView()) {
    title = active ? t('没有符合筛选条件的上榜配图', 'No ranked figures match your filters')
      : t('这个时段还没有点赞', 'No likes in this period yet');
    description = t('只有在所选时段内获得点赞的配图才会上榜。', 'Only figures liked in the selected period appear here.');
    action = active ? t('重置筛选', 'Reset filters') : t('浏览配图', 'Browse gallery');
    onClick = active ? resetFilters : () => switchView('browse');
  } else if (savedOnly && !references.size) {
    title = t('还没有参考图', 'No references yet');
    description = t('点击配图右上角的书签，将它加入蓝图参考。', 'Use the bookmark on a figure to save it as a reference.');
    action = t('浏览配图', 'Browse gallery');
    onClick = () => switchView('browse');
  } else {
    title = t('没有匹配的配图', 'No matching figures');
    description = t('试试其他关键词，或减少筛选条件。', 'Try another search or remove a filter.');
    action = t('重置筛选', 'Reset filters');
    onClick = resetFilters;
  }
  grid.innerHTML = `<div class="empty">${emptyArt}<h3>${title}</h3><p>${description}</p>
    ${noIndex ? `<div class="commands"><code>uv run python -m pipeline.build_index<br>uv run python -m pipeline.serve</code>
      <button class="plain square" type="button" aria-label="${t('复制命令', 'Copy commands')}">${icon('copy')}</button></div>` : ''}
    <button class="outline empty-action" type="button">${icon(noIndex ? 'reset' : 'arrow')}${action}</button></div>`;
  $('.empty-action').onclick = onClick;
  const copyButton = $('.commands button');
  if (copyButton) copyButton.onclick = () => copy($('.commands code').innerText, t('已复制命令', 'Commands copied'));
}

function refreshRecent() {
  // 翻图期间保持顺序稳定。关闭后再显示新的浏览时间和跨标签页的变动。
  if (!savedOnly || status !== 'ready' || $('#lightbox').open) return;
  const entries = recent.entries();
  if (!entries.length) $('#recent-q').value = '';
  const visible = searchRecent(entries, $('#recent-q').value, venueName);
  $('#recent-count').textContent = format(entries.length);
  $('#clear-recent').hidden = $('#recent-search').hidden = !entries.length;
  $('#recent-empty').hidden = visible.length > 0;
  $('#recent-empty').textContent = entries.length
    ? t('没有匹配的记录，试试其他论文、会议或图号。', 'No matches. Try a different paper, venue or figure number.')
    : t('打开过的配图会出现在这里。悬停预览不会留下记录。', 'Figures you open appear here. Hover previews stay out of your history.');
  gallery.renderRecent(visible);
}

function removeRecent(id, index) {
  const undo = recent.remove(id);
  refreshRecent();
  const actions = $('#recent-list').querySelectorAll('[data-action="remove"]');
  (actions[index] || actions[index - 1] || $('#recent-title')).focus({ preventScroll: true });
  if (undo) toast(t('已移除一条浏览记录', 'Removed from history'), () => { undo(); refreshRecent(); });
}

function showFilters(open) {
  filtersOpen = open;
  form.hidden = $('.patterns').hidden = (savedOnly || rankingView()) && !open;
  $('#filter-saved').setAttribute('aria-expanded', open);
}

function markSection() {
  if (!savedOnly || !$('#recent').getBoundingClientRect) return;
  const top = $('#recent').getBoundingClientRect().top;
  const atBottom = window.scrollY > 0 && window.scrollY + window.innerHeight >= root.scrollHeight - 2;
  const active = top < window.innerHeight * .35 || (atBottom && top < window.innerHeight);
  const links = $('#library').querySelectorAll('a');
  links[active ? 1 : 0].setAttribute('aria-current', 'location');
  links[active ? 0 : 1].removeAttribute('aria-current');
}

function renderResults({ keepRecent = false, updateRanking = false } = {}) {
  const ranking = rankingView();
  const loading = status === 'loading' || (status === 'ready' && ranking && likes.state === 'loading');
  if (ranking) rankPeriod = filters.sort;
  else galleryOrder = filters.sort;
  $('#browse').setAttribute('aria-pressed', !savedOnly && !ranking);
  $('#ranking').setAttribute('aria-pressed', ranking);
  $('#saved').setAttribute('aria-pressed', savedOnly);
  const rankingTitle = t('热门排行', 'Popular figures');
  document.title = 'SecFig Atlas · ' + (ranking ? rankingTitle : savedOnly ? t('我的参考', 'References') : $('h1').textContent);
  $('.workspace').classList.toggle('library-page', savedOnly);
  $('.workspace').classList.toggle('ranking-page', ranking);
  $('.hero').hidden = savedOnly || ranking;
  $('#library').hidden = !savedOnly;
  $('#filter-saved').hidden = !savedOnly && !ranking;
  label($('#filter-saved'), ranking ? t('筛选排行', 'Filter rankings') : t('筛选收藏', 'Filter saved figures'));
  $('#ranking-periods').hidden = !ranking;
  for (const button of $('#ranking-periods').querySelectorAll('button')) {
    button.setAttribute('aria-pressed', button.dataset.period === rankPeriod);
  }
  $('.sort').hidden = ranking;
  $('#recent').hidden = !savedOnly || status !== 'ready';
  $('#collection-count').textContent = format(references.size);
  grid.setAttribute('aria-busy', loading);
  const counts = {};
  const tierCounts = {};
  const items = search(filters, {
    saved: savedOnly ? references : null, counts, tierCounts,
    likes: ranking && likes.state === 'ready' ? likes.counts : null,
  });
  updateTiers(tierCounts);
  updatePatterns(counts);
  const title = savedOnly ? t('收藏配图', 'Saved figures') : t('全部配图', 'All figures');
  const active = Object.entries(filters).some(([k, v]) => k !== 'sort' && (Array.isArray(v) ? v.length : v));
  const emptyCollection = savedOnly && !references.size && !active;
  $('#collection').classList.toggle('no-references', emptyCollection);
  showFilters((ranking || (savedOnly && !emptyCollection)) && (filtersOpen ?? active));
  const name = ranking ? rankingTitle : active && !savedOnly ? t('筛选结果', 'Results') : title;
  $('#results-title').innerHTML = `${name}<span class="counter">${loading ? '—' : format(items.length)}</span>`;
  $('#clear').hidden = !active;
  const count = Number(filters.award) + Number(filters.artifact) + filters.layout.length + filters.hue.length;
  $('#advanced-count').hidden = !count;
  $('#advanced-count').textContent = count;
  form.elements.sort.title = form.elements.sort.selectedOptions[0].text;
  if (loading) {
    $('#pagination').hidden = true;
    grid.innerHTML = '<div class="placeholder skeleton"></div>'.repeat(4);
  } else if (status !== 'ready') {
    showEmpty();
  } else {
    gallery.render(items, filters.category, filters.sort, updateRanking);
    if (!items.length) showEmpty(active);
    if (savedOnly) {
      if (!keepRecent) refreshRecent();
      requestAnimationFrame(markSection);
    } else if ($('#recent-list').childElementCount) gallery.renderRecent([]);
  }
}

function switchView(view) {
  if (savedOnly !== (view === 'saved')) $('#recent-q').value = '';
  filtersOpen = undefined;
  savedOnly = view === 'saved';
  filters.sort = view === 'ranking' ? rankPeriod : galleryOrder;
  syncForm();
  applyFilters();
  window.scrollTo?.(0, 0);
}

function applyFilters(replace = false) {
  const sameView = savedView() === savedOnly;
  const url = writeFilters(filters, new URL(location.href));
  url.searchParams.delete('page');
  if (url.hash === '#recent' || url.hash === '#collection') url.hash = '';
  if (savedOnly) url.searchParams.set('saved', '1');
  else url.searchParams.delete('saved');
  if (url.href !== location.href) {
    history[replace ? 'replaceState' : 'pushState'](null, '', url);
  }
  renderResults({ keepRecent: sameView });
}

function resetFilters() {
  filters = { ...DEFAULT_FILTERS, sort: rankingView() ? rankPeriod : DEFAULT_FILTERS.sort };
  syncForm();
  applyFilters();
}

form.addEventListener('submit', event => event.preventDefault());
function changeChoice(key, id) {
  filters[key] = toggleChoice(filters[key], id);
  syncForm();
  applyFilters();
}
function changeFilter({ target }) {
  const key = target.name;
  if (!Object.hasOwn(filters, key)) return;
  if (Array.isArray(filters[key])) return changeChoice(key, target.value);
  filters[key] = target.type === 'checkbox' ? target.checked : target.value;
  applyFilters(key === 'q');
}
form.addEventListener('input', changeFilter);
form.elements.sort.addEventListener('input', changeFilter);
$('#pattern-chips').addEventListener('click', event => {
  const button = event.target.closest('[data-pattern]');
  if (button) changeChoice('visual_pattern', button.dataset.pattern);
});
function restoreView() {
  filtersOpen = undefined;
  if ($('#lightbox').open) $('#lightbox').close();
  savedOnly = savedView();
  filters = readFilters(location.search, catalog);
  populateFilters();
  renderResults();
  openSharedFigure();
}
window.addEventListener('popstate', restoreView);
document.addEventListener('keydown', event => {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.isComposing ||
      event.target.matches('input:not([type="checkbox"],[type="radio"]),textarea,[contenteditable]') || $('dialog[open]')) return;
  event.preventDefault();
  const historySearch = savedOnly && !$('#recent-search').hidden &&
    $('#library').querySelectorAll('a')[1].getAttribute('aria-current') === 'location';
  if ((savedOnly && !historySearch) || rankingView()) showFilters(true);
  const query = historySearch ? $('#recent-q') : $('#q');
  query.focus();
  query.select();
});

$('#studio').onclick = () => {
  const figures = selectedFigures();
  return window.SecFigApp.openStudio(figures, { openCompare: figures.length > 0 });
};
for (const view of ['browse', 'ranking', 'saved']) {
  $('#' + view).onclick = () => switchView(view);
}
for (const button of $('#ranking-periods').querySelectorAll('button')) {
  button.onclick = () => {
    if (!rankingView() || filters.sort === button.dataset.period) return;
    filters.sort = button.dataset.period;
    applyFilters();
  };
}
$('#filter-saved').onclick = () => showFilters(!filtersOpen);
window.addEventListener('scroll', markSection, { passive: true });
window.addEventListener('resize', markSection);
$('#recent-q').addEventListener('input', refreshRecent);
$('#clear-recent').onclick = () => {
  if (!window.confirm(t('清空本浏览器的全部浏览记录？已收藏的配图会保留。',
    'Clear all browsing history for this gallery? Your references will be kept.'))) return;
  recent.clear();
  toastElement.hidden = true;
  refreshRecent();
  $('#recent-title').focus({ preventScroll: true });
};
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
    columns.disabled = view === 'list';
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
  for (const id of storedReferences() ?? []) references.add(id);
  search = createSearch(catalog, index?.categories);
  filters = readFilters(location.search, catalog);
  renderShell();
  if (status === 'ready') likes?.connect();
  if (savedOnly && location.hash === '#recent') requestAnimationFrame(() => $('#recent').scrollIntoView());
  openSharedFigure();
}

renderShell();
loadIndex();
