const KEY = 'secfig.recent';
const LIMIT = 30;

export function createRecent(getFigure, onChange) {
  let inMemory = null;

  function read() {
    if (inMemory) return inMemory;
    const entries = [];
    try {
      const data = JSON.parse(localStorage.getItem(KEY));
      if (!Array.isArray(data)) return [];
      const seen = new Set();
      for (const row of data) {
        // 兼容旧版图号数组。没有浏览时间的条目单独展示。
        const id = typeof row === 'string' ? row : row?.id;
        if (typeof id !== 'string' || seen.has(id) || !getFigure(id)) continue;
        const at = Number.isSafeInteger(row.at) && row.at > 0 && row.at <= Date.now() ? row.at : null;
        entries.push({ id, at });
        seen.add(id);
        if (entries.length === LIMIT) break;
      }
    } catch { /* 隐私模式或本地记录损坏。 */ }
    return entries;
  }

  function write(entries) {
    const next = entries.slice(0, LIMIT);
    try {
      if (next.length) localStorage.setItem(KEY, JSON.stringify(next));
      else localStorage.removeItem(KEY);
      inMemory = null;
    } catch {
      inMemory = next;
    }
  }

  window.addEventListener('storage', event => {
    if (event.key !== KEY && event.key !== null) return;
    inMemory = null;
    onChange();
  });

  return {
    entries: () => read().map(({ id, at }) => ({ figure: getFigure(id), at })),
    record(id) {
      write([{ id, at: Date.now() }, ...read().filter(item => item.id !== id)]);
    },
    clear: () => write([]),
    remove(id) {
      const list = read();
      const index = list.findIndex(item => item.id === id);
      if (index === -1) return;
      const [removed] = list.splice(index, 1);
      write(list);
      // 撤销时重新读取，保留其他标签页在这段时间打开的图。
      return () => {
        const latest = read();
        if (latest.some(item => item.id === id)) return;
        const before = latest.findIndex(item => item.id === list[index]?.id);
        latest.splice(before === -1 ? latest.length : before, 0, removed);
        write(latest);
      };
    },
  };
}

export function searchRecent(entries, query, venueName) {
  const normalize = text => text.normalize('NFKC').toLowerCase();
  const input = normalize(query).trim();
  if (!input) return entries;
  // 独立的图号条件应精确匹配，避免 Fig. 6 命中 2026、Fig. 16 或图注里的交叉引用。
  const number = input.match(/(?:^|\s)(?:fig(?:ure)?\.?|图|#)\s*(\d+)(?=\s|$)/)
    ?? input.match(/^(\d{1,3})$/);
  const words = (number ? input.replace(number[0], ' ') : input).split(/\s+/).filter(Boolean);
  return entries.filter(({ figure: f }) => {
    if (number && Number(f.figure_number) !== Number(number[1])) return false;
    const text = normalize([f.title, f.caption, f.authors?.join(' '), f.venue, f.venue_name, venueName(f),
      f.year, f.figure_id].join(' '));
    return words.every(word => text.includes(word));
  });
}

export function recentDay(at, t, today) {
  if (!at) return t('以往记录', 'Earlier visits');
  const date = new Date(at);
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return t('今天', 'Today');
  if (date.toDateString() === yesterday.toDateString()) return t('昨天', 'Yesterday');
  return date.toLocaleDateString(t('zh-CN', 'en-US'), {
    month: 'long', day: 'numeric', year: date.getFullYear() === today.getFullYear() ? undefined : 'numeric',
  });
}
