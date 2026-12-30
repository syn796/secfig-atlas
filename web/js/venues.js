import { VISUAL_PATTERNS } from './search.js';
import { initRankingNav } from './likes.js';

initRankingNav();

const $ = selector => document.querySelector(selector);
const root = document.documentElement;
const tooltip = $('#tooltip');
const columns = [
  ['name', '会议与期刊', 'Venue'],
  ['sample_count', '样本数', 'Papers'],
  ['indexed_figures', '收录配图', 'Indexed figures'],
  ['avg_total_pages', '总页数', 'Total pages'],
  ['avg_body_pages', '正文页数', 'Body pages'],
  ['avg_references_pages', '参考文献页数', 'Ref. pages'],
  ['avg_appendix_pages', '附录页数', 'App. pages'],
  ['avg_section_count', '章节数', 'Sections'],
  ['avg_figures', '篇均图数', 'Figs./paper'],
  ['avg_tables', '篇均表数', 'Tables/paper'],
];

// 以稳定的来源标识分组。尚无论文样本的来源不占用表格行。
const tiers = {
  all: { zh: '全部', en: 'All' },
  big4: {
    zh: '安全四大 Big 4', en: 'Big 4', rank: 'CCF-A',
    ids: ['usenix_sec', 'ndss', 'ieee_sp', 'acm_ccs'],
  },
  top_journal: {
    zh: '安全顶刊', en: 'Top journals', rank: 'CCF-A',
    ids: ['ieee_tifs', 'ieee_tdsc'],
  },
  top_specialized: {
    zh: '细分顶会', en: 'Top specialist venues',
    ids: ['popets', 'eurosp', 'acsac', 'raid', 'asiaccs'],
  },
  preprint: { zh: '开放预印本', en: 'Open preprints', ids: ['iacr_eprint'] },
};

// 对仅有全名的报告，按会议目录补全窄屏使用的缩写。
const shortNames = {
  usenix_sec: 'USENIX Sec', ieee_sp: 'IEEE S&P', popets: 'PoPETs',
  eurosp: 'EuroS&P', asiaccs: 'AsiaCCS',
};

let lang = 'zh';
try { if (localStorage.getItem('secfig.lang') === 'en') lang = 'en'; } catch {}
const t = (zh, en) => lang === 'zh' ? zh : en;
function save(key, value) {
  try { localStorage.setItem('secfig.' + key, value); } catch {}
}

let status = 'loading';
let report;
let selected;
let activeTier = 'all';
let figureCounts = {};
let fontStatus = 'loading';
let fontStats;
let styleStatus = 'loading';
let styleStats;
let stylePattern = 'all';
let safeRateScale;
let pendingVenue;
let unit = 'share';
let highlight = null;
let sortKey = 'sample_count';
let direction = -1;

const number = (value, digits = 3) => Number.isFinite(value)
  ? value.toLocaleString(root.lang, { maximumFractionDigits: digits }) : '—';
const percent = value => Number.isFinite(value) ? number(value) + '%' : '—';
const pages = value => Number.isFinite(value) ? number(value) + t(' 页', ' pp.') : '—';
const sectionName = key => {
  const item = report.catalog.get(key);
  return item?.[lang] || item?.en || item?.zh || key;
};

// 论文题目和所有统计文本只写入文本节点。图标引用局部符号。
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function icon(name) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const use = document.createElementNS(ns, 'use');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('aria-hidden', 'true');
  use.setAttribute('href', '#i-' + name);
  svg.append(use);
  return svg;
}

function label(node, text) {
  node.title = text;
  node.setAttribute('aria-label', text);
}

function colored(node, key) {
  const color = report.catalog.get(key)?.color;
  node.style.setProperty('--color', CSS.supports('color', color) ? color : 'var(--dim)');
  return node;
}

function swatch(key) {
  return colored(element('i', 'swatch'), key);
}

// 兼容按键汇总的报告与章节数组。出现率在整份报告中使用同一单位，
// 防止把百分制中的 1% 边界值单独放大为 100%。
function prepare(data) {
  if (!data?.venues || Array.isArray(data.venues) || typeof data.venues !== 'object' ||
      !Number.isFinite(data.total_papers_analyzed)) throw new Error('统计文件格式有误');
  const catalog = new Map(Object.entries(data.section_catalog ?? {}));
  const venues = Object.entries(data.venues).map(([id, venue]) => {
    const sections = venue.sections ?? Object.entries(venue.section_stats ?? {})
      .map(([key, section]) => ({ ...section, key }));
    for (const item of sections) {
      if (!catalog.has(item.key)) catalog.set(item.key, item);
    }
    return {
      ...venue, id, name: venue.name || id, short: venue.short || shortNames[id] || venue.name || id,
      tierId: Object.keys(tiers).find(key => tiers[key].ids?.includes(id)),
      sample_count: venue.sample_count ?? venue.paper_count,
      avg_section_count: venue.avg_section_count ?? venue.avg_sections,
      sections,
      sample_papers: venue.sample_papers ?? [],
      common_outlines: venue.common_outlines ?? [],
    };
  });
  const rateScale = venues.some(v => v.sections.some(s => s.presence_rate > 1)) ? 1 : 100;
  for (const venue of venues) {
    if (!Number.isFinite(venue.sample_count) || !Array.isArray(venue.sample_papers) ||
        venue.sample_papers.some(p => !p || !Array.isArray(p.sections ?? []) || p.sections?.some(s => !s?.key)) ||
        !Array.isArray(venue.common_outlines) || venue.common_outlines.some(o => !Array.isArray(o?.sequence ?? o?.outline))) {
      throw new Error('会议统计格式有误');
    }
    const byKey = new Map(venue.sections.map(s => [s.key, s]));
    // 全部会议使用目录顺序，单篇论文则保留实际章节顺序。
    venue.sections = [...catalog.keys()].filter(key => byKey.has(key)).map(key => {
      const s = byKey.get(key);
      return {
        key, avg_pages: s.avg_pages ?? s.avg_est_pages, avg_share_pct: s.avg_share_pct,
        presence: s.presence_pct ?? (Number.isFinite(s.presence_rate) ? s.presence_rate * rateScale : null),
      };
    });
  }
  return {
    catalog, venues: venues.filter(v => v.sample_count > 0),
    total: data.total_papers_analyzed, generated: data.generated_at,
  };
}

function updateTheme() {
  const dark = root.dataset.theme === 'dark';
  $('#theme use').setAttribute('href', dark ? '#i-sun' : '#i-moon');
  label($('#theme'), dark ? t('切换到浅色', 'Light theme') : t('切换到暗色蓝图', 'Dark blueprint'));
}

