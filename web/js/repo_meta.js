// 轻量拉取 GitHub 仓库实时 Star 数（优先 GitHub API，遇共享 IP 限流时自动回退至 Shields.io 公开 JSON）。
const REPO = 'syn796/secfig-atlas';
const CACHE_KEY = 'secfig.github.stars.v2';
const CACHE_TTL = 10 * 60 * 1000;

function formatStarText(raw) {
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    return raw >= 1000 ? `${(raw / 1000).toFixed(1).replace(/\.0$/, '')}k` : String(raw);
  }
  if (typeof raw === 'string' && /^[\d.,]+k?$/i.test(raw.trim())) {
    return raw.trim();
  }
  return '';
}

function renderCount(raw) {
  const text = formatStarText(raw);
  if (!text) return false;
  for (const el of document.querySelectorAll('[data-star-count]')) {
    el.textContent = text;
    el.hidden = false;
  }
  return true;
}

async function fetchFromGitHub() {
  const res = await fetch(`https://api.github.com/repos/${REPO}`, {
    headers: { Accept: 'application/vnd.github+json' },
  });
  if (!res.ok) return '';
  const data = await res.json();
  return typeof data.stargazers_count === 'number' ? formatStarText(data.stargazers_count) : '';
}

async function fetchFromShields() {
  const res = await fetch(`https://img.shields.io/github/stars/${REPO}.json`);
  if (!res.ok) return '';
  const data = await res.json();
  return formatStarText(data.value ?? data.message ?? '');
}

async function initStars() {
  try {
    const raw = sessionStorage.getItem(CACHE_KEY);
    if (raw) {
      const cached = JSON.parse(raw);
      if (Date.now() - cached.ts < CACHE_TTL && cached.text) {
        renderCount(cached.text);
        return;
      }
    }
  } catch {}

  let text = '';
  try { text = await fetchFromGitHub(); } catch {}
  if (!text) {
    try { text = await fetchFromShields(); } catch {}
  }
  if (text && renderCount(text)) {
    try {
      sessionStorage.setItem(CACHE_KEY, JSON.stringify({ text, ts: Date.now() }));
    } catch {}
  }
}

initStars();
