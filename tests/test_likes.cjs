const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { createLikes, likesEndpoint } = require('../web/js/likes.js');
const { createSearch, readFilters, writeFilters } = require('../web/js/search.js');
const worker = require('../worker/likes.mjs').default;

const site = 'https://syn796.github.io/secfig-atlas/';
const endpoint = likesEndpoint(new URL(site));
const row = (id, total, month = total, week = month) => ({ id, total, month, week });

test('只有正式站点连接线上服务，本地联调显式启用', () => {
  assert.match(endpoint, /^https:.*\.workers\.dev\/v1\/$/);
  for (const url of ['https://example.org/?likes=local', 'https://syn796.github.io/other/', 'http://127.0.0.1/']) {
    assert.equal(likesEndpoint(new URL(url)), '');
  }
  assert.match(likesEndpoint(new URL('http://127.0.0.1/?likes=local')), /^http:\/\/127.0.0.1:/);
});

test('热门榜支持多选与收藏，按质量打破平局，不缓存过期排名', () => {
  const catalog = {
    venues: { ndss: {}, acm_ccs: {} }, categories: { system_arch: {} },
    figures: ['a', 'b', 'c', 'd', 'e'].map((figure_id, i) => ({
      figure_id, venue: i % 2 ? 'acm_ccs' : 'ndss', year: i === 4 ? 2024 : 2025,
      category: 'system_arch', quality_score: 90 - i,
    })),
  };
  const search = createSearch(catalog);
  const likes = new Map([row('a', 4, 4, 1), row('b', 8, 2, 1), row('c', 3), row('e', 12)].map(r => [r.id, r]));
  function ranked(sort, saved) {
    const filters = readFilters('?venue=ndss&venue=acm_ccs&year=2025&category=system_arch&sort=' + sort, catalog);
    assert.equal(filters.sort, sort);
    assert.equal(readFilters(writeFilters(filters, site).search, catalog).sort, sort);
    return search(filters, { likes, saved }).map(f => f.figure_id).join('');
  }
  assert.equal(ranked('hot7'), 'cab');
  assert.equal(ranked('hot30'), 'acb');
  assert.equal(ranked('likes'), 'bac');
  assert.equal(ranked('hot7', new Set(['a', 'c', 'e'])), 'ca');
  likes.delete('c');
  assert.equal(ranked('hot7'), 'ab');
  assert.equal(ranked('quality'), 'abcd');
});

test('各榜只统计时段内至少一赞的配图，最后一赞取消后立即下榜，画廊不受影响', () => {
  const catalog = {
    venues: {}, categories: {},
    figures: ['recent', 'month', 'old', 'never'].map(figure_id => ({
      figure_id, paper_tier: 'best_paper', visual_pattern: 'pipeline',
    })),
  };
  const search = createSearch(catalog);
  const likes = new Map([row('recent', 1), row('month', 2, 1, 0), row('old', 3, 0, 0)].map(r => [r.id, r]));
  function check(sort, expected) {
    const counts = {}, tierCounts = {};
    const result = search(readFilters('?sort=' + sort, catalog), { likes, counts, tierCounts });
    assert.deepEqual(result.map(f => f.figure_id), expected);
    assert.equal(counts.pipeline ?? 0, expected.length);
    assert.equal(tierCounts.best_paper ?? 0, expected.length);
  }
  check('hot7', ['recent']);
  check('hot30', ['recent', 'month']);
  check('likes', ['old', 'month', 'recent']);
  likes.set('recent', row('recent', 0));
  check('hot7', []);
  check('hot30', ['month']);
  check('likes', ['old', 'month']);
  assert.equal(search().length, 4);
  assert.deepEqual(search(readFilters('?sort=likes', catalog)), []);
});

function replace(t, name, value) {
  const before = Object.getOwnPropertyDescriptor(globalThis, name);
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  t.after(() => {
    if (before) Object.defineProperty(globalThis, name, before);
    else delete globalThis[name];
  });
}

test('首次阅读不产生凭据，连续点击只发送一次，失败回滚并支持重新同步', async t => {
  const store = new Map();
  replace(t, 'localStorage', { getItem: k => store.get(k), setItem: (k, v) => store.set(k, v) });
  const requests = [];
  let resolve;
  replace(t, 'fetch', (url, init) => {
    requests.push([url, init]);
    return new Promise(done => { resolve = done; });
  });
  const messages = [];
  const likes = createLikes({ endpoint, t: zh => zh, toast: m => messages.push(m), onChange() {} });
  let loading = likes.refresh();
  resolve(Response.json([row('a', 5)]));
  await loading;
  assert.equal(store.size, 0);
  assert.equal(requests.length, 1);
  const delayed = likes.refresh();
  const old = resolve;
  const write = likes.toggle('a');
  await likes.toggle('a');
  assert.equal(likes.counts.get('a').total, 6);
  assert.equal(requests.length, 3);
  assert.deepEqual(JSON.parse(requests.at(-1)[1].body), { id: 'a', liked: true });
  resolve(Response.json(row('a', 7)));
  await write;
  old(Response.json([]));
  await delayed;
  assert.equal(likes.counts.get('a').total, 7);
  assert.equal(likes.has('a'), true);
  const undo = likes.toggle('a');
  assert.equal(likes.counts.get('a').total, 6);
  resolve(new Response('', { status: 429 }));
  await undo;
  assert.equal(likes.counts.get('a').total, 7);
  assert.equal(likes.has('a'), true);
  assert.match(messages[0], /频繁/);
  replace(t, 'fetch', async () => Response.json({ malformed: true }));
  await likes.refresh();
  assert.equal(likes.state, 'offline');
  replace(t, 'fetch', async url => Response.json(url.endsWith('/stats') ? [row('a', 3)] : []));
  await likes.refresh();
  assert.equal(likes.state, 'ready');
  assert.equal(likes.has('a'), false);
  assert.equal(likes.counts.get('a').total, 3);
});