function renderShell() {
  root.lang = t('zh-CN', 'en');
  for (const node of document.querySelectorAll('[data-en]')) {
    node.dataset.zh ??= node.textContent;
    node.textContent = t(node.dataset.zh, node.dataset.en);
  }
  document.title = 'SecFig Atlas · ' + $('h1').textContent;
  $('#tabs').setAttribute('aria-label', t('主导航', 'Main navigation'));
  $('#language span').textContent = t('EN', '中文');
  label($('#language'), t('Switch to English', '切换到中文'));
  label($('#copy'), t('复制命令', 'Copy command'));
  updateTheme();

  const ready = status === 'ready';
  $('#state').hidden = $('#summary').hidden = ready;
  $('#anatomy').hidden = $('.stats').hidden = !ready;
  if (!ready) {
    renderTypography();
    const loading = status === 'loading';
    $('#state-title').textContent = {
      loading: t('正在读取论文统计…', 'Loading paper statistics…'),
      missing: t('会议统计尚未生成', 'Venue statistics have not been generated yet'),
      empty: t('暂无可分析的论文', 'No papers have been analyzed yet'),
      error: t('暂时无法读取会议统计', 'Unable to load venue statistics'),
    }[status];
    $('#state-hint').hidden = $('.commands').hidden = $('#retry').hidden = loading;
    $('#state-hint').textContent = status === 'error'
      ? t('请检查 data/venue_anatomy.json 是否可访问，或在项目根目录运行以下命令重新生成。',
          'Check access to data/venue_anatomy.json or regenerate it from the project root.')
      : t('在项目根目录运行以下命令生成统计文件，然后重新加载数据。',
          'Run this command from the project root, then reload the data.');
    return;
  }
  const date = new Date(report.generated);
  $('#edition').textContent = Number.isFinite(date.getTime())
    ? t('统计更新于 ', 'Updated ') + date.toLocaleDateString(root.lang) : '';
  renderHeaders();
  renderTierFilters();
  renderScope();
}

function visibleVenues() {
  return activeTier === 'all' ? report.venues : report.venues.filter(v => v.tierId === activeTier);
}

function renderTierFilters() {
  for (const group of document.querySelectorAll('.tier-filters')) {
    group.setAttribute('aria-label', t('按会议与期刊层级筛选', 'Filter by venue tier'));
    group.replaceChildren(...Object.entries(tiers).map(([key, tier]) => {
      const button = element('button', '', tier[lang]);
      button.type = 'button';
      button.dataset.tier = key;
      button.disabled = key !== 'all' && !report.venues.some(v => v.tierId === key);
      button.onclick = () => {
        if (key === activeTier) return;
        const top = group.getBoundingClientRect().top;
        activeTier = key;
        renderScope();
        // 从堆叠图切换时，抵消上方表格行数变化造成的位置偏移。
        window.scrollBy(0, group.getBoundingClientRect().top - top);
      };
      return button;
    }));
  }
}

function renderScope() {
  hideTip();
  for (const button of document.querySelectorAll('.tier-filters button')) {
    button.setAttribute('aria-pressed', button.dataset.tier === activeTier);
  }
  const venues = visibleVenues();
  if (!venues.includes(selected)) selected = venues[0];
  const papers = activeTier === 'all' ? report.total : venues.reduce((sum, v) => sum + v.sample_count, 0);
  $('#total-papers').textContent = number(papers);
  $('#total-venues').textContent = number(venues.length);
  renderLegend(venues);
  renderComparison();
  renderPills(venues);
  renderDetail();
  renderTypography();
}

function appendTierBadge(parent, venue) {
  const tier = tiers[venue.tierId];
  if (!tier) {
    if (venue.tier) parent.append(element('span', 'venue', venue.tier));
    return;
  }
  const badge = element('span', 'venue-tier-badge', [tier[lang], tier.rank].filter(Boolean).join(' · '));
  badge.dataset.tier = venue.tierId;
  parent.append(badge);
}

function venueLink(venue) {
  const link = element('a', 'venue-link', venue.short);
  link.href = '#detail';
  link.title = venue.name;
  link.onclick = () => selectVenue(venue);
  return link;
}

function bestPaperLink(venue, compact = false) {
  const link = element('a', compact ? 'award-icon' : 'award-link outline');
  link.href = `./index.html?venue=${encodeURIComponent(venue.id)}&paper_tier=best_paper`;
  label(link, venue.name + ' · ' + t('获奖论文配图（Best / Distinguished Paper）', 'Best / Distinguished Paper figures'));
  link.append(icon('award'));
  if (!compact) link.append(t('获奖论文配图', 'Best / Distinguished Paper'), icon('arrow'));
  return link;
}

function renderVenueGallery() {
  const count = figureCounts[selected.id];
  const summary = element('span', '', t('图谱收录 ', 'Figures indexed '));
  summary.append(element('strong', '', number(count)));
  $('#venue-gallery').replaceChildren(summary, bestPaperLink(selected));
}

// 配图索引与论文结构报告的样本不同，缺少索引计数时保留空值。
function metric(venue, key) {
  return key === 'indexed_figures' ? figureCounts[venue.id] : venue[key];
}

function renderHeaders() {
  $('#metrics thead tr').replaceChildren(...columns.map(([key, zh, en]) => {
    const th = element('th');
    th.scope = 'col';
    const button = element('button', '', t(zh, en));
    button.type = 'button';
    button.onclick = () => {
      direction = key === sortKey ? -direction : key === 'name' ? 1 : -1;
      sortKey = key;
      renderComparison();
    };
    th.append(button);
    return th;
  }));
}

function sortedVenues() {
  return [...visibleVenues()].sort((a, b) => {
    if (sortKey === 'name') return direction * a.name.localeCompare(b.name, root.lang);
    const x = metric(a, sortKey), y = metric(b, sortKey);
    if (!Number.isFinite(x) || !Number.isFinite(y)) return Number.isFinite(y) - Number.isFinite(x);
    return direction * (x - y);
  });
}

