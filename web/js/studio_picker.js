const PAGE_SIZE = 24;
const patterns = {
  conceptual: ['概念对比', 'Conceptual'],
  framework: ['系统框架', 'Framework'],
  pipeline: ['流程图', 'Pipeline'],
  architecture: ['组件架构', 'Architecture'],
  sequence: ['协议时序', 'Sequence'],
  taxonomy: ['分类矩阵', 'Taxonomy'],
  data_chart: ['数据图表', 'Data Chart'],
};
const tiers = { best_paper: 'Best Paper', spotlight: 'Spotlight', poster: 'Poster' };
const normalize = text => text.normalize('NFKC').toLowerCase();

// 主页传入归并后的分级，独立加载时则会读到原始分级。仅在分级缺失或未知时参考奖项。
function paperTier({ paper_tier, awards, artifact_badges }) {
  const tier = normalize(String(paper_tier ?? '')).trim().replace(/[\s-]+/g, '_');
  if (tier === 'best_paper') return tier;
  if (['spotlight', 'honorable_mention', 'artifact_evaluated', 'artifact_certified'].includes(tier)) return 'spotlight';
  if (['poster', 'regular', 'main_track'].includes(tier)) return 'poster';

  let spotlight = false;
  for (const award of [awards ?? []].flat()) {
    const name = normalize(String(award)).replace(/[\W_]+/g, ' ');
    if (/\b(honou?rable mention|runner ?up)\b/.test(name)) spotlight = true;
    else if (/\b(best (student )?paper|distinguished paper|test of time)\b/.test(name)) return 'best_paper';
    else if (/\b(spotlight|(distinguished|best) artifact|artifact (evaluated|certified))\b/.test(name)) spotlight = true;
  }
  return spotlight || artifact_badges?.length ? 'spotlight' : 'poster';
}

async function fetchCatalog() {
  const response = await fetch(new URL('../../data/figures.json', import.meta.url));
  if (!response.ok) throw new Error(`图库加载失败（${response.status}）`);
  const data = await response.json();
  if (Array.isArray(data)) return { figures: data };
  if (!Array.isArray(data?.figures)) throw new Error('图库索引格式有误');
  return data;
}

