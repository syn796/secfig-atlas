const REPO = 'syn796/secfig-atlas';
const REPO_LINK = new RegExp(`^https?://github\\.com/${REPO}(?:[/?#]|$)`, 'i');
const CACHE_KEY = 'secfig.github.stars.v3';
const CACHE_TTL = 60 * 1000;
const REQUEST_TIMEOUT = 6000;
const RETURN_INTERVAL = 4000;

// 共享代理可能触发 GitHub 限流，最后才使用缓存较久的 Shields。
const SOURCES = [
  {
    url: `https://api.github.com/repos/${REPO}`,
    headers: { Accept: 'application/vnd.github+json' },
    read: data => data.stargazers_count,
  },
  {
    url: `https://ungh.cc/repos/${REPO}`,
    read: data => data.repo?.stars,
  },
  {
    url: `https://img.shields.io/github/stars/${REPO}.json`,
    read: data => data.value ?? data.message,
  },
];

function formatStarText(raw) {
  if (typeof raw === 'number' && Number.isFinite(raw) && raw >= 0) {
    return raw >= 1000 ? `${(raw / 1000).toFixed(1).replace(/\.0$/, '')}k` : String(raw);
  }
  if (typeof raw === 'string' && /^\d+(?:[.,]\d+)*k?$/i.test(raw.trim())) {
    return raw.trim();
  }
  return '';
}

function renderCount(text) {
  if (typeof document === 'undefined') return;
  for (const el of document.querySelectorAll('[data-star-count]')) {
    el.textContent = text;
    el.hidden = false;
  }
}

function readCachedStars() {
  try {
    const cached = JSON.parse(sessionStorage.getItem(CACHE_KEY));
    if (cached && Date.now() - cached.ts < CACHE_TTL) return formatStarText(cached.text);
  } catch {}
  return '';
}

async function fetchStarText({ url, headers, read }, controller) {
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT);
  try {
    const res = await fetch(url, { cache: 'no-store', headers, signal: controller.signal });
    if (!res.ok) return '';
    return formatStarText(read(await res.json()));
  } catch {
    return '';
  } finally {
    clearTimeout(timer);
  }
}

let activeRequest;

async function refreshStars({ bypassCache = false } = {}) {
  if (!bypassCache) {
    const cached = readCachedStars();
    if (cached) {
      renderCount(cached);
      // 先显示缓存的零值，再静默核对最新数量。
      if (cached !== '0') return cached;
    }
  }

  // 切回时终止旧请求，避免迟到的响应覆盖新值或继续回退。
  activeRequest?.abort();
  for (const source of SOURCES) {
    const controller = new AbortController();
    activeRequest = controller;
    const text = await fetchStarText(source, controller);
    if (activeRequest !== controller) return '';
    activeRequest = null;
    if (!text) continue;

    renderCount(text);
    try {
      sessionStorage.setItem(CACHE_KEY, JSON.stringify({ text, ts: Date.now() }));
    } catch {}
    return text;
  }
  return '';
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  window.SecFigRepoMeta = { formatStarText, refreshStars };

  let repoClicked = false;
  let lastReturn = -Infinity;

  document.addEventListener('click', event => {
    const link = event.target.closest?.('a[href]');
    if (link && REPO_LINK.test(link.href)) repoClicked = true;
  }, true);

  function refreshOnReturn() {
    if (document.visibilityState !== 'visible') return;
    const now = Date.now();
    // 点击仓库后允许立即刷新一次，合并同一次切回的可见和聚焦事件。
    if (!repoClicked && now - lastReturn < RETURN_INTERVAL) return;
    repoClicked = false;
    lastReturn = now;
    refreshStars({ bypassCache: true });
  }

  document.addEventListener('visibilitychange', refreshOnReturn);
  window.addEventListener('focus', refreshOnReturn);
  refreshStars();
}

export { formatStarText, refreshStars };
