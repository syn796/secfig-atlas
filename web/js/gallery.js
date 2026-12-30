import { PAPER_TIERS, VENUE_TIERS, POPULAR } from './search.js';
import { bindImageFallback, resolveAssetUrl } from './asset_loader.js';
import { recentDay } from './recent.js';
import { initHoverPreview } from './hover_preview.js';

const icons = {
  heart: 'M20.8 4.8a5.5 5.5 0 0 0-7.8 0L12 5.85l-1.05-1.06a5.5 5.5 0 0 0-7.8 7.8L12 21.1l8.8-8.55a5.5 5.5 0 0 0 0-7.75Z',
  fullscreen: 'M9 9 3 3m0 5V3h5M15 9l6-6m-5 0h5v5M9 15l-6 6m0-5v5h5M15 15l6 6m-5 0h5v-5',
  exitFullscreen: 'M3 3l6 6m0-5v5H4M21 3l-6 6m5 0h-5V4M3 21l6-6m-5 0h5v5M21 21l-6-6m0 5v-5h5',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
};

export function icon(name) {
  if (Object.hasOwn(icons, name)) {
    return `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="${icons[name]}"/></svg>`;
  }
  return `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
}

// 索引中的论文文本、路径与标签按纯文本处理。
const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => entities[c]);

function urlFor(value) {
  if (!value) return '';
  try {
    const url = new URL(value, document.baseURI);
    return ['http:', 'https:'].includes(url.protocol) ? escape(url.href) : '';
  } catch { return ''; }
}

function button(action, glyph, title, pressed, extra = '') {
  const state = pressed === undefined ? '' : `aria-pressed="${pressed}"`;
  return `<button type="button" class="square" data-action="${action}" title="${escape(title)}"
    aria-label="${escape(title)}" ${state} ${extra}>${icon(glyph)}</button>`;
}

function colors(figure) {
  return (figure.palette ?? []).filter(c => /^#[0-9a-f]{6}$/i.test(c.hex)).slice(0, 5);
}

function chips(items) {
  return items.map(value => `<span class="chip">${escape(value)}</span>`).join('');
}

// 与 pipeline.build_index 的缩略图上限一致。细线和小字号文字预留 25% 采样余量。
const THUMB_WIDTH = 640;
function figureRatio(figure) {
  const ratio = figure.width / figure.height;
  return Number.isFinite(ratio) && ratio > 0 ? ratio : 1.6;
}

function cardImagePath(figure, width, height, density = 1) {
  // object-fit: contain 下，竖图只占据容器的一部分宽度。
  const pixels = Math.min(width, height * figureRatio(figure)) * density;
  return figure.preview_path && figure.width > THUMB_WIDTH && pixels * 1.25 > THUMB_WIDTH
    ? figure.preview_path : figure.thumb_path;
}

// 分享时保留部署子路径，去掉当前用户的搜索、筛选、分页和收藏视图。
export function figureLink(href, id) {
  const url = new URL(href);
  url.search = '';
  url.hash = '';
  url.searchParams.set('fig', id);
  return url.href;
}

function syncFigureUrl(id) {
  const url = new URL(location.href);
  if (id) url.searchParams.set('fig', id);
  else url.searchParams.delete('fig');
  if (url.href !== location.href) history.replaceState(history.state, '', url);
}

export function createGallery({ t, categoryName, patternName, venueName, layoutName, references, onReferenceChange, likes,
  toast, copy, recent, onRemoveRecent, onRecentClose }) {
  const grid = document.querySelector('#gallery');
  const recentList = document.querySelector('#recent-list');
  const pager = document.querySelector('#pagination');
  const anchor = document.querySelector('.results-bar') || grid;
  const bar = document.querySelector('#comparison');
  const lightbox = document.querySelector('#lightbox');
  const compare = document.querySelector('#compare');
  const selected = new Map();
  const PAGE_SIZES = [24, 36, 60, 96];
  const PAGE_SIZE_KEY = 'secfig.page_size';
  let pageSize = (() => {
    try {
      const saved = Number(localStorage.getItem(PAGE_SIZE_KEY));
      if (PAGE_SIZES.includes(saved)) return saved;
    } catch {}
    return 36;
  })();
  let results = [];
  // 从最近浏览进入时，翻图使用打开前的顺序，不影响原有筛选结果。
  let viewing = [];
  let recentResults = [];
  const figuresFor = target => target.closest('.recent-entry') ? recentResults : results;
  const cancelPreview = initHoverPreview(document.querySelector('.workspace'),
    (index, thumb) => figuresFor(thumb)[index], figureRatio);
  let categoryFilter = [];
  let sort = 'quality';
  let page = 1;
  let current = 0;
  let zoom = 1;
  let isFullscreen = false;

  function referenceLabel(saved) {
    return saved ? t('移出蓝图参考', 'Remove reference') : t('加入蓝图参考', 'Save as reference');
  }
  function compareLabel(checked) {
    return checked ? t('移出对比', 'Remove from comparison') : t('加入对比', 'Add to comparison');
  }

  function patternBadge(figure, compact = false) {
    const id = figure.visual_pattern;
    return `<span class="pattern-badge" title="${escape(patternName(id))}">
      ${icon(id)}${escape(patternName(id, compact))}</span>`;
  }

  function tierName(f) {
    return t(...PAPER_TIERS[f.paper_tier].label);
  }

  function tierBadge(f, compact = false) {
    const tier = PAPER_TIERS[f.paper_tier];
    const name = tierName(f);
    const raw = [...(f.awards ?? []), ...(f.artifact_badges ?? [])];
    const hint = [name, ...raw].join(' · ');
    return `<span class="badge paper-tier-badge" data-paper-tier="${f.paper_tier}" title="${escape(hint)}">
      ${icon(tier.icon)}${compact ? t(...tier.short) : name}</span>`;
  }

  function cardBadges(f) {
    // 小卡片只标记论文奖，详情保留原始奖项与研究制品徽章。
    return f.paper_tier === 'best_paper' ? tierBadge(f, true) : '';
  }

  function paperDetails(f) {
    const venue = VENUE_TIERS[f.venue_tier];
    const badgeNames = { Available: '已公开', Functional: '功能可用', Reproduced: '结果已复现' };
    const badges = (f.artifact_badges ?? []).map(name => {
      const text = Object.hasOwn(badgeNames, name) ? t(`${name} · ${badgeNames[name]}`, name) : name;
      return `<span class="badge artifact">${icon('artifact')}${escape(text)}</span>`;
    });
    return `<dl class="figure-labels paper-details">
      <dt>${t('荣誉与制品', 'Honors & artifacts')}</dt><dd class="chips">${tierBadge(f)}</dd>
      ${f.awards?.length ? `<dt>${t('奖项名称', 'Awards')}</dt>
        <dd class="award-names">${f.awards.map(name => `<span>${escape(name)}</span>`).join('')}</dd>` : ''}
      <dt>${t('会议与期刊层级', 'Venue tier')}</dt><dd>${venue ? t(...venue) : t('未分级', 'Unclassified')}</dd>
      <dt>${t('Artifact 徽章', 'Artifact badges')}</dt><dd class="chips">${badges.join('') || t('未记录', 'None recorded')}</dd>
    </dl>`;
  }

  function imageSource(path) {
    const src = path ? `data-asset-path="${escape(path)}" src="${escape(resolveAssetUrl(path))}" ` : '';
    return src + 'referrerpolicy="no-referrer"';
  }

  // 等布局完成再设置首个 src，避免大图首屏同时下载两份 WebP。
  const failedPreviews = new WeakSet();
  const imageSizes = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(entries => {
    for (const { target, contentRect } of entries) {
      if (!target.isConnected || !contentRect.width || !contentRect.height) continue;
      const figure = figuresFor(target)[target.closest('.card').dataset.index];
      const path = failedPreviews.has(target) ? figure.thumb_path
        : cardImagePath(figure, contentRect.width, contentRect.height, window.devicePixelRatio);
      if (target.dataset.assetPath !== path) bindImageFallback(target, path);
    }
  });

  function observeImages() {
    if (!imageSizes) return;
    imageSizes.disconnect();
    for (const container of [grid, recentList]) {
      for (const img of container.querySelectorAll('.thumbnail img')) imageSizes.observe(img);
    }
  }

  // 在不同缩放比例的屏幕之间移动窗口，卡片的 CSS 宽度可能保持不变。
  function watchDensity() {
    if (!imageSizes || !window.matchMedia) return;
    window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`).addEventListener('change', () => {
      observeImages();
      watchDensity();
    }, { once: true });
  }
  watchDensity();

  function image(figure, preview = false) {
    const path = preview ? figure.preview_path || figure.thumb_path : imageSizes ? null : figure.thumb_path;
    const alt = preview ? escape(figure.caption || figure.title) : '';
    return `<span class="media skeleton">
      <img ${imageSource(path)} alt="${alt}" loading="${preview ? 'eager' : 'lazy'}" decoding="async">
      <span class="broken">${icon('image')}${t('图片暂不可用', 'Image unavailable')}</span>
    </span>`;
  }

  // 捕获阶段统一监听，不必为每张懒加载缩略图单独绑定事件。
  function imageDone(event) {
    const media = event.target.closest?.('.media');
    if (!media) return;
    // 高清预览在所有图源都失败后，保留缩略图，并避免窗口缩放时反复重试。
    if (event.type === 'error' && (event.currentTarget === grid || event.currentTarget === recentList)) {
      const figure = figuresFor(event.target)[event.target.closest('.card').dataset.index];
      if (figure?.thumb_path && figure.preview_path === event.target.dataset.assetPath && figure.thumb_path !== figure.preview_path) {
        failedPreviews.add(event.target);
        bindImageFallback(event.target, figure.thumb_path);
        return;
      }
    }
    media.classList.remove('skeleton');
    media.classList.toggle('failed', event.type === 'error');
  }
  for (const container of [grid, recentList, compare, lightbox]) {
    container.addEventListener('load', imageDone, true);
    container.addEventListener('error', imageDone, true);
  }

  function heart(f) {
    if (!likes) return '';
    return `<button class="like" type="button" data-action="like" data-id="${escape(f.figure_id)}">
      ${icon('heart')}<span></span></button>`;
  }

  function syncLikes() {
    if (!likes) return;
    for (const panel of [grid, lightbox]) {
      for (const el of panel.querySelectorAll('[data-action="like"]')) {
        const id = el.dataset.id;
        const liked = likes.has(id);
        const row = likes.counts.get(id);
        const total = Math.max(Number(liked), row?.total ?? 0);
        const pending = likes.pending.has(id);
        const loading = likes.state === 'loading';
        const offline = likes.state === 'offline';
        const action = liked ? t('取消点赞', 'Unlike') : t('点赞', 'Like');
        const label = loading ? t('正在加载点赞数', 'Loading likes')
          : offline ? t('点赞暂不可用，点击重试', 'Likes unavailable. Retry')
          : t(`${action} · 累计 ${total} 赞`, `${action} · ${total} total likes`);
        updateButton(el, liked, label);
        el.querySelector('span').textContent = loading || offline ? '—'
          : total < 1000 ? String(total) : (total / 1000).toFixed(1).replace(/\.0$/, '') + 'k';
        el.disabled = loading;
        el.setAttribute('aria-busy', pending);
        el.setAttribute('aria-disabled', loading || pending);
        const period = el.closest('.card')?.querySelector('.like-period');
        if (period) {
          const n = row?.[POPULAR[sort]] || 0;
          const days = sort === 'hot7' ? 7 : 30;
          period.hidden = !n || offline;
          period.textContent = t(`近 ${days} 天 ${n} 赞`, `${n} in ${days}d`);
        }
      }
    }
  }

  function card(f, i) {
    const saved = references.has(f.figure_id);
    const rank = Object.hasOwn(POPULAR, sort) ? i + 1 : 0;
    const rankName = rank ? t(`第 ${rank} 名`, `Rank ${rank}`) : '';
    const checked = selected.has(f.figure_id);
    const maxWidth = Number.isFinite(f.width) && f.width > 0 ? f.width + 'px' : '100%';
    // 仅次要方向命中筛选时，卡片显示命中的方向。详情页仍列出所有方向。
    const category = [f.category, ...(f.secondary_categories ?? [])]
      .find(id => categoryFilter.includes(id)) ?? f.category;
    const swatches = colors(f).map(c => `<i style="background:${c.hex}"></i>`).join('');
    return `<article class="card" data-index="${i}" data-paper-tier="${f.paper_tier}">
      <button class="open-figure" type="button" data-action="view" aria-label="${rank ? rankName + ' · ' : ''}Fig. ${escape(f.figure_number)} · ${escape(patternName(f.visual_pattern))} · ${tierName(f)} · ${escape(f.title)}">
        <span class="thumbnail" style="--figure-ratio:${figureRatio(f)};--figure-width:${maxWidth}">
          ${rank ? `<span class="rank-badge" data-rank="${rank}" title="${rankName} · ${escape(patternName(f.visual_pattern))}">
            <b>${String(rank).padStart(2, '0')}</b><span>${escape(patternName(f.visual_pattern, true))}</span>
          </span>` : patternBadge(f, true)}
          ${image(f)}
        </span>
        <span class="card-body">
          <span class="meta">
            <span class="venue">${escape(venueName(f))} ${escape(f.year)}</span>
            <span class="number">Fig. ${escape(f.figure_number)}</span>
            ${cardBadges(f)}
            ${sort === 'hot7' || sort === 'hot30' ? '<span class="like-period" hidden></span>' : ''}
          </span>
          <span class="card-title">${escape(f.title)}</span>
          <span class="card-foot"><span class="category">${escape(categoryName(category))}</span>
            <span class="mini-palette">${swatches}</span>
          </span>
        </span>
      </button>
      ${heart(f)}
      <div class="card-actions" style="min-width:max-content; gap:min(6px, 1vw)">
        ${button('save', 'bookmark', referenceLabel(saved), saved)}
        ${button('compare', 'compare', compareLabel(checked), checked)}
        ${button('studio', 'studio', t('以此图打开蓝图工坊', 'Open in Blueprint Studio'))}
      </div>
    </article>`;
  }

  function recentCard({ figure: f, at }, index) {
    const saved = references.has(f.figure_id);
    const date = at && new Date(at);
    const time = date && date.toTimeString().slice(0, 5);
    return `<article class="card recent-entry" data-index="${index}">
      <button class="recent-open" type="button" data-action="view" aria-label="Fig. ${escape(f.figure_number)} · ${escape(f.title)}">
        <span class="thumbnail">${image(f)}</span>
        <span class="recent-copy">
          <span class="meta">
            <span class="venue">${escape(venueName(f))} ${escape(f.year)}</span>
            <span class="number">Fig. ${escape(f.figure_number)}</span>
            <span class="recent-pattern">${icon(f.visual_pattern)}${escape(patternName(f.visual_pattern, true))}</span>
          </span>
          <strong title="${escape(f.title)}">${escape(f.title)}</strong>
          ${f.caption ? `<span class="recent-caption">${escape(f.caption)}</span>` : ''}
        </span>
      </button>
      ${date ? `<time datetime="${date.toISOString()}" title="${date.toLocaleString(t('zh-CN', 'en-US'))}">${icon('clock')}${time}</time>` : ''}
      <div class="recent-actions">
        ${button('save', 'bookmark', referenceLabel(saved), saved)}
        ${button('remove', 'close', t('从最近浏览中移除', 'Remove from history'))}
      </div>
    </article>`;
  }

  // 最近浏览不受画廊分页影响。搜索后，灯箱沿着当前可见的时间顺序翻图。
  function renderRecent(entries) {
    cancelPreview();
    recentResults = entries.map(entry => entry.figure);
    const today = new Date();
    let day;
    recentList.innerHTML = entries.map((entry, i) => {
      const label = recentDay(entry.at, t, today);
      const heading = label !== day ? `<h3 class="recent-day">${escape(label)}</h3>` : '';
      day = label;
      return heading + recentCard(entry, i);
    }).join('');
    observeImages();
  }

  // 同步当前页码到 URL，便于分享与刷新后停留在同一页。
  function syncPageUrl(push) {
    try {
      const url = new URL(location.href);
      if (page > 1) url.searchParams.set('page', String(page));
      else url.searchParams.delete('page');
      if (url.href !== location.href) history[push ? 'pushState' : 'replaceState'](null, '', url);
    } catch {}
  }

  // 生成紧凑的页码列表：首页、省略号、当前页邻近页码与尾页。
  function buildPageNumbers(currentPage, totalPages) {
    if (totalPages <= 7) return Array.from({ length: totalPages }, (_, i) => i + 1);
    const pages = [1];
    const start = Math.max(2, currentPage - 1);
    const end = Math.min(totalPages - 1, currentPage + 1);
    if (start > 2) pages.push('…');
    for (let p = start; p <= end; p++) pages.push(p);
    if (end < totalPages - 1) pages.push('…');
    pages.push(totalPages);
    return pages;
  }

  function renderPagination(startIdx, endIdx, totalPages) {
    if (!pager) return;
    if (!results.length) {
      pager.hidden = true;
      pager.replaceChildren();
      return;
    }
    pager.hidden = false;
    const nums = buildPageNumbers(page, totalPages).map(item => {
      if (item === '…') return '<span class="page-ellipsis" aria-hidden="true">…</span>';
      const active = item === page;
      return `<button type="button" class="page-btn ${active ? 'active' : ''}" data-page="${item}" ${active ? 'aria-current="page"' : ''}>${item}</button>`;
    }).join('');
    const sizeOpts = PAGE_SIZES.map(n =>
      `<option value="${n}" ${n === pageSize ? 'selected' : ''}>${t(`${n} 张/页`, `${n} / page`)}</option>`
    ).join('');
    const summary = t(
      `第 ${startIdx + 1}–${endIdx} 张 / 共 ${results.length.toLocaleString('zh-CN')} 张`,
      `${startIdx + 1}–${endIdx} of ${results.length.toLocaleString('en-US')}`
    );
    pager.innerHTML = `
      <div class="page-summary">${summary}</div>
      <div class="page-controls" role="group" aria-label="${t('页码切换', 'Page navigation')}">
        <button type="button" class="page-btn page-nav" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}>
          ${icon('left')}<span>${t('上一页', 'Prev')}</span>
        </button>
        <div class="page-numbers">${nums}</div>
        <button type="button" class="page-btn page-nav" data-page="${page + 1}" ${page >= totalPages ? 'disabled' : ''}>
          <span>${t('下一页', 'Next')}</span>${icon('right')}
        </button>
      </div>
      <div class="page-extras">
        <form class="page-jump" novalidate>
          <label>
            <span>${t('跳至', 'Go to')}</span>
            <input type="number" min="1" max="${totalPages}" value="${page}" inputmode="numeric" aria-label="${t('跳转页码', 'Jump to page')}">
            <span>/ ${totalPages}</span>
          </label>
        </form>
        <select class="page-size" aria-label="${t('每页数量', 'Items per page')}">${sizeOpts}</select>
      </div>`;
  }

  function renderPage(navigate = false) {
    cancelPreview();
    const totalPages = Math.max(1, Math.ceil(results.length / pageSize));
    page = Math.min(Math.max(1, page), totalPages);
    const start = (page - 1) * pageSize;
    const end = Math.min(start + pageSize, results.length);
    const cards = results.slice(start, end).map((item, i) => card(item, start + i));
    grid.innerHTML = cards.join('');
    syncLikes();
    observeImages();
    renderPagination(start, end, totalPages);
    syncPageUrl(navigate);
    if (navigate) {
      const top = anchor.getBoundingClientRect().top + window.scrollY - 84;
      window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
    }
  }

  if (pager) {
    pager.addEventListener('click', event => {
      const btn = event.target.closest('[data-page]');
      if (!btn || btn.disabled) return;
      const target = Number(btn.dataset.page);
      if (Number.isInteger(target) && target !== page) {
        page = target;
        renderPage(true);
      }
    });
    pager.addEventListener('change', event => {
      const select = event.target.closest('.page-size');
      if (!select) return;
      const nextSize = Number(select.value);
      if (PAGE_SIZES.includes(nextSize) && nextSize !== pageSize) {
        pageSize = nextSize;
        try { localStorage.setItem(PAGE_SIZE_KEY, String(pageSize)); } catch {}
        page = 1;
        renderPage(true);
      }
    });
    pager.addEventListener('submit', event => {
      const jump = event.target.closest('.page-jump');
      if (!jump) return;
      event.preventDefault();
      const input = jump.querySelector('input');
      const totalPages = Math.max(1, Math.ceil(results.length / pageSize));
      const target = Math.min(Math.max(1, Math.floor(Number(input.value) || 1)), totalPages);
      input.value = String(target);
      if (target !== page) {
        page = target;
        renderPage(true);
      }
    });
  }

  function updateButton(control, active, title) {
    control.setAttribute('aria-pressed', active);
    control.setAttribute('aria-label', title);
    control.title = title;
  }

  function syncReferences() {
    function syncButton(panel, figure) {
      const saved = references.has(figure.figure_id);
      updateButton(panel.querySelector('[data-action="save"]'), saved, referenceLabel(saved));
    }
    for (const card of grid.querySelectorAll('[data-index]')) {
      syncButton(card, results[card.dataset.index]);
    }
    for (const card of recentList.querySelectorAll('[data-index]')) {
      syncButton(card, recentResults[card.dataset.index]);
    }
    if (lightbox.open) syncButton(lightbox, viewing[current]);
  }

  function toggleReference(figure) {
    const id = figure.figure_id;
    const saved = !references.has(id);
    onReferenceChange(id, saved);
    toast(saved ? t('已加入蓝图参考', 'Reference saved') : t('已移出蓝图参考', 'Reference removed'));
  }

  function openFigureInStudio(f) {
    const app = window.SecFigApp;
    // 收藏已按配图 ID 去重，只在本次打开时将当前图置顶，保留原收藏顺序。
    const others = app.getSelectedReferenceFigures().filter(ref => ref.figure_id !== f.figure_id);
    if (!references.has(f.figure_id)) app.addReferenceIds?.([f.figure_id]);
    return app.openStudio([f, ...others], { focusFigureId: f.figure_id, openCompare: true });
  }

  function toggleComparison(figure, control) {
    const id = figure.figure_id;
    if (selected.has(id)) selected.delete(id);
    else if (selected.size >= 2) return toast(t('最多对比两张配图，请先移除一张', 'Remove a figure before adding another.'));
    else {
      selected.set(id, figure);
      if (selected.size === 1) toast(t('再选择一张配图即可对比', 'Select one more figure to compare.'));
    }
    updateButton(control, selected.has(id), compareLabel(selected.has(id)));
    renderBar();
  }

  function cardAction(event) {
    const control = event.target.closest('[data-action]');
    if (!control) return;
    const index = Number(control.closest('[data-index]').dataset.index);
    const items = figuresFor(control);
    switch (control.dataset.action) {
      case 'like': likes.toggle(items[index].figure_id); break;
      case 'save': toggleReference(items[index]); break;
      case 'remove': onRemoveRecent(items[index].figure_id, index); break;
      case 'compare': toggleComparison(items[index], control); break;
      case 'studio': openFigureInStudio(items[index]); break;
      case 'view': showFigure(index, items); break;
    }
  }
  grid.addEventListener('click', cardAction);
  recentList.addEventListener('click', cardAction);

  function palette(figure) {
    const entries = colors(figure);
    if (!entries.length) return '—';
    const safe = figure.colorblind_safe ?? true;
    return `<div class="palette">
      ${entries.map(c => `<button type="button" data-hex="${c.hex}" style="--swatch:${c.hex}"
        title="${t('复制', 'Copy')} ${c.hex} · ${Math.round(c.ratio * 100)}%">${c.hex}</button>`).join('')}
      </div><span class="color-check ${safe ? 'passes' : ''}">${icon('eye')}
      ${safe ? t('色盲友好 · 通过红绿区分检查', 'Colorblind friendly · Red/green check passed')
        : t('红绿色觉区分度不足', 'Limited red/green distinction')}</span>`;
  }

  function notes(figure) {
    return figure.reviewer_notes?.length
      ? `<ul class="notes">${figure.reviewer_notes.map(note => `<li>${escape(note)}</li>`).join('')}</ul>`
      : '—';
  }

  function typography(info) {
    if (!info) return '';
    const title = t('图内字体与字号', 'Figure Typography');
    if (info.text_layer === 'raster_or_outlined') {
      return `<section class="figure-type">
        <h3>${title}</h3>
        <p>${t('位图或已转曲矢量（无内嵌 PDF 文本层）', 'Raster image or outlined vectors (no embedded PDF text layer)')}</p>
      </section>`;
    }
    if (info.text_layer !== 'vector_text') return '';

    const styles = {
      serif: t('衬线', 'Serif'), 'sans-serif': t('无衬线', 'Sans-Serif'),
      monospace: t('等宽', 'Monospace'), mixed: t('混合', 'Mixed'),
      math: t('数学与符号', 'Math / Symbol'),
    };
    const style = styles[info.font_style] || t('风格未知', 'Unknown style');
    const { min, max, median } = info.font_size_pt ?? {};
    const range = Number.isFinite(min) && Number.isFinite(max) ? `${min}–${max} pt` : '—';
    // 主字体按家族合并，明细保留原名字体及其在全图中的字符占比。
    const fonts = Array.isArray(info.fonts) ? info.fonts : [];
    const rows = fonts.filter(font => Number.isFinite(font?.share_pct) && font.share_pct >= 0 && font.share_pct <= 100)
      .slice(0, 4).map(font => {
        const hint = [font.family, styles[font.style]].filter(Boolean).join(' · ');
        return `<li><span title="${escape(hint)}">${escape(font.raw_name || font.family || '—')}</span>
          <i aria-hidden="true" style="--share:${font.share_pct}%"></i><b>${font.share_pct}%</b></li>`;
      }).join('');
    return `<section class="figure-type">
      <h3>${title}<span class="chip">${escape(style)}</span></h3>
      <p>${t('主字体', 'Primary family')} <strong>${escape(info.primary_font || '—')}</strong></p>
      <div class="font-sizes">
        <span>${t('字号范围', 'Range')} <b>${range}</b></span>
        <span>${t('中位字号', 'Median')} <b>${Number.isFinite(median) ? median + ' pt' : '—'}</b></span>
      </div>
      ${rows ? `<p class="font-note">${t('各字体字符占比', 'Share of characters by font')}</p>
        <ul class="font-shares">${rows}</ul>` : ''}
    </section>`;
  }

  function sources(f) {
    return [
      [f.paper_url, t('论文原文', 'Paper')], [f.pdf_url, 'PDF'],
      [f.artifact_url, /^(https?:\/\/)?(www\.)?github\.com\//i.test(f.artifact_url) ? 'GitHub Artifact' : 'Artifact'],
    ].map(([url, name]) => {
      const href = urlFor(url);
      return href ? `<a href="${href}" target="_blank" rel="noopener noreferrer">${name}${icon('link')}</a>` : '';
    }).join('');
  }

  function details(f) {
    const categories = [f.category, ...(f.secondary_categories ?? [])].map(categoryName);
    return `<div class="details">
      <div class="meta"><span class="venue">${escape(f.venue_name || venueName(f))} ${escape(f.year)}</span>${heart(f)}</div>
      <h2 id="paper-title">${escape(f.title)}</h2>
      <p class="authors">${escape(f.authors?.join(', '))}</p>
      ${paperDetails(f)}
      <dl class="figure-labels">
        <dt>${t('视觉图式', 'Visual pattern')}</dt><dd>${patternBadge(f)}</dd>
        <dt>${t('研究方向', 'Security domain')}</dt><dd class="chips">${chips(categories)}</dd>
      </dl>
      ${f.tags?.length ? `<div class="chips">${chips(f.tags)}</div>` : ''}
      <div class="specs">
        <span>${layoutName(f.column_layout)}</span><span>${escape(f.width)} × ${escape(f.height)} px</span>
        <span>${t('质量分', 'Quality')} ${f.quality_score.toFixed(1)}</span>
      </div>
      ${typography(f.font_info)}
      <h3>${t('原始图注', 'Original caption')}</h3>
      <p class="caption">${escape(f.caption || '—')}</p>
      <h3>${t('审稿人视角', 'Reviewer notes')}</h3>${notes(f)}
      <h3>${t('推荐绘制工具', 'Suggested tools')}</h3>
      <div class="chips">${chips(f.suggested_tools ?? []) || '—'}</div>
      <h3>${t('学术色板', 'Figure palette')}</h3>${palette(f)}
      <div class="sources">${sources(f)}</div>
    </div>`;
  }

  // 宽高均以适应窗口时的预览区域为基准，缩放后仍能滚动到四个边角。
  function setZoom(value) {
    const stage = lightbox.querySelector('.stage');
    const media = stage.querySelector('.media');
    const cx = (stage.scrollLeft + stage.clientWidth / 2) / stage.scrollWidth;
    const cy = (stage.scrollTop + stage.clientHeight / 2) / stage.scrollHeight;
    zoom = Math.max(1, Math.min(value, 4));
    media.style.width = media.style.height = zoom * 100 + '%';
    stage.classList.toggle('zoomed', zoom > 1);
    stage.scrollLeft = cx * stage.scrollWidth - stage.clientWidth / 2;
    stage.scrollTop = cy * stage.scrollHeight - stage.clientHeight / 2;
    lightbox.querySelector('output').textContent = Math.round(zoom * 100) + '%';
    const focused = document.activeElement?.dataset.action;
    if ((zoom === 1 && focused === 'minus') || (zoom === 4 && focused === 'plus')) {
      stage.focus({ preventScroll: true });
    }
    lightbox.querySelector('[data-action="minus"]').disabled = zoom === 1;
    lightbox.querySelector('[data-action="plus"]').disabled = zoom === 4;
  }

  function fullscreenLabel() {
    return isFullscreen ? t('退出全屏', 'Exit fullscreen') : t('全屏看图', 'View fullscreen');
  }

  function applyFullscreenLayout() {
    lightbox.classList.toggle('is-fullscreen', isFullscreen);
    // 窄屏下预览区原本只占半屏，全屏时占满工具栏下方的空间。
    lightbox.querySelector('.viewer').style.height = isFullscreen ? '100%' : '';
  }

  async function setFullscreen(active) {
    isFullscreen = active;
    applyFullscreenLayout();
    const control = lightbox.querySelector('[data-action="fullscreen"]');
    updateButton(control, active, fullscreenLabel());
    control.innerHTML = icon(active ? 'exitFullscreen' : 'fullscreen');
    try {
      if (active) await lightbox.requestFullscreen?.();
      // 等待原生全屏期间也可能已关闭灯箱或切回普通模式。
      if (!isFullscreen && document.fullscreenElement === lightbox) await document.exitFullscreen?.();
    } catch {
      // 部分浏览器拒绝对话框进入原生全屏，保留铺满视口的样式。
    }
  }

  document.addEventListener('fullscreenchange', () => {
    if (isFullscreen && document.fullscreenElement !== lightbox) setFullscreen(false);
  });
  lightbox.addEventListener('cancel', event => {
    if (!isFullscreen || document.fullscreenElement === lightbox) return;
    event.preventDefault();
    setFullscreen(false);
  });

  function figureFilename(f, url) {
    const clean = value => String(value ?? '').trim().replace(/[<>:"/\\|?*\s\x00-\x1f]+/g, '-') || 'na';
    const safeVenue = clean(f.venue || venueName(f));
    const safeFigNum = clean(f.figure_number);
    // 去掉图号和重复的会议、年份前缀，保留能区分同届论文的部分。
    const id = String(f.figure_id ?? '').replace(/^[^-]+-\d{4}-/, '').replace(/-fig\d+$/i, '');
    const shortId = clean(id).slice(0, 20);
    const path = new URL(url, document.baseURI).pathname;
    const ext = path.match(/\.(webp|png|jpe?g)$/i)?.[1].toLowerCase().replace('jpeg', 'jpg') || 'webp';
    return `${safeVenue}_${clean(f.year || 'na')}_fig${safeFigNum}_${shortId}.${ext}`;
  }

  async function downloadFigure(f) {
    const img = lightbox.querySelector('.stage img');
    const url = (img?.naturalWidth && (img.currentSrc || img.src)) || resolveAssetUrl(f.preview_path || f.thumb_path);
    toast(t('正在下载高清原图…', 'Downloading figure…'));
    try {
      const response = await fetch(url, { mode: 'cors' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const blob = await response.blob();
      if (!blob.size || blob.type.startsWith('text/html')) throw new Error('图片内容不可用');
      const link = document.createElement('a');
      link.download = figureFilename(f, url);
      link.href = URL.createObjectURL(blob);
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      link.click();
      toast(t('已开始下载原图', 'Download started'));
    } catch {
      window.open(url, '_blank', 'noopener,noreferrer');
      toast(t('已在新标签页打开原图，可右键保存', 'Opened figure in a new tab to save'));
    }
  }

  function showFigure(index, sequence = viewing) {
    cancelPreview();
    viewing = sequence;
    current = (index + viewing.length) % viewing.length;
    const f = viewing[current];
    const saved = references.has(f.figure_id);
    const locked = viewing.length < 2 ? 'disabled' : '';
    const action = lightbox.open ? document.activeElement?.dataset.action : '';
    lightbox.innerHTML = `
      <div class="modal-bar">
        <div class="pager">
          ${button('prev', 'left', t('上一张', 'Previous'), undefined, locked)}
          <span>${current + 1} / ${viewing.length}</span>
          ${button('next', 'right', t('下一张', 'Next'), undefined, locked)}
        </div>
        <strong>Fig. ${escape(f.figure_number)} · ${t('第 ' + escape(f.page_number) + ' 页', 'p. ' + escape(f.page_number))}</strong>
        <div class="figure-actions">
          <button type="button" class="plain" data-action="share" title="${t('复制配图链接', 'Copy figure link')}">
            ${icon('share')}${t('分享', 'Share')}
          </button>
          ${button('close', 'close', t('关闭', 'Close'), undefined, 'autofocus')}
        </div>
      </div>
      <div class="lightbox-body">
        <div class="viewer">
          <div class="stage" tabindex="0" aria-label="${t('高清预览', 'High-resolution preview')}">${image(f, true)}</div>
          <div class="zoom-controls">
            ${button('minus', 'minus', t('缩小', 'Zoom out'))}<output>100%</output>
            ${button('plus', 'plus', t('放大', 'Zoom in'))}${button('fit', 'fit', t('适应窗口', 'Fit to window'))}
            <span class="zoom-sep" aria-hidden="true"></span>
            ${button('fullscreen', isFullscreen ? 'exitFullscreen' : 'fullscreen', fullscreenLabel(), isFullscreen)}
            ${button('download', 'download', t('下载高清原图', 'Download high-res figure'))}
          </div>
        </div>
        <div class="sidebar">
          ${details(f)}
          <div class="sidebar-actions">
            ${button('save', 'bookmark', referenceLabel(saved), saved)}
            <button type="button" class="primary" data-action="studio">${icon('studio')}
              ${t('以此图为参考打开蓝图工坊', 'Open in Blueprint Studio')}</button>
            ${f.visual_pattern === 'data_chart' ? `<a class="outline" href="./charts.html?ref=${encodeURIComponent(f.figure_id)}">
              ${icon('data_chart')}${t('用此图风格绘数据图', 'Open in Chart Studio')}</a>` : ''}
          </div>
        </div>
      </div>`;
    syncLikes();
    applyFullscreenLayout();
    if (!lightbox.open) lightbox.showModal();
    else lightbox.querySelector(`[data-action="${action || 'close'}"]`)?.focus({ preventScroll: true });
    setZoom(1);
    syncFigureUrl(f.figure_id);
    recent.record(f.figure_id);
    const stage = lightbox.querySelector('.stage');
    stage.onpointerdown = event => {
      if (zoom === 1 || event.pointerType === 'touch' || event.button !== 0) return;
      stage.setPointerCapture(event.pointerId);
      const x = event.clientX + stage.scrollLeft;
      const y = event.clientY + stage.scrollTop;
      stage.onpointermove = e => stage.scrollTo(x - e.clientX, y - e.clientY);
    };
    stage.onlostpointercapture = () => { stage.onpointermove = null; };
  }

  document.addEventListener('keydown', event => {
    if (!lightbox.open || event.altKey || event.ctrlKey || event.metaKey || viewing.length < 2) return;
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    showFigure(current + (event.key === 'ArrowLeft' ? -1 : 1));
  });
  lightbox.addEventListener('click', async event => {
    const control = event.target.closest('[data-action]');
    const f = viewing[current];
    switch (control?.dataset.action) {
      case 'prev': showFigure(current - 1); break;
      case 'next': showFigure(current + 1); break;
      case 'plus': setZoom(zoom + 0.5); break;
      case 'minus': setZoom(zoom - 0.5); break;
      case 'fit': setZoom(1); break;
      case 'fullscreen': await setFullscreen(!isFullscreen); break;
      case 'download': await downloadFigure(f); break;
      case 'share':
        await copy(figureLink(location.href, f.figure_id), t('已复制配图链接', 'Figure link copied'),
          t('请手动复制配图链接', 'Copy the figure link manually'));
        break;
      case 'like': likes.toggle(f.figure_id); break;
      case 'save': toggleReference(f); break;
      case 'studio':
        if (await openFigureInStudio(f) !== false) lightbox.close();
        break;
      default:
        if (zoom === 1 && event.target.closest('.stage')) setZoom(2);
    }
  });
  lightbox.addEventListener('dblclick', event => {
    if (event.target.closest('.stage') && zoom > 1) setZoom(1);
  });

  function renderBar() {
    bar.hidden = selected.size !== 2;
    document.body.classList.toggle('has-comparison', !bar.hidden);
    if (bar.hidden) return;
    bar.innerHTML = `<div class="pair">${[...selected.values()].map(f =>
      `<img ${imageSource(f.thumb_path)} alt="" title="${escape(f.title)}">`).join('')}</div>
      <strong>${t('已选 2 张配图', '2 selected')}</strong>
      <button type="button" class="primary" data-action="open">${icon('compare')}${t('并排对比', 'Compare')}</button>
      ${button('clear', 'close', t('清空对比', 'Clear comparison'))}`;
  }

  function showCompare() {
    const pair = [...selected.values()];
    const row = (title, content) => `<div class="pair-row">${pair.map(f =>
      `<section>${title ? `<h3>${title}</h3>` : ''}${content(f)}</section>`).join('')}</div>`;
    compare.innerHTML = `<div class="modal-bar">
        <h2 id="compare-title">${icon('compare')}${t('配图对比', 'Compare figures')}</h2>
        ${button('close', 'close', t('关闭', 'Close'), undefined, 'autofocus')}
      </div>
      <div class="comparison-body">
        ${row('', f => `<span class="venue">${escape(venueName(f))} ${escape(f.year)} · Fig. ${escape(f.figure_number)}</span>
          <h4>${escape(f.title)}</h4>`)}
        ${row('', f => image(f, true))}
        ${row(t('构图与栏宽', 'Composition & layout'), f => `<div class="chips">
          ${patternBadge(f)}${chips([categoryName(f.category), layoutName(f.column_layout)])}</div>
          <p>${escape(f.width)} × ${escape(f.height)} px · ${Number(f.aspect_ratio).toFixed(2)} : 1</p>`)}
        ${row(t('学术色板', 'Figure palette'), palette)}
        ${row(t('审稿人视角', 'Reviewer notes'), notes)}
      </div>`;
    compare.showModal();
    compare.querySelector('.comparison-body').scrollTop = 0;
  }

  bar.addEventListener('click', event => {
    const control = event.target.closest('[data-action]');
    if (control?.dataset.action === 'open') showCompare();
    if (control?.dataset.action === 'clear') {
      selected.clear();
      grid.querySelectorAll('[data-action="compare"]').forEach(el => updateButton(el, false, compareLabel(false)));
      renderBar();
    }
  });

  for (const dialog of [lightbox, compare]) {
    dialog.addEventListener('click', event => {
      const color = event.target.closest('[data-hex]')?.dataset.hex;
      if (color) copy(color, t('已复制 ', 'Copied ') + color);
      if (event.target === dialog || event.target.closest('[data-action="close"]')) dialog.close();
    });
    dialog.addEventListener('close', () => {
      if (dialog.open) return;
      if (dialog === lightbox) {
        if (isFullscreen) setFullscreen(false);
        syncFigureUrl(null);
        viewing = [];
        onRecentClose();
      }
      const toastEl = dialog.querySelector('#toast');
      if (toastEl) document.body.append(toastEl);
      dialog.replaceChildren();
    });
  }

  return {
    syncReferences,
    syncLikes,
    renderRecent,
    openShared(figure) {
      if (location.hash === '#recent' && !recentList.parentElement.hidden) {
        const index = recentResults.findIndex(item => item.figure_id === figure.figure_id);
        if (index !== -1) return showFigure(index, recentResults);
      }
      const index = results.findIndex(item => item.figure_id === figure.figure_id);
      if (index < 0) return showFigure(0, [figure]);
      const target = Math.floor(index / pageSize) + 1;
      if (page !== target) {
        page = target;
        renderPage();
      }
      showFigure(index, results);
    },
    render(items, categories = [], order = 'quality', updateRanking = false) {
      // 计数刷新但顺序未变时保留焦点、图片和悬停预览。已打开的灯箱仍沿用旧序列。
      if (updateRanking && order === sort && items.length === results.length && items.every((f, i) => f === results[i])) return;
      sort = order;
      // 刷新、前进和后退都从地址恢复，等实际结果就绪再校正页码。
      const requested = Number(new URLSearchParams(location.search).get('page'));
      page = Number.isSafeInteger(requested) && requested > 0 ? requested : 1;
      results = items;
      categoryFilter = categories;
      renderPage(false);
      renderBar();
    },
  };
}