// 每次打开只建立一次检索文本，保留原始配图对象供应用时回传。
function indexFigures(catalog, meta) {
  const venues = { ...catalog.venues, ...meta?.venues };
  const categories = { ...catalog.categories, ...meta?.categories };
  const names = new Map(Object.entries(venues).map(([key, value]) =>
    [key, typeof value === 'string' ? value : value?.short || value?.name || key]));
  const entries = [];
  const byId = new Map();
  for (const fig of catalog.figures) {
    const id = fig.figure_id ?? fig.id;
    if (id == null || byId.has(id)) continue;
    byId.set(id, fig);
    const venue = fig.venue || fig.venue_name || '';
    if (venue && !names.has(venue)) names.set(venue, fig.venue_name || venue);
    const name = names.get(venue);
    const category = categories[fig.category];
    const pattern = fig.visual_pattern;
    const text = normalize([
      fig.title, fig.caption, fig.authors, fig.tags, venue, fig.venue_name, name, venues[venue]?.name,
      fig.year, fig.category, category?.zh, category?.en, pattern, patterns[pattern],
    ].flat().join(' '));
    entries.push({ fig, id, venue, name, pattern, tier: paperTier(fig), text });
  }
  return { entries, byId, names };
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function button(text, className = 'sf-border') {
  const node = element('button', className, text);
  node.type = 'button';
  return node;
}

function option(value, label) {
  const node = element('option', '', label);
  node.value = value;
  return node;
}

function dropdown(name, label, choices = {}) {
  const select = element('select');
  select.name = name;
  select.setAttribute('aria-label', label);
  select.append(option('', label));
  for (const [id, text] of Object.entries(choices)) select.append(option(id, text));
  return select;
}

function buildView(t, close) {
  const overlay = element('div', 'sf-picker-overlay');
  const modal = element('div', 'sf-picker-modal');
  const title = t('选择参考图', 'Choose reference figures');
  modal.setAttribute('role', 'dialog');
  modal.setAttribute('aria-modal', 'true');
  modal.setAttribute('aria-label', title);
  overlay.append(modal);

  const head = element('div', 'sf-picker-head');
  const count = element('span', 'sf-picker-count');
  count.setAttribute('role', 'status');
  const dismiss = button('×', 'sf-icon');
  dismiss.setAttribute('aria-label', t('关闭选图', 'Close picker'));
  dismiss.onclick = close;
  head.append(element('h2', '', title), count, dismiss);

  const filters = element('div', 'sf-picker-filters');
  const search = element('input');
  search.type = 'search';
  search.placeholder = t('搜索标题、图注、作者、标签…', 'Search titles, captions, authors, tags…');
  search.setAttribute('aria-label', t('搜索参考图', 'Search figures'));
  const venue = dropdown('venue', t('全部会议 / 期刊', 'All venues'));
  const pattern = dropdown('visual_pattern', t('全部图式', 'All patterns'),
    Object.fromEntries(Object.entries(patterns).map(([id, labels]) => [id, t(...labels)])));
  const tier = dropdown('paper_tier', t('全部分级', 'All tiers'), tiers);
  const only = button(t('仅看已选 (0)', 'Selected only (0)'));
  only.setAttribute('aria-pressed', 'false');
  only.disabled = true;
  filters.append(search, venue, pattern, tier, only);

  const body = element('div', 'sf-picker-body');
  const grid = element('div', 'sf-picker-grid');
  const message = element('p', 'sf-picker-message', t('正在加载图库…', 'Loading figures…'));
  message.setAttribute('role', 'status');
  body.append(grid, message);
  const pager = element('div', 'sf-picker-pager');
  const prev = button(t('上一页', 'Previous'));
  const pageInfo = element('span');
  pageInfo.setAttribute('role', 'status');
  const next = button(t('下一页', 'Next'));
  prev.disabled = next.disabled = true;
  pager.append(prev, pageInfo, next);

  const foot = element('div', 'sf-picker-foot');
  const summary = element('span');
  const clear = button(t('清空已选', 'Clear selection'), 'sf-picker-clear');
  const cancel = button(t('取消', 'Cancel'));
  cancel.onclick = close;
  const apply = button(t('应用到蓝图工坊 (0)', 'Apply to Studio (0)'), 'sf-primary');
  clear.disabled = apply.disabled = true;
  const left = element('div');
  const right = element('div');
  left.append(summary, clear);
  right.append(cancel, apply);
  foot.append(left, right);
  modal.append(head, filters, body, pager, foot);
  return { overlay, count, search, venue, pattern, tier, only, body, grid, message,
    prev, pageInfo, next, summary, clear, apply };
}

function markSelected(card, selected) {
  card.classList.toggle('is-selected', selected);
  card.setAttribute('aria-pressed', String(selected));
  card.querySelector('.sf-picker-check').textContent = selected ? '✓' : '';
}

function figureCard({ fig, id, name, tier }, selected, bindImageFallback) {
  const card = button('', 'sf-picker-card');
  card.dataset.id = id;
  const thumb = element('span', 'sf-picker-thumb');
  const img = element('img');
  img.loading = 'lazy';
  img.referrerPolicy = 'no-referrer';
  img.alt = '';
  const path = fig.thumb_path || fig.preview_path;
  if (path) bindImageFallback(img, path);
  const check = element('span', 'sf-picker-check');
  check.setAttribute('aria-hidden', 'true');
  thumb.append(img, check);
  const venueYear = [name, fig.year].filter(Boolean).join(' ');
  const number = fig.figure_number == null ? '' : `Fig. ${fig.figure_number}`;
  const meta = element('span', 'sf-picker-meta', [venueYear, number].filter(Boolean).join(' · '));
  if (tier === 'best_paper') meta.append(element('span', 'sf-picker-badge is-best', tiers.best_paper));
  const title = element('span', 'sf-picker-title', fig.title || fig.caption);
  card.title = [fig.title, fig.caption].filter(Boolean).join('\n');
  const swatches = element('span', 'sf-picker-swatches');
  for (const color of fig.palette ?? []) {
    const hex = color?.hex ?? color;
    if (!/^#[a-f\d]{6}$/i.test(hex)) continue;
    const dot = element('i');
    dot.style.backgroundColor = hex;
    dot.title = hex;
    swatches.append(dot);
    if (swatches.childElementCount === 5) break;
  }
  card.append(thumb, meta, title, swatches);
  markSelected(card, selected);
  return card;
}

function connectView(view, index, selectedIds, { t, bindImageFallback, onApply }, close) {
  const { entries, byId, names } = index;
  const { search, venue, pattern, tier, only, grid, message, prev, next, clear, apply } = view;
  const selected = new Set([...selectedIds].filter(id => byId.has(id)));
  let selectedOnly = false;
  let results = [];
  let page = 1;

  for (const [id, name] of names) venue.append(option(id, name));
  only.disabled = apply.disabled = false;

  function updateCount() {
    const n = selected.size;
    view.count.textContent = t(`已选 ${n} 张`, `${n} selected`);
    only.textContent = t(`仅看已选 (${n})`, `Selected only (${n})`);
    view.summary.textContent = t(`已选 ${n} / ${entries.length} 张`, `${n} of ${entries.length} selected`);
    clear.disabled = !n;
    apply.textContent = t(`应用到蓝图工坊 (${n})`, `Apply to Studio (${n})`);
  }

  function showPage(target, resetScroll = true) {
    const total = results.length;
    const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    page = Math.max(1, Math.min(target, pages));
    const start = (page - 1) * PAGE_SIZE;
    const cards = results.slice(start, start + PAGE_SIZE).map((entry, i) => {
      const card = figureCard(entry, selected.has(entry.id), bindImageFallback);
      card.onclick = () => {
        if (selected.has(entry.id)) selected.delete(entry.id);
        else selected.add(entry.id);
        updateCount();
        if (selectedOnly) {
          // 移除末页最后一张时回到有效页，让键盘焦点留在相邻卡片上。
          filter(page, false);
          (grid.children[Math.min(i, grid.childElementCount - 1)] ?? only).focus();
        } else {
          markSelected(card, selected.has(entry.id));
        }
      };
      return card;
    });
    grid.replaceChildren(...cards);
    if (resetScroll) view.body.scrollTop = 0;
    message.hidden = total > 0;
    if (!total) {
      message.textContent = selectedOnly && !selected.size
        ? t('尚未选择参考图。', 'No figures selected.')
        : t('没有符合筛选条件的参考图。', 'No figures match these filters.');
    }
    view.pageInfo.textContent = t(`第 ${page} / ${pages} 页 · 共 ${total} 张`,
      `Page ${page} / ${pages} · ${total} ${total === 1 ? 'figure' : 'figures'}`);
    // 翻到首尾页时，避免浏览器把焦点从即将禁用的按钮移出浮层。
    if (page === 1 && document.activeElement === prev) next.focus();
    if (page === pages && document.activeElement === next) prev.focus();
    prev.disabled = page === 1;
    next.disabled = page === pages;
  }

  function filter(target = 1, resetScroll = true) {
    const terms = normalize(search.value).split(/\s+/).filter(Boolean);
    const v = venue.value, p = pattern.value, level = tier.value;
    results = entries.filter(entry =>
      (!selectedOnly || selected.has(entry.id)) &&
      (!v || entry.venue === v) && (!p || entry.pattern === p) && (!level || entry.tier === level) &&
      terms.every(term => entry.text.includes(term)));
    showPage(target, resetScroll);
  }

  search.oninput = () => filter();
  venue.onchange = pattern.onchange = tier.onchange = () => filter();
  only.onclick = () => {
    selectedOnly = !selectedOnly;
    only.setAttribute('aria-pressed', String(selectedOnly));
    filter();
  };
  prev.onclick = () => showPage(page - 1);
  next.onclick = () => showPage(page + 1);
  clear.onclick = () => {
    selected.clear();
    updateCount();
    if (selectedOnly) filter();
    else for (const card of grid.children) markSelected(card, false);
    only.focus({ preventScroll: true });
  };
  apply.onclick = () => {
    const selection = [...selected].map(id => byId.get(id));
    close();
    onApply(selection);
  };
  updateCount();
  filter();
}

export function createReferencePicker({ dialog, t, getAllFigures, getCatalogMeta, bindImageFallback, onApply }) {
  let active, fallback;
  let destroyed = false;
  const isOpen = () => active?.overlay.parentNode === dialog;

  function close() {
    if (!active) return;
    const { overlay, previous, siblings } = active;
    active = null;
    dialog.removeEventListener('keydown', handleKey, true);
    dialog.removeEventListener('cancel', handleDismiss, true);
    dialog.removeEventListener('click', handleDismiss, true);
    dialog.removeEventListener('close', handleClose);
    overlay.remove();
    for (const node of siblings) node.inert = false;
    if (previous?.isConnected && dialog.open) previous.focus({ preventScroll: true });
  }

  function handleClose() {
    if (!dialog.open) close();
  }

  function handleDismiss(event) {
    // 点击原生背景时事件目标是外层对话框，点击工坊内的遮罩时则是浮层本身。
    if (event.target !== dialog && event.target !== active.overlay) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
  }

  function handleKey(event) {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      close();
    } else if (event.key === 'Tab') {
      const controls = active.overlay.querySelectorAll('button:enabled, input:enabled, select:enabled');
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey ? event.target === first : event.target === last) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    }
  }

  async function open(selectedIds = []) {
    if (destroyed) return;
    close();
    const figures = getAllFigures?.();
    const view = buildView(t, close);
    const { overlay, search, message } = view;
    const previous = document.activeElement;
    const siblings = [...dialog.children].filter(node => !node.inert);
    active = { overlay, previous, siblings };
    for (const node of siblings) node.inert = true;
    dialog.append(overlay);
    dialog.addEventListener('keydown', handleKey, true);
    dialog.addEventListener('cancel', handleDismiss, true);
    dialog.addEventListener('click', handleDismiss, true);
    dialog.addEventListener('close', handleClose);
    search.focus({ preventScroll: true });

    let catalog = { figures };
    if (!figures?.length) {
      // 快速关闭再打开时复用同一请求，旧浮层的异步结果不能覆盖本次选择。
      try {
        catalog = await (fallback ??= fetchCatalog());
      } catch {
        fallback = null;
        if (active?.overlay !== overlay) return;
        message.textContent = t('图库加载失败。', 'Could not load the figure library.');
        const retry = button(t('重试', 'Retry'));
        retry.onclick = () => open(selectedIds);
        message.append(retry);
        return;
      }
    }
    if (active?.overlay !== overlay || !isOpen()) return;
    const index = indexFigures(catalog, getCatalogMeta?.());
    connectView(view, index, selectedIds, { t, bindImageFallback, onApply }, close);
  }

  function destroy() {
    close();
    fallback = null;
    destroyed = true;
  }

  return { open, close, isOpen, destroy };
}