// 使用真正的 SQLite 表和 SQL，模拟 Worker 的 D1、边缘缓存和限流绑定。
function backend(t) {
  const { DatabaseSync } = require('node:sqlite');
  const db = new DatabaseSync(':memory:');
  t.after(() => db.close());
  db.exec(readFileSync(join(__dirname, '../worker/migrations/0001_likes.sql'), 'utf8'));
  const cache = new Map();
  replace(t, 'caches', { default: {
    async match(key) { return cache.get(key.url)?.clone(); },
    async put(key, value) { cache.set(key.url, value); },
    async delete(key) { cache.delete(key.url); },
  } });
  replace(t, 'fetch', async () => Response.json(['a', 'b', 'c']));
  const allow = async () => ({ success: true });
  const env = {
    SITE: site, NETWORK: { limit: allow }, WRITES: { limit: allow },
    DB: {
      prepare(sql) {
        const statement = db.prepare(sql);
        let args = [];
        return {
          bind(...values) { args = values; return this; },
          all: () => ({ results: statement.all(...args) }),
          run: () => ({ meta: statement.run(...args) }),
        };
      },
      batch: ([write, read]) => [write.run(), read.all()],
    },
  };
  async function call(path, voter, data, origin = new URL(site).origin) {
    const headers = { Origin: origin };
    if (voter) headers.Authorization = 'Bearer ' + voter;
    const body = data && JSON.stringify(data);
    if (body) Object.assign(headers, { 'Content-Type': 'application/json', 'Content-Length': String(body.length) });
    const response = await worker.fetch(new Request(endpoint + path, {
      headers, method: data ? 'PUT' : 'GET', body,
    }), env, { waitUntil() {} });
    return { status: response.status, data: await response.json() };
  }
  return { db, env, call };
}

test('D1 同图唯一、按真实点赞时间计算滚动窗口，取消后不留空票', async t => {
  const { db, call } = backend(t);
  const [a, b, c] = Array.from({ length: 3 }, () => crypto.randomUUID());
  const vote = (key, liked = true) => call('like', key, { id: 'a', liked });
  assert.deepEqual((await call('stats')).data, []);
  assert.deepEqual((await vote(a)).data, row('a', 1));
  db.exec('UPDATE likes SET created_at = unixepoch() - 31 * 86400');
  assert.deepEqual((await vote(a)).data, row('a', 1, 0, 0));
  assert.deepEqual((await vote(b)).data, row('a', 2, 1, 1));
  db.exec('UPDATE likes SET created_at = unixepoch() - 8 * 86400 WHERE created_at > unixepoch() - 60');
  assert.deepEqual((await vote(c)).data, row('a', 3, 2, 1));
  assert.deepEqual((await call('stats')).data, [row('a', 3, 2, 1)]);
  assert.deepEqual((await call('mine', a)).data, ['a']);
  assert.equal(db.prepare('SELECT length(voter) AS n FROM likes').get().n, 64);
  await vote(a, false);
  await vote(a, false);
  assert.deepEqual((await call('mine', a)).data, []);
  assert.deepEqual((await call('stats')).data, [row('a', 2, 2, 1)]);
  await vote(b, false);
  assert.deepEqual((await vote(c, false)).data, row('a', 0));
  assert.deepEqual((await call('stats')).data, []);
});

test('拒绝跨站写入、未知图号、无效身份、格式错误和超限请求', async t => {
  const { env, call } = backend(t);
  const id = crypto.randomUUID();
  const like = { id: 'b', liked: true };
  assert.equal((await call('like', id, like, 'https://example.org')).status, 403);
  assert.equal((await call('like', 'bad', like)).status, 401);
  assert.equal((await call('mine')).status, 401);
  assert.equal((await call('like', id, { ...like, liked: 1 })).status, 400);
  assert.equal((await call('like', id, { ...like, id: 'unknown' })).status, 404);
  env.WRITES.limit = async () => ({ success: false });
  assert.equal((await call('like', id, like)).status, 429);
  env.WRITES.limit = async () => ({ success: true });
  env.NETWORK.limit = async () => ({ success: false });
  assert.equal((await call('like', crypto.randomUUID(), like)).status, 429);
  assert.equal((await call('mine', id)).status, 429);
  assert.deepEqual((await call('stats')).data, []);
});