function renderComparison() {
  const headers = $('#metrics thead tr').cells;
  columns.forEach(([key], index) => {
    const active = sortKey === key;
    const th = headers[index];
    if (active) th.setAttribute('aria-sort', direction > 0 ? 'ascending' : 'descending');
    else th.removeAttribute('aria-sort');
    th.querySelector('svg')?.remove();
    th.firstChild.append(icon(active ? 'down' : 'sort'));
  });
  const rows = sortedVenues();
  const complete = rows.every(v => Number.isFinite(figureCounts[v.id]));
  $('#total-figures').parentElement.hidden = !complete;
  $('#total-figures').textContent = complete ? number(rows.reduce((sum, v) => sum + figureCounts[v.id], 0)) : '';
  const longest = Math.max(1, ...rows.map(v => v.avg_total_pages ?? 0));
  $('#metrics tbody').replaceChildren(...rows.map(venue => {
    const tr = element('tr');
    const name = element('th');
    name.scope = 'row';
    const link = venueLink(venue);
    link.append(icon('arrow'));
    name.append(link);
    appendTierBadge(name, venue);
    tr.append(name);
    for (const [key] of columns.slice(1)) {
      const value = metric(venue, key);
      const text = key.startsWith('avg_') && Number.isFinite(value) ? value.toFixed(2) : number(value);
      const td = element('td', key === sortKey ? 'sorted' : '', text);
      if (key === 'indexed_figures') td.append(bestPaperLink(venue, true));
      if (key === 'avg_total_pages' && Number.isFinite(value)) {
        const bar = element('span', 'page-value', td.textContent);
        bar.style.setProperty('--length', (100 * value / longest) + '%');
        td.replaceChildren(bar);
      }
      tr.append(td);
    }
    return tr;
  }));
  renderChart(rows);
}

