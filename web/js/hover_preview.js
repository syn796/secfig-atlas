import { bindImageFallback } from './asset_loader.js';

const HOVER_DELAY_MS = 400;
const PRELOAD_DELAY_MS = 120; // 略过匆匆扫过的卡片，给当前图留出 280ms 下载时间。
const GAP = 14;
const FRAME = 22; // 两侧各 10px 留白和 1px 边框。

// 优先放在卡片旁，双列等空间较紧时才从鼠标位置计算可用宽度。
export function previewBox(rect, pointerX, viewport, ratio, sourceWidth, shownWidth) {
  const { width, height } = viewport;
  const maxWidth = Math.min(900, width * .64, height * .74 * ratio, sourceWidth || Infinity);
  for (const [left, right] of [[rect.left, rect.right], [pointerX, pointerX]]) {
    const onLeft = left > width - right;
    const available = (onLeft ? left : width - right) - GAP * 2 - FRAME;
    const w = Math.floor(Math.min(maxWidth, available));
    if (w <= shownWidth * 1.06) continue;
    const h = Math.ceil(w / ratio);
    const x = onLeft ? left - w - FRAME - GAP : right + GAP;
    const centerY = rect.top + (rect.height - h - FRAME) / 2;
    const y = Math.min(height - h - FRAME - GAP, Math.max(viewport.gridTop, centerY));
    return { left: Math.round(x), top: Math.max(GAP, Math.round(y)), width: w, height: h };
  }
  return null;
}

export function initHoverPreview(grid, getFigure, figureRatio) {
  const desktop = window.matchMedia?.('(min-width: 760px) and (any-hover: hover) and (any-pointer: fine)');
  if (!desktop) return () => {};
  const panel = document.querySelector('#hover-preview');
  const toggle = document.querySelector('#hover-toggle');
  const key = 'secfig.hover';
  let enabled = true;
  try { enabled = localStorage.getItem(key) !== 'off'; } catch {}
  let target, timer, preloadTimer, pointerX;

  function cancel() {
    if (!target) return;
    clearTimeout(timer);
    clearTimeout(preloadTimer);
    target = null;
    panel.hidden = true;
    const pending = panel.firstChild;
    panel.replaceChildren();
    if (pending && !pending.complete) pending.removeAttribute('src');
  }

  function updateToggle() {
    cancel();
    toggle.hidden = !desktop.matches;
    toggle.setAttribute('aria-pressed', String(enabled));
  }
  updateToggle();
  desktop.addEventListener('change', updateToggle);
  toggle.onclick = () => {
    enabled = !enabled;
    updateToggle();
    try {
      if (enabled) localStorage.removeItem(key);
      else localStorage.setItem(key, 'off');
    } catch {}
  };

  function placement(thumb, x) {
    if (!thumb.isConnected || !thumb.matches(':hover') || document.querySelector('dialog[open]')) return;
    const figure = getFigure(thumb.closest('.card').dataset.index, thumb);
    const ratio = figureRatio(figure);
    const img = thumb.querySelector('img');
    const shown = Math.min(img.clientWidth, img.clientHeight * ratio);
    const box = previewBox(thumb.getBoundingClientRect(), x, {
      width: document.documentElement.clientWidth, height: window.innerHeight,
      gridTop: (thumb.closest('.gallery, #recent-list') || grid).getBoundingClientRect().top,
    }, ratio, figure.width, shown);
    if (box) return { box, img, figure };
  }

  function loadPreview(figure) {
    const large = document.createElement('img');
    large.alt = '';
    large.referrerPolicy = 'no-referrer';
    large.onerror = () => {
      if (panel.firstChild !== large) return;
      if (large.dataset.assetPath !== figure.thumb_path) bindImageFallback(large, figure.thumb_path);
      else cancel();
    };
    // 放入隐藏的浮层，让全局图源回退在预加载期间也能处理失败的请求。
    panel.replaceChildren(large);
    bindImageFallback(large, figure.preview_path || figure.thumb_path);
    return large;
  }

  function preview(thumb) {
    const current = placement(thumb, pointerX);
    if (!current) return cancel();
    const { figure, box, img } = current;
    const large = panel.firstChild || loadPreview(figure);
    large.width = box.width;
    large.height = box.height;
    panel.style.left = box.left + 'px';
    panel.style.top = box.top + 'px';
    // 到时间才展示。原位换图，忽略移开或切换卡片后迟到的下载。
    large.onload = () => {
      if (panel.firstChild !== large) return;
      large.style.display = '';
      if (panel.childElementCount > 1) panel.replaceChildren(large);
      panel.hidden = false;
    };
    if (large.complete && large.naturalWidth) {
      panel.hidden = false;
    } else if (img.currentSrc || img.src) {
      // 缩略图也可能尚在下载。复用卡片当前的地址，任一图片就绪后再显示。
      const interim = document.createElement('img');
      interim.alt = '';
      interim.referrerPolicy = 'no-referrer';
      interim.width = box.width;
      interim.height = box.height;
      interim.onload = () => {
        if (interim.parentElement === panel) panel.hidden = false;
      };
      large.style.display = 'none';
      panel.append(interim);
      interim.src = img.currentSrc || img.src;
      if (interim.complete && interim.naturalWidth) panel.hidden = false;
    }
  }

  grid.addEventListener('pointerover', event => {
    if (!enabled || !desktop.matches || event.pointerType !== 'mouse' || event.buttons) return;
    const thumb = event.target.closest('.thumbnail');
    if (!thumb || thumb.contains(event.relatedTarget)) return;
    cancel();
    target = thumb;
    pointerX = event.clientX;
    if (!window.navigator?.connection?.saveData) {
      preloadTimer = setTimeout(() => {
        const current = placement(thumb, pointerX);
        if (current) loadPreview(current.figure);
      }, PRELOAD_DELAY_MS);
    }
    timer = setTimeout(() => preview(thumb), HOVER_DELAY_MS);
  });
  grid.addEventListener('pointermove', event => {
    if (target && event.pointerType === 'mouse') pointerX = event.clientX;
  });
  grid.addEventListener('pointerout', event => {
    if (target && !target.contains(event.relatedTarget)) cancel();
  });
  grid.addEventListener('pointerdown', cancel);
  window.addEventListener('blur', cancel);
  window.addEventListener('resize', cancel);
  window.addEventListener('scroll', cancel, true);
  document.addEventListener('visibilitychange', cancel);
  document.addEventListener('keydown', event => { if (event.key === 'Escape') cancel(); });
  return cancel;
}
