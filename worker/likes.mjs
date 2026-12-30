// 只缓存公开汇总。浏览器的匿名凭据只走请求头，不写入 URL 或日志。
const aggregate = `SELECT figure_id AS id, count(*) AS total,
  sum(created_at > unixepoch() - 604800) AS week,
  sum(created_at > unixepoch() - 2592000) AS month FROM likes`;

let catalog;
async function knownFigure(site, id) {
  if (catalog?.site !== site || catalog.until < Date.now()) {
    const response = await fetch(new URL('data/figure-ids.json', site), { redirect: 'manual' });
    if (!response.ok) throw new Error('Catalog unavailable');
    const ids = await response.json();
    if (!Array.isArray(ids) || !ids.length) throw new Error('Invalid catalog');
    catalog = { site, ids: new Set(ids), until: Date.now() + 300_000 };
  }
  return catalog.ids.has(id);
}

async function voterKey(token) {
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token));
  return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('');
}

export default {
  async fetch(request, env, ctx) {
    const origin = new URL(env.SITE).origin;
    const { method, headers } = request;
    const url = new URL(request.url);
    const cors = {
      'Access-Control-Allow-Origin': origin,
      'Access-Control-Allow-Methods': 'GET, PUT, OPTIONS',
      'Access-Control-Allow-Headers': 'Authorization, Content-Type',
      'Access-Control-Max-Age': '86400',
      'Cache-Control': 'no-store',
    };
    const json = (body, status = 200) => Response.json(body, { status, headers: cors });
    const error = status => json({ error: status }, status);
    if (headers.get('Origin') !== origin) return error(403);
    if (url.search || !['/v1/stats', '/v1/mine', '/v1/like'].includes(url.pathname)) return error(404);
    if (method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });

    try {
      const cache = caches.default;
      const key = new Request(new URL('/v1/stats', url));
      if (url.pathname === '/v1/stats') {
        if (method !== 'GET') return error(405);
        const hit = await cache.match(key).catch(() => null);
        if (hit) return new Response(hit.body, { headers: { ...cors, 'Content-Type': 'application/json' } });
        const { results } = await env.DB.prepare(aggregate + ' GROUP BY figure_id').all();
        const response = json(results);
        const shared = response.clone();
        shared.headers.set('Cache-Control', 'public, max-age=300');
        ctx.waitUntil(cache.put(key, shared).catch(() => {}));
        return response;
      }

      const auth = headers.get('Authorization') || '';
      if (!/^Bearer [\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/.test(auth)) return error(401);
      const network = headers.get('CF-Connecting-IP') || 'local';
      if (!(await env.NETWORK.limit({ key: network })).success) return error(429);
      const voter = await voterKey(auth.slice(7));
      if (url.pathname === '/v1/mine') {
        if (method !== 'GET') return error(405);
        const { results } = await env.DB.prepare('SELECT figure_id AS id FROM likes WHERE voter = ?').bind(voter).all();
        return json(results.map(row => row.id));
      }

      if (method !== 'PUT') return error(405);
      if (!(await env.WRITES.limit({ key: voter })).success) return error(429);
      if (headers.get('Content-Type') !== 'application/json') return error(415);
      const size = Number(headers.get('Content-Length'));
      if (!size || size > 1024) return error(413);
      const { id, liked } = await request.json().catch(() => null) ?? {};
      if (typeof id !== 'string' || !id.length || id.length > 256 || typeof liked !== 'boolean') return error(400);
      if (liked && !await knownFigure(env.SITE, id)) return error(404);

      // 显式设置目标状态。重复请求既不叠加票数，也不重置旧赞的时间。
      const change = liked
        ? 'INSERT INTO likes (figure_id, voter) VALUES (?, ?) ON CONFLICT DO NOTHING'
        : 'DELETE FROM likes WHERE figure_id = ? AND voter = ?';
      const [write, counts] = await env.DB.batch([
        env.DB.prepare(change).bind(id, voter),
        env.DB.prepare(aggregate + ' WHERE figure_id = ? GROUP BY figure_id').bind(id),
      ]);
      if (write.meta.changes) await cache.delete(key).catch(() => {});
      return json(counts.results[0] ?? { id, total: 0, week: 0, month: 0 });
    } catch (err) {
      if (origin.startsWith('http://127.0.0.1')) console.error(err);
      return error(503);
    }
  },
};