// 根据色块相对亮度选择黑白文字，小色块只在悬停或聚焦时显示数值。
function textColor(hex) {
  if (!/^#[0-9a-f]{6}$/i.test(hex)) return null;
  const [r, g, b] = hex.slice(1).match(/../g).map(pair => {
    const c = parseInt(pair, 16) / 255;
    return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
  });
  return .2126 * r + .7152 * g + .0722 * b > .179 ? '#000' : '#fff';
}

let tipAnchor;

function showTip(target, key, subtitle, items) {
  const title = element('strong');
  title.append(swatch(key), sectionName(key));
  const list = element('dl');
  for (const [name, value] of items) list.append(element('dt', '', name), element('dd', '', value));
  tooltip.replaceChildren(title, element('p', '', subtitle), list);
  tooltip.hidden = false;
  tipAnchor = target;
  positionTip();
}

// 键盘聚焦可能触发浏览器自动滚动，待滚动后仍将提示框对齐到色块。
function positionTip() {
  if (!tipAnchor) return;
  const rect = tipAnchor.getBoundingClientRect();
  if (rect.bottom <= 0 || rect.top >= innerHeight) return hideTip();
  const x = rect.left + (rect.width - tooltip.offsetWidth) / 2;
  const above = rect.top - tooltip.offsetHeight - 9;
  const y = above >= 8 ? above : rect.bottom + 9;
  tooltip.style.left = Math.max(8, Math.min(x, innerWidth - tooltip.offsetWidth - 8)) + 'px';
  tooltip.style.top = Math.max(8, Math.min(y, innerHeight - tooltip.offsetHeight - 8)) + 'px';
}

function hideTip() {
  tooltip.hidden = true;
  tipAnchor = null;
}

// 一行只占一个制表键停靠点，方向键可选中指针难以命中的极窄章节。
function stack(sections, field, limit, venue = null) {
  const track = element('div', 'stack');
  const visible = sections.filter(s => s[field] > 0);
  if (!visible.length) return element('span', 'missing', t('暂无章节数据', 'No sections available'));
  for (const s of visible) {
    const segment = colored(element('button', 'segment'), s.key);
    segment.type = 'button';
    segment.tabIndex = track.childElementCount ? -1 : 0;
    segment.style.width = (100 * s[field] / limit) + '%';
    const subtitle = venue ? venue.name : s.title || sectionName(s.key);
    const items = venue ? [
      [t('平均页数', 'Avg. pages'), number(s.avg_pages)],
      [t('正文占比', 'Body share'), percent(s.avg_share_pct)],
      [t('出现率', 'Frequency'), percent(s.presence)],
    ] : [
      [t('估算页数', 'Est. pages'), number(s.est_pages)],
      [t('正文占比', 'Body share'), percent(s.share_pct)],
    ];
    if (venue) {
      if (highlight && highlight !== s.key) segment.classList.add('dimmed');
      const ink = textColor(report.catalog.get(s.key)?.color);
      if (ink) {
        const value = number(s[field], 1) + (unit === 'share' ? '%' : '');
        segment.append(element('span', '', value));
        segment.style.color = ink;
      }
    }
    segment.setAttribute('aria-label', [subtitle, sectionName(s.key), ...items.map(pair => pair.join(' '))].join(' · '));
    const show = () => showTip(segment, s.key, subtitle, items);
    segment.onpointerenter = segment.onfocus = segment.onclick = show;
    segment.onpointerleave = event => { if (event.pointerType !== 'touch') hideTip(); };
    segment.onblur = hideTip;
    track.append(segment);
  }
  track.onkeydown = event => {
    const next = {
      ArrowLeft: event.target.previousElementSibling,
      ArrowRight: event.target.nextElementSibling,
      Home: track.firstChild,
      End: track.lastChild,
    }[event.key];
    if (!next) return;
    event.preventDefault();
    track.querySelector('[tabindex="0"]').tabIndex = -1;
    next.tabIndex = 0;
    next.focus();
  };
  return track;
}

function renderLegend(venues) {
  const used = new Set(venues.flatMap(v => v.sections
    .filter(s => s.avg_share_pct > 0 || s.avg_pages > 0).map(s => s.key)));
  if (!used.has(highlight)) highlight = null;
  const keys = [...report.catalog.keys()].filter(key => used.has(key));
  $('#legend').replaceChildren(...keys.map(key => {
    const button = element('button');
    button.type = 'button';
    button.setAttribute('aria-pressed', key === highlight);
    button.append(swatch(key), sectionName(key));
    button.onclick = () => {
      highlight = highlight === key ? null : key;
      for (const other of $('#legend').children) {
        other.setAttribute('aria-pressed', other === button && highlight !== null);
      }
      renderChart();
    };
    return button;
  }));
}

function renderChart(rows = sortedVenues()) {
  const share = unit === 'share';
  const field = share ? 'avg_share_pct' : 'avg_pages';
  const totals = rows.map(v => v.sections.reduce((sum, s) => sum + (s[field] || 0), 0));
  // 百分比可能因未识别出章节而不足百分之百。保留缺口，不把剩余章节重新归一化。
  const max = Math.max(...totals);
  const limit = share && max <= 100.1 ? 100 : 4 * Math.ceil(Math.max(max, share ? 100 : 1) / 4);
  const axis = element('div', 'chart-row axis');
  const ticks = element('div', 'ticks');
  for (let i = 0; i <= 4; i++) ticks.append(element('span', '', i * limit / 4 + (share ? '%' : '')));
  const label = highlight ? (share ? t('占比', 'Share') : t('页数', 'Pages')) : t('平均正文', 'Avg. body');
  axis.append(element('span', '', t('会议与期刊', 'Venue')), ticks, element('span', '', label));
  $('#chart').replaceChildren(axis);
  for (const venue of rows) {
    const row = element('div', 'chart-row');
    const part = venue.sections.find(s => s.key === highlight);
    const value = highlight ? (share ? percent(part?.avg_share_pct) : pages(part?.avg_pages)) : pages(venue.avg_body_pages);
    row.append(venueLink(venue), stack(venue.sections, field, limit, venue), element('span', '', value));
    $('#chart').append(row);
  }
  const hint = highlight
    ? t(`右侧显示「${sectionName(highlight)}」的${label}，再次点击图例可取消。`,
        `The values show ${sectionName(highlight)}. Select it again to reset.`)
    : t('点击图例可单独对比某一章节。', 'Select a section in the legend to compare it across venues.');
  const basis = share
    ? t('先按每篇论文已识别章节的字符数计算占比，再对全部样本取平均。无可计字符的论文按 0 计。',
        'Shares use character counts within identified sections, averaged across all papers. Papers with no identified text count as zero.')
    : t('各章页数按页内文字分布估算，合计可能与正文页数有差异。', 'Section lengths are estimated from text on each page and may not add up to the body length.');
  $('#chart-note').textContent = basis + ' ' + hint;
}

function renderPills(venues) {
  $('#pills').replaceChildren(...venues.map(venue => {
    const button = element('button', '', venue.short);
    button.type = 'button';
    button.title = venue.name;
    button.dataset.id = venue.id;
    button.onclick = () => selectVenue(venue);
    return button;
  }));
}

// 在可容纳的列数内均衡分行，避免末行只剩一个章节。
function layoutFlow() {
  const flow = $('#flow');
  const count = flow.childElementCount;
  if (!count) return;
  const capacity = Math.max(1, Math.floor((flow.clientWidth + 28) / (130 + 28)));
  const columns = Math.ceil(count / Math.ceil(count / capacity));
  flow.style.setProperty('--columns', columns);
  [...flow.children].forEach((node, i) => node.classList.toggle('turn', (i + 1) % columns === 0));
}

function renderBlueprint() {
  const outlines = selected.common_outlines
    .filter(o => (o.sequence ?? o.outline)?.length && o.count > 0)
    .sort((a, b) => b.count - a.count);
  const top = outlines[0];
  $('#flow').replaceChildren();
  $('#outline-count').textContent = '';
  if (!top) {
    $('#outline-note').textContent = t('暂无足够的章节顺序记录。', 'No section sequences are available yet.');
    return;
  }
  const tied = top.count === outlines[1]?.count;
  const lead = tied ? t('并列最常见顺序之一', 'Joint most common') : t('最常见顺序', 'Most common');
  $('#outline-count').textContent = `${lead} · ${number(top.count)} / ${number(selected.sample_count)} · ${percent(top.share_pct)}`;
  const sequence = top.sequence ?? top.outline;
  const seen = new Set();
  const note = t('参考页数取该会议全部样本中同类章节的平均总页数。',
    'Page estimates use the mean total length of each section type across all papers at this venue.');
  // 同类章节可能在顺序中多次出现，避免将合计页数重复推荐。
  sequence.forEach((key, index) => {
    const li = colored(element('li'), key);
    const stat = selected.sections.find(s => s.key === key);
    const length = seen.has(key) ? t('已计入', 'Included') : pages(stat?.avg_pages);
    li.append(element('strong', '', sectionName(key)), element('span', '', length));
    if (index < sequence.length - 1) li.append(icon('arrow'));
    seen.add(key);
    $('#flow').append(li);
  });
  $('#outline-note').textContent = note + (seen.size < sequence.length
    ? t(' 同类章节的页数只标一次。', ' Repeated types are counted once.') : '');
  layoutFlow();
}

function renderRates() {
  $('#rates').replaceChildren(...selected.sections.map(s => {
    const row = colored(element('div', 'rate'), s.key);
    const caption = element('span');
    caption.append(swatch(s.key), sectionName(s.key));
    const track = element('div', 'rate-track');
    const fill = element('i');
    fill.style.width = Math.min(100, Math.max(0, s.presence ?? 0)) + '%';
    track.append(fill);
    row.append(caption, element('b', '', percent(s.presence)), track);
    return row;
  }));
  if (!selected.sections.length) {
    $('#rates').append(element('p', 'note', t('暂无章节统计。', 'No section data available.')));
  }
}

function paperTitle(paper) {
  const title = paper.title || paper.paper_id;
  try {
    const url = new URL(paper.paper_url);
    if (url.protocol === 'https:' || url.protocol === 'http:') {
      const link = element('a', '', title);
      link.href = url.href;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.append(icon('link'));
      return link;
    }
  } catch {}
  return element('span', '', title);
}

function renderPapers() {
  const papers = selected.sample_papers;
  $('#sample-count').textContent = number(papers.length);
  $('#no-papers').hidden = papers.length > 0;
  $('#samples-wrap').hidden = !papers.length;
  const headers = $('#samples thead tr').cells;
  $('#samples tbody').replaceChildren(...papers.map(paper => {
    const row = element('tr');
    const name = element('th');
    name.scope = 'row';
    name.append(paperTitle(paper));
    row.append(name);
    const values = [paper.year, number(paper.total_pages), number(paper.body_pages)];
    values.forEach((value, i) => {
      const cell = element('td', '', value);
      cell.dataset.label = headers[i + 1].textContent;
      row.append(cell);
    });
    const mini = element('td');
    mini.append(stack(paper.sections ?? [], 'share_pct', 100));
    row.append(mini);
    return row;
  }));
}

function selectVenue(venue) {
  selected = venue;
  renderDetail();
  renderVenueFonts();
}

function renderDetail() {
  for (const button of $('#pills').children) button.setAttribute('aria-pressed', button.dataset.id === selected.id);
  $('#venue-name').textContent = selected.name;
  appendTierBadge($('#venue-name'), selected);
  const n = number(selected.sample_count);
  const median = pages(selected.median_total_pages);
  const body = pages(selected.avg_body_pages);
  $('#venue-facts').textContent = t(`${n} 篇论文 · 总页数中位数 ${median} · 平均正文 ${body}`,
    `${n} papers · Median length ${median} · Mean body ${body}`);
  renderVenueGallery();
  renderBlueprint();
  renderRates();
  renderPapers();
}

// 每张矢量文字图仅按其中位字号入一档。统计文件没有单图原值，保留区间和并列峰值。
const sizeBins = ['<6', '[6,8)', '[8,10)', '[10,12)', '>=12'];
const binLabel = bin => bin === '>=12' ? '≥12' : bin;
const figureCount = n => number(n) + t(' 张', n === 1 ? ' figure' : ' figures');

function commonSize(group) {
  const sizes = group?.median_size_distribution_pt;
  const peak = Math.max(...sizeBins.map(bin => sizes?.[bin] ?? 0));
  if (!(peak > 0)) return '—';
  return sizeBins.filter(bin => sizes[bin] === peak).map(binLabel).join(' / ') + ' pt';
}

function topFonts(group, limit) {
  if (!group?.vector_text_count || !Array.isArray(group.top_fonts)) return [];
  return group.top_fonts.filter(font => font?.family && Number.isFinite(font.count) &&
    Number.isFinite(font.share_pct) && font.share_pct >= 0 && font.share_pct <= 100).slice(0, limit);
}

// 先合并各会议的原始计数，再按矢量文字图数计算占比，避免小样本会议权重过高。
function tierFontStats(venues) {
  if (activeTier === 'all') return fontStats;
  const groups = venues.map(v => fontStats.by_venue?.[v.id]);
  if (groups.some(g => !Number.isFinite(g?.analyzed_figures) || !Number.isFinite(g.vector_text_count))) return null;
  const sum = key => groups.reduce((n, g) => n + (g[key] ?? 0), 0);
  const analyzed = sum('analyzed_figures');
  const vector = sum('vector_text_count');
  const families = new Map();
  for (const group of groups) {
    for (const font of topFonts(group, Infinity)) {
      families.set(font.family, (families.get(font.family) ?? 0) + font.count);
    }
  }
  // 未提供完整家族计数时不推算排行，字号仍可独立汇总。
  const complete = [...families.values()].reduce((a, b) => a + b, 0) === vector;
  const fonts = complete && vector ? [...families].map(([family, count]) => ({
    family, count, share_pct: +(100 * count / vector).toFixed(2),
  })).sort((a, b) => b.count - a.count) : [];
  const sizes = {};
  for (const bin of sizeBins) {
    const counts = groups.map(g => g.median_size_distribution_pt?.[bin]);
    sizes[bin] = counts.every(Number.isFinite) ? counts.reduce((a, b) => a + b, 0) : null;
  }
  return {
    analyzed_figures: analyzed, skipped_figures: sum('skipped_figures'),
    vector_text_count: vector, raster_or_outlined_count: analyzed - vector,
    vector_text_pct: analyzed ? +(100 * vector / analyzed).toFixed(2) : null,
    top_fonts: fonts, median_size_distribution_pt: sizes,
  };
}

function renderFontMetrics(group) {
  $('#font-metrics').hidden = !group;
  if (!group) return;
  const { analyzed_figures, skipped_figures, vector_text_pct, vector_text_count, raster_or_outlined_count } = group;
  const skipped = skipped_figures ? t(`跳过 ${number(skipped_figures)} 张`, `${number(skipped_figures)} skipped`) : '';
  const rasterPct = analyzed_figures ? number(100 * raster_or_outlined_count / analyzed_figures, 2) + '%' : '—';
  const metrics = [
    [t('已分析配图', 'Figures analyzed'), number(analyzed_figures), skipped],
    [t('含矢量文字', 'With vector text'), percent(vector_text_pct), figureCount(vector_text_count)],
    [t('位图或转曲', 'Raster or outlined'), rasterPct, figureCount(raster_or_outlined_count)],
  ];
  renderMetrics($('#font-metrics'), metrics);
}

function renderMetrics(target, metrics) {
  target.replaceChildren(...metrics.map(([name, value, note]) => {
    const entry = element('div');
    const dd = element('dd', '', value);
    if (note) dd.append(element('span', '', note));
    entry.append(element('dt', '', name), dd);
    return entry;
  }));
}

// 两栏共用百分比刻度，字体排行和字号分布的分母都是各栏的矢量文字图数。
function renderFontGroup(target, group) {
  const total = group?.vector_text_count;
  target.replaceChildren();
  if (!total) {
    const message = group?.analyzed_figures
      ? t('未检出含矢量文字的配图。', 'No figures with vector text.')
      : t('暂无配图字体统计。', 'No typography data available.');
    target.append(element('p', 'note', message));
    return;
  }
  const ranking = element('ol', 'font-ranking');
  for (const font of topFonts(group, 5)) {
    const item = element('li');
    item.style.setProperty('--share', font.share_pct + '%');
    item.append(element('span', '', font.family), element('span', 'note', figureCount(font.count)),
      element('b', '', percent(font.share_pct)));
    ranking.append(item);
  }
  target.append(ranking.childElementCount ? ranking : element('p', 'note',
    t('字体计数不完整，暂无排行。', 'Font counts are incomplete. Rankings are unavailable.')));
  const sizes = group.median_size_distribution_pt;
  if (!sizes) return;
  const heading = element('div', 'size-heading');
  heading.append(element('h4', '', t('中位字号分布（pt）', 'Median size distribution (pt)')),
    element('span', '', t('最常见 ', 'Most common ') + commonSize(group)));
  const bins = element('dl', 'size-bins');
  bins.setAttribute('aria-label', t('各中位字号区间的配图数', 'Figure counts by median font size'));
  for (const bin of sizeBins) {
    const column = element('div');
    const count = sizes[bin];
    column.append(element('dt', '', binLabel(bin)), element('dd', '', number(count)));
    if (Number.isFinite(count)) {
      column.style.setProperty('--fraction', count / total);
      column.title = `${binLabel(bin)} pt · ${figureCount(count)} · ${number(100 * count / total, 2)}%`;
    }
    bins.append(column);
  }
  target.append(heading, bins);
}

function renderVenueFonts() {
  if (fontStatus !== 'ready') return;
  const menu = $('#font-venue');
  if (selected) menu.value = selected.id;
  const group = fontStats.by_venue?.[menu.value];
  $('#font-venue-count').textContent = group ? figureCount(group.vector_text_count) : '';
  renderFontGroup($('#font-local'), group);
}

// 图式统计只覆盖全库。筛选层级后，改为逐会对比，避免混用不同范围的统计。
function renderFontBreakdown(venues) {
  const all = activeTier === 'all';
  const headers = $('#font-patterns thead tr').cells;
  $('#font-pattern-title').textContent = all ? t('各视觉图式常用字体', 'Font families by visual pattern')
    : t('各会议与期刊常用字体', 'Font families by venue');
  $('#font-pattern-scope').textContent = all ? t('全部会议与期刊', 'All venues') : tiers[activeTier][lang];
  headers[0].textContent = all ? t('视觉图式', 'Visual pattern') : t('会议与期刊', 'Venue');
  const rows = all
    ? Object.entries(VISUAL_PATTERNS).map(([id, pattern]) => [pattern[lang], fontStats.by_visual_pattern?.[id]])
    : venues.map(v => [v.short, fontStats.by_venue?.[v.id]]);
  $('#font-patterns tbody').replaceChildren(...rows.map(([title, group]) => {
    const fonts = topFonts(group, 3);
    const row = element('tr');
    const name = element('th', '', title);
    name.scope = 'row';
    row.append(name, element('td', '', number(group?.vector_text_count)));
    for (let i = 0; i < 3; i++) {
      const font = fonts[i];
      const cell = element('td', '', font?.family ?? '—');
      if (font) cell.append(element('span', '', percent(font.share_pct)));
      row.append(cell);
    }
    row.append(element('td', '', commonSize(group)));
    for (let i = 1; i < row.cells.length; i++) row.cells[i].dataset.label = headers[i].textContent;
    return row;
  }));
}

function renderTypography() {
  const ready = fontStatus === 'ready';
  $('#font-report').hidden = $('#font-basis').hidden = $('#font-link').hidden = !ready;
  $('#font-state').hidden = ready;
  if (!ready) {
    $('#font-retry').hidden = fontStatus === 'loading';
    $('#font-message').textContent = {
      loading: t('正在读取配图字体统计…', 'Loading figure typography…'),
      empty: t('暂无已分析的配图。', 'No figures have been analyzed yet.'),
      error: t('暂时无法读取配图字体统计。', 'Unable to load figure typography.'),
    }[fontStatus];
    return;
  }
  // 论文报告尚未加载或缺失时，仍可直接按字体统计中的会议标识切换。
  const menu = $('#font-venue');
  const venues = status === 'ready' ? visibleVenues() : Object.keys(fontStats.by_venue ?? {})
    .map(id => ({ id, short: shortNames[id] || id.replaceAll('_', ' ').toUpperCase() }));
  const group = tierFontStats(venues);
  const single = activeTier !== 'all' && venues.length === 1;
  $('#font-report').classList.toggle('single-venue', single);
  renderFontMetrics(group);
  $('#font-global-title').textContent = activeTier === 'all' ? t('全库主字体排行', 'Top fonts overall')
    : (single ? venues[0].short : tiers[activeTier][lang]) + t(' · 主字体排行', ' · Top fonts');
  $('#font-global-count').textContent = group ? figureCount(group.vector_text_count) : '';
  renderFontGroup($('#font-global'), group);
  menu.replaceChildren(...venues.map(v => new Option(v.short, v.id, false, v.id === pendingVenue)));
  menu.hidden = !venues.length;
  renderVenueFonts();
  renderFontBreakdown(venues);
}

// 图式筛选独立于会议层级。按钮和速查表显示短名，悬停时沿用画廊的完整名称。
const stylePatterns = {
  all: ['全部配图', 'All'],
  data_chart: ['数据图表', 'Data charts'],
  framework: ['系统框架', 'Framework'],
  pipeline: ['流程图', 'Pipeline'],
  conceptual: ['概念对比', 'Conceptual'],
  architecture: ['系统架构', 'Architecture'],
  sequence: ['时序图', 'Sequence'],
  taxonomy: ['分类图', 'Taxonomy'],
};
const patternName = key => t(...stylePatterns[key]);
const styleGroup = key => key === 'all' ? styleStats.overall : styleStats.by_visual_pattern?.[key];
const validHex = hex => typeof hex === 'string' && /^#[\da-f]{6}$/i.test(hex);
const pt = value => Number.isFinite(value) ? number(value) + ' pt' : '—';
const widthRange = strokes => Number.isFinite(strokes?.p25_pt) && Number.isFinite(strokes?.p75_pt)
  ? number(strokes.p25_pt) + '–' + number(strokes.p75_pt) : '—';

// 所有占比条共用 0–100% 刻度，不将最高频项拉满。
function shareBar(value) {
  const bar = element('span', 'style-share');
  if (Number.isFinite(value)) bar.style.setProperty('--share', Math.min(100, Math.max(0, value)) + '%');
  bar.append(element('b', '', percent(value)));
  return bar;
}

function hexButton(code, single) {
  const button = element('button', single ? 'color-chip' : 'palette-copy');
  button.type = 'button';
  if (single) {
    button.style.backgroundColor = code.textContent;
    button.style.color = textColor(code.textContent);
  }
  label(button, t('复制 ', 'Copy ') + code.textContent);
  button.append(icon('copy'));
  button.onclick = () => copyCode(code, t('已复制 ', 'Copied ') + code.textContent);
  return button;
}

function colorRow(color) {
  const row = element('li');
  const code = element('code', '', color.hex);
  const names = element('span', 'color-name', color['name_' + lang] || color.hex);
  const other = t('en', 'zh');
  if (color['name_' + other]) {
    const second = element('span', '', color['name_' + other]);
    second.lang = other;
    names.append(second);
  }
  const share = shareBar(color.figure_share_pct);
  share.title = figureCount(color.figure_count);
  row.append(hexButton(code, true), names, code, share);
  return row;
}

function paletteCard(combo) {
  const card = element('li');
  const strip = element('div', 'palette-strip');
  for (const hex of combo.hexes) {
    const chip = element('span');
    chip.style.backgroundColor = hex;
    chip.title = hex;
    strip.append(chip);
  }
  const code = element('code', '', combo.hexes.join(' '));
  const title = element('strong', '', combo['label_' + lang] || combo.label_en || combo.label_zh);
  const stats = element('div', 'palette-stats');
  const share = element('span', '', t('占比 ', 'Share ') + percent(combo.share_pct));
  share.title = figureCount(combo.count);
  const safe = Number.isFinite(combo.colorblind_safe_rate) ? combo.colorblind_safe_rate * safeRateScale : null;
  stats.append(share, element('span', '', t('色盲友好率 ', 'Colorblind-safe ') + percent(safe)));
  card.append(strip, title, hexButton(code, false), code, stats);
  return card;
}

// 首屏保留两组排行，长列表可在原处展开，避免截断统计文件中的组合。
function renderRanking(list, items, limit, makeRow) {
  list.replaceChildren(...items.map(makeRow));
  $('#' + list.id + '-empty').hidden = items.length > 0;
  const more = document.querySelector('[aria-controls="' + list.id + '"]');
  more.hidden = items.length <= limit;
  function expand(open) {
    for (const row of [...list.children].slice(limit)) row.hidden = !open;
    more.setAttribute('aria-expanded', open);
    more.textContent = open ? t('收起', 'Show less') : t('查看全部', 'Show all') + ' (' + number(items.length) + ')';
  }
  more.onclick = () => expand(more.getAttribute('aria-expanded') !== 'true');
  expand(!more.hidden && more.getAttribute('aria-expanded') === 'true');
}

function renderColors(group) {
  $('#color-summary').textContent = t('平均每图 ', 'Colors per figure ') + number(group.avg_colors_per_figure, 2)
    + t(' 色 · 色盲友好配图 ', ' · Colorblind-safe figures ') + percent(group.colorblind_safe_pct);
  const colors = Array.isArray(group.top_colors) ? group.top_colors.filter(c => validHex(c?.hex)) : [];
  const combos = Array.isArray(group.top_combos) ? group.top_combos.filter(c =>
    Array.isArray(c?.hexes) && [2, 3].includes(c.hexes.length) && c.hexes.every(validHex)) : [];
  renderRanking($('#color-ranking'), colors, 8, colorRow);
  renderRanking($('#palette-list'), combos, 6, paletteCard);
}

// 不设缩放视口，宽度随容器变化，线宽始终使用印刷点。分档示例与实测中位数分开绘制。
function strokeSample(width, dashed = false) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('height', '16');
  svg.setAttribute('width', '100%');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', width + 'pt');
  function line(start, end, dash) {
    const segment = document.createElementNS(ns, 'line');
    segment.setAttribute('x1', start);
    segment.setAttribute('x2', end);
    segment.setAttribute('y1', '8');
    segment.setAttribute('y2', '8');
    if (dash) segment.setAttribute('stroke-dasharray', '6 4');
    svg.append(segment);
  }
  line('0', dashed ? '46%' : '100%');
  if (dashed) line('54%', '100%', true);
  return svg;
}

