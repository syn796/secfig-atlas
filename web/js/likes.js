const voterKey = 'secfig.voter';
const signalKey = 'secfig.likes.changed';
const uuid = /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/;

export function likesEndpoint(url) {
  if (url.origin === 'https://syn796.github.io' && url.pathname.startsWith('/secfig-atlas/')) {
    return 'https://secfig-atlas-likes.secfig-atlas.workers.dev/v1/';
  }
  // 本地预览和第三方 fork 默认不向线上点赞库发送任何请求。
  if (url.hostname === '127.0.0.1' && new URLSearchParams(url.search).get('likes') === 'local') {
    return 'http://127.0.0.1:8793/v1/';
  }
  return '';
}

// 三个页面使用同一导航。仅在本机联调时，把本地开关带到站内的其他入口。
export function initRankingNav() {
  const endpoint = likesEndpoint(location);
  document.querySelector('#ranking').hidden = !endpoint;
  if (endpoint && location.hostname === '127.0.0.1') {
    for (const link of document.querySelectorAll('#tabs a, .brand')) {
      const url = new URL(link.href);
      url.searchParams.set('likes', 'local');
      link.href = url.href;
    }
  }
  return endpoint;
}

function readVoter() {
  try {
    const id = localStorage.getItem(voterKey);
    if (uuid.test(id)) return id;
  } catch {}
  return '';
}

function validRow(row) {
  return typeof row?.id === 'string' && [row.total, row.month, row.week].every(Number.isSafeInteger)
    && row.total >= row.month && row.month >= row.week && row.week >= 0;
}

export function createLikes({ endpoint, onChange, toast, t }) {
  if (!endpoint) return null;
  let counts = new Map();
  let mine = new Set();
  const pending = new Set();
  let state = 'loading', updated = 0, loading = false, dirty = false;
  let generation = 0;

  async function request(path, voter, body) {
    const headers = {};
    if (voter) headers.Authorization = 'Bearer ' + voter;
    if (body) headers['Content-Type'] = 'application/json';
    const response = await fetch(endpoint + path, {
      headers, method: body ? 'PUT' : 'GET', body: body ? JSON.stringify(body) : undefined,
      credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error', signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }

  async function refresh() {
    if (loading || pending.size) { dirty = true; return; }
    loading = true;
    const version = generation;
    const voter = readVoter();
    try {
      const [rows, ids] = await Promise.all([request('stats'), voter ? request('mine', voter) : []]);
      if (version !== generation) return;
      if (!Array.isArray(rows) || !rows.every(validRow) ||
          !Array.isArray(ids) || !ids.every(id => typeof id === 'string')) throw new Error('Invalid likes');
      counts = new Map(rows.map(row => [row.id, row]));
      mine = new Set(ids);
      updated = Date.now();
      state = 'ready';
    } catch {
      if (version === generation) state = 'offline';
    } finally {
      loading = false;
      if (version === generation) onChange(true);
      if (dirty && !pending.size) { dirty = false; refresh(); }
    }
  }

  async function toggle(id) {
    if (pending.has(id) || state === 'loading') return;
    if (state === 'offline') {
      await refresh();
      toast(state === 'ready' ? t('已恢复连接，请重新点赞', 'Connected. Please try again.')
        : t('暂时无法连接点赞服务', 'Likes are unavailable.'));
      return;
    }
    let voter = readVoter();
    if (!voter) {
      try {
        voter = crypto.randomUUID();
        localStorage.setItem(voterKey, voter);
      } catch {
        toast(t('请允许本地存储后再点赞', 'Allow browser storage to like figures.'));
        return;
      }
    }
    generation++;
    const liked = !mine.has(id);
    const before = counts.get(id);
    const total = Math.max(0, (before?.total ?? 0) + (liked ? 1 : -1));
    pending.add(id);
    if (liked) mine.add(id); else mine.delete(id);
    counts.set(id, { ...before, total });
    onChange(false);
    try {
      const row = await request('like', voter, { id, liked });
      if (!validRow(row) || row.id !== id) throw new Error('Invalid like');
      counts.set(id, row);
      try { localStorage.setItem(signalKey, String(Date.now())); } catch {}
    } catch (err) {
      if (liked) mine.delete(id); else mine.add(id);
      if (before) counts.set(id, before); else counts.delete(id);
      toast(err.message === '429' ? t('操作太频繁，请稍后再试', 'Too many requests. Try again later.')
        : t('点赞未能同步，请稍后再试', 'Could not sync likes. Please try again.'));
    } finally {
      pending.delete(id);
      onChange(!pending.size);
      if (dirty && !pending.size && !loading) { dirty = false; refresh(); }
    }
  }

  function connect() {
    window.addEventListener('storage', event => {
      if (event.key === null || event.key === signalKey || event.key === voterKey) refresh();
    });
    window.addEventListener('online', refresh);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && Date.now() - updated > 60_000) refresh();
    });
    setInterval(() => { if (!document.hidden) refresh(); }, 300_000);
    refresh();
  }

  return {
    connect, refresh, toggle, pending,
    get counts() { return counts; },
    get state() { return state; },
    has: id => mine.has(id),
  };
}