const widthSamples = [
  ['hairline', '细线', 'Hairline', '<0.6', 0.4],
  ['standard', '标准线', 'Standard', '0.6–1.2', 0.9],
  ['medium', '加粗线', 'Medium', '1.2–2.0', 1.6],
  ['heavy', '粗线', 'Heavy', '>2.0', 2.4],
];

function renderStrokes(strokes) {
  const range = widthRange(strokes);
  $('#stroke-count').textContent = number(strokes.total_strokes_analyzed) + t(' 条线', ' strokes');
  $('#stroke-mean').textContent = t('平均线宽 ', 'Mean ') + pt(strokes.mean_pt);
  renderMetrics($('#stroke-metrics'), [
    [t('含矢量线条配图', 'With vector strokes'), percent(strokes.vector_stroke_pct), figureCount(strokes.vector_stroke_figures)],
    [t('中位线宽', 'Median width'), pt(strokes.median_pt), 'P25–P75 · ' + range + (range === '—' ? '' : ' pt')],
    [t('含虚线配图', 'With dashes'), percent(strokes.dashed_figure_pct),
      t('虚线占线条 ', 'Dashed strokes ') + percent(strokes.dashed_stroke_pct)],
  ]);
  const buckets = Array.isArray(strokes.width_buckets) ? strokes.width_buckets : [];
  // 同一组只用一种匹配方式，避免其他命名中的同名键导致重复取值。
  const byKey = new Map(buckets.map(bucket => [bucket?.key, bucket]));
  const useOrder = buckets.length === widthSamples.length && widthSamples.some(([key]) => !byKey.has(key));
  $('#stroke-empty').hidden = buckets.length > 0;
  $('#stroke-scale').replaceChildren(...widthSamples.map(([key, zh, en, bounds, width], index) => {
    const bucket = useOrder ? buckets[index] : byKey.get(key);
    const row = element('li', 'stroke-row');
    const name = element('span', 'stroke-bin', t(zh, en));
    name.append(element('span', '', bounds));
    const sample = element('span', 'stroke-sample');
    sample.append(strokeSample(width, true), number(width));
    row.append(name, sample, shareBar(bucket?.share_pct));
    if (bucket) row.title = (bucket['label_' + lang] || bounds + ' pt') + ' · ' + number(bucket.count) + t(' 条线', ' strokes');
    return row;
  }));
}

function renderStrokePatterns() {
  const rows = Object.keys(stylePatterns).filter(key => key !== 'all').map(key => ({
    key, strokes: styleGroup(key)?.strokes,
  }));
  const median = row => Number.isFinite(row.strokes?.median_pt) ? row.strokes.median_pt : Infinity;
  rows.sort((a, b) => median(a) - median(b));
  const rates = rows.map(row => row.strokes?.dashed_figure_pct).filter(Number.isFinite);
  const peak = Math.max(...rates);
  const leaders = rows.filter(row => row.strokes?.dashed_figure_pct === peak).map(row => patternName(row.key));
  $('#stroke-peak').hidden = leaders.length === rates.length;
  $('#stroke-peak').textContent = t('含虚线配图占比最高', 'Highest share of figures with dashes')
    + ' · ' + leaders.join(t('、', ', ')) + ' ' + percent(peak);
  $('#stroke-patterns tbody').replaceChildren(...rows.map(({ key, strokes }) => {
    const row = element('tr', key === stylePattern ? 'current-pattern' : '');
    const name = element('th', '', patternName(key));
    name.scope = 'row';
    name.title = VISUAL_PATTERNS[key]?.[lang] || name.textContent;
    name.append(element('span', '', 'n = ' + number(strokes?.vector_stroke_figures)));
    const width = element('td');
    const sample = element('span', 'stroke-sample');
    if (Number.isFinite(strokes?.median_pt)) sample.append(strokeSample(strokes.median_pt));
    sample.append(number(strokes?.median_pt));
    width.append(sample);
    const dashed = element('td', leaders.length < rates.length && strokes?.dashed_figure_pct === peak ? 'most-dashed' : '');
    dashed.append(shareBar(strokes?.dashed_figure_pct));
    row.append(name, width, element('td', '', widthRange(strokes)), dashed);
    return row;
  }));
}

function selectStylePattern(key) {
  stylePattern = key;
  for (const button of $('#style-pills').children) button.setAttribute('aria-pressed', button.dataset.pattern === key);
  const group = styleGroup(key);
  const date = new Date(styleStats.generated_at);
  $('#style-scope').textContent = [
    t('全部会议与期刊', 'All venues'),
    key === 'all' ? figureCount(styleStats.total_figures)
      : patternName(key) + ' · ' + number(group.figure_count) + ' / ' + figureCount(styleStats.total_figures),
    Number.isFinite(date.getTime()) ? date.toLocaleDateString(root.lang) : '',
  ].filter(Boolean).join(' · ');
  renderColors(group);
  renderStrokes(group.strokes ?? {});
  renderStrokePatterns();
}

function renderStyles() {
  const ready = styleStatus === 'ready';
  $('#style-state').hidden = ready;
  $('#style-report').hidden = $('#style-scope').hidden = !ready;
  if (!ready) {
    $('#style-retry').hidden = styleStatus === 'loading';
    $('#style-message').textContent = {
      loading: t('正在读取配色与线条统计…', 'Loading color and stroke statistics…'),
      missing: t('配色与线条统计尚未生成。', 'Color and stroke statistics are not available yet.'),
      empty: t('暂无已分析的配图。', 'No figures have been analyzed yet.'),
      error: t('暂时无法读取配色与线条统计。', 'Unable to load color and stroke statistics.'),
    }[styleStatus];
    return;
  }
  $('#style-pills').replaceChildren(...Object.keys(stylePatterns).map(key => {
    const button = element('button', '', patternName(key));
    button.type = 'button';
    button.dataset.pattern = key;
    button.title = VISUAL_PATTERNS[key]?.[lang] || button.textContent;
    button.disabled = !(styleGroup(key)?.figure_count > 0);
    button.onclick = () => selectStylePattern(key);
    return button;
  }));
  selectStylePattern(styleGroup(stylePattern)?.figure_count > 0 ? stylePattern : 'all');
}

async function loadStyleStats() {
  styleStatus = 'loading';
  renderStyles();
  try {
    const response = await fetch('./data/style_stats.json');
    if (!response.ok) {
      styleStatus = response.status === 404 ? 'missing' : 'error';
    } else {
      const data = await response.json();
      if (!Number.isFinite(data?.total_figures) || !Number.isFinite(data?.overall?.figure_count)) {
        throw new Error('配色与线条统计格式有误');
      }
      styleStats = data;
      // 仅组合友好率可能以小数表示，整份报告统一换算，其余百分数字段直接使用。
      safeRateScale = Object.keys(stylePatterns).some(key => {
        const combos = styleGroup(key)?.top_combos;
        return Array.isArray(combos) && combos.some(combo => combo?.colorblind_safe_rate > 1);
      }) ? 1 : 100;
      styleStatus = data.total_figures > 0 && data.overall.figure_count > 0 ? 'ready' : 'empty';
    }
  } catch {
    styleStatus = 'error';
  }
  renderStyles();
}

async function loadFigureStats() {
  try {
    const response = await fetch('./data/stats.json');
    if (!response.ok) return;
    const data = await response.json();
    if (!data?.by_venue || typeof data.by_venue !== 'object' || Array.isArray(data.by_venue)) return;
    figureCounts = Object.fromEntries(Object.entries(data.by_venue)
      .filter(([, count]) => Number.isSafeInteger(count) && count >= 0));
  } catch {
    return;
  }
  if (status === 'ready') {
    renderComparison();
    renderVenueGallery();
  }
}

async function loadFontStats() {
  fontStatus = 'loading';
  renderTypography();
  try {
    const response = await fetch('./data/font_stats.json');
    if (!response.ok) throw new Error('字体统计请求失败');
    const data = await response.json();
    if (![data?.analyzed_figures, data?.vector_text_count, data?.raster_or_outlined_count].every(Number.isFinite) ||
        data.analyzed_figures !== data.vector_text_count + data.raster_or_outlined_count) {
      throw new Error('字体统计格式有误');
    }
    fontStats = data;
    fontStatus = data.analyzed_figures > 0 ? 'ready' : 'empty';
  } catch {
    fontStatus = 'error';
  }
  renderTypography();
}

async function loadReport() {
  status = 'loading';
  renderShell();
  try {
    const response = await fetch('./data/venue_anatomy.json');
    if (!response.ok) {
      status = response.status === 404 ? 'missing' : 'error';
    } else {
      report = prepare(await response.json());
      // 仅沿用用户在字体区主动选择的会议，避免请求返回顺序改变默认会议。
      selected = report.venues.find(v => v.id === pendingVenue) ?? report.venues[0];
      pendingVenue = undefined;
      status = report.total > 0 && selected ? 'ready' : 'empty';
    }
  } catch {
    status = 'error';
  }
  renderShell();
}

$('#language').onclick = () => {
  lang = t('en', 'zh');
  save('lang', lang);
  renderShell();
  renderStyles();
};
$('#theme').onclick = () => {
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  save('theme', root.dataset.theme);
  updateTheme();
};
for (const button of $('#units').children) {
  button.onclick = () => {
    unit = button.dataset.unit;
    for (const item of $('#units').children) item.setAttribute('aria-pressed', item === button);
    renderChart();
  };
}
$('#retry').onclick = loadReport;
$('#font-retry').onclick = loadFontStats;
$('#style-retry').onclick = loadStyleStats;
$('#font-venue').onchange = event => {
  const venue = report?.venues.find(v => v.id === event.target.value);
  if (venue) selectVenue(venue);
  else {
    pendingVenue = event.target.value;
    renderVenueFonts();
  }
};
let toastTimer;
async function copyCode(code, message) {
  const toast = $('#toast');
  try {
    await navigator.clipboard.writeText(code.textContent);
    toast.textContent = message;
  } catch {
    // 未开放剪贴板权限时选中完整内容，便于手动复制。
    const range = document.createRange();
    range.selectNodeContents(code);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    toast.textContent = t('内容已选中，请手动复制。', 'Text selected. Copy it manually.');
  }
  clearTimeout(toastTimer);
  toast.hidden = false;
  toastTimer = setTimeout(() => { toast.hidden = true; }, 2400);
}
$('#copy').onclick = () => copyCode($('.commands code'), t('命令已复制', 'Command copied'));
document.addEventListener('pointerdown', event => {
  if (!event.target.closest('.segment')) hideTip();
});
document.addEventListener('keydown', event => { if (event.key === 'Escape') hideTip(); });
document.addEventListener('scroll', positionTip, true);
window.addEventListener('resize', hideTip);
window.addEventListener('resize', layoutFlow);

loadReport();
loadFontStats();
loadFigureStats();
loadStyleStats();
