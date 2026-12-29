// 使用 Node 22.12 及以上版本执行 node --test tests/test_studio_and_stars.cjs。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { setImmediate: nextTurn } = require('node:timers/promises');
const { formatStarText } = require('../web/js/repo_meta.js');
const { createReferencePicker } = require('../web/js/studio_picker.js');
const { VISUAL_PATTERNS, PAPER_TIERS, createSearch, readFilters } = require('../web/js/search.js');

const read = file => fs.readFileSync(path.join(__dirname, '..', file), 'utf8');
// 每次重新执行模块入口，隔离自动刷新、监听器、当前主图和草稿。
let instance = 0;
const load = name => import('../web/js/' + name + '.js?test=' + ++instance);

function globals(t, values) {
  for (const [key, value] of Object.entries(values)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, key, previous);
      else delete globalThis[key];
    });
  }
}

function storage() {
  const data = new Map();
  return {
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, String(value)),
    removeItem: key => data.delete(key),
  };
}

test('星标数量保留零值和合法字符串，千位四舍五入并去掉末尾的 .0', () => {
  for (const [raw, expected] of [
    [0, '0'], [7, '7'], [999, '999'], [1000, '1k'], [1299, '1.3k'], [1999, '2k'], [12345, '12.3k'],
    [' 0 ', '0'], ['1500', '1500'], [' 1.2K ', '1.2K'], ['1,234', '1,234'], ['2k', '2k'],
  ]) assert.equal(formatStarText(raw), expected, String(raw));
  for (const raw of [-1, NaN, Infinity, null, undefined, true, {}, [], '', '  ', '-1', '1e3', '3 stars', 'N/A']) {
    assert.equal(formatStarText(raw), '', String(raw));
  }
});

const cacheKey = 'secfig.github.stars.v3';
const sources = [
  'https://api.github.com/repos/syn796/secfig-atlas',
  'https://ungh.cc/repos/syn796/secfig-atlas',
  'https://img.shields.io/github/stars/syn796/secfig-atlas.json',
];
const github = n => Response.json({ stargazers_count: n });

async function starPage(t, replies, cached, age = 0) {
  let now = 1700000000000;
  t.mock.method(Date, 'now', () => now);
  const sessionStorage = storage();
  if (cached !== undefined) sessionStorage.setItem(cacheKey, JSON.stringify({ text: cached, ts: now - age }));
  const nodes = [{ hidden: true }, { hidden: true }];
  const document = Object.assign(new EventTarget(), {
    visibilityState: 'visible',
    querySelectorAll: selector => selector === '[data-star-count]' ? nodes : [],
  });
  const calls = [];
  const fetch = async (url, options) => {
    calls.push({ url: String(url), ...options });
    const reply = replies[calls.length - 1];
    if (reply instanceof Error) throw reply;
    return reply;
  };
  globals(t, { document, window: new EventTarget(), sessionStorage, fetch });
  const api = await load('repo_meta');
  assert.equal(window.SecFigRepoMeta.refreshStars, api.refreshStars);
  // 入口会主动请求一次，等当前轮次的异步回调执行完再核对渲染结果。
  await nextTurn();
  return {
    calls, api, advance: ms => { now += ms; },
    check(text, urls) {
      assert.deepEqual(calls.map(call => call.url), urls);
      for (const node of nodes) {
        assert.equal(node.hidden, false);
        assert.equal(node.textContent, text);
      }
      assert.equal(JSON.parse(sessionStorage.getItem(cacheKey)).text, text);
    },
  };
}

test('GitHub 返回 200 时更新所有星标节点，非零缓存命中后不再请求', async t => {
  const page = await starPage(t, [github(1256)]);
  page.check('1.3k', [sources[0]]);
  assert.equal(await page.api.refreshStars(), '1.3k');
  page.check('1.3k', [sources[0]]);
});

test('GitHub 返回 403 后只读取 ungh.cc 的 repo.stars', async t => {
  const page = await starPage(t, [
    Response.json({ stargazers_count: 99 }, { status: 403 }),
    Response.json({ stars: 1, repo: { stars: 27 } }),
  ]);
  page.check('27', sources.slice(0, 2));
});

for (const field of ['value', 'message']) {
  test('前两站请求失败后读取 Shields 的 ' + field + ' 字段', async t => {
    const page = await starPage(t, [
      new TypeError('请求失败'), new Response(null, { status: 503 }), Response.json({ [field]: '2.4k' }),
    ]);
    page.check('2.4k', sources);
  });
}

test('命中零值缓存先显示 0，再静默刷新为最新数量', async t => {
  const pending = Promise.withResolvers();
  const page = await starPage(t, [pending.promise], '0');
  page.check('0', [sources[0]]);
  pending.resolve(github(8));
  await nextTurn();
  page.check('8', [sources[0]]);
});

test('刷新遇到缺失字段、无效 JSON 和异常徽章值时保留已显示的数量', async t => {
  const page = await starPage(t, [
    Response.json({}), new Response('无效响应'), Response.json({ message: 'unavailable' }),
  ], '16');
  page.check('16', []);
  assert.equal(await page.api.refreshStars({ bypassCache: true }), '');
  page.check('16', sources);
});

test('返回可见页和重新聚焦共用四秒节流窗口，刷新绕过有效缓存', async t => {
  const page = await starPage(t, [github(12), github(13)], '11');
  const visible = state => {
    document.visibilityState = state;
    document.dispatchEvent(new Event('visibilitychange'));
  };
  const focus = () => window.dispatchEvent(new Event('focus'));
  visible('hidden');
  focus();
  page.check('11', []);
  visible('visible');
  await nextTurn();
  page.check('12', [sources[0]]);
  focus();
  page.check('12', [sources[0]]);
  page.advance(3999);
  focus();
  page.check('12', [sources[0]]);
  page.advance(1);
  focus();
  await nextTurn();
  page.check('13', [sources[0], sources[0]]);
});

test('过期缓存触发请求，重新聚焦后旧响应不能覆盖新值', async t => {
  const pending = Promise.withResolvers();
  const page = await starPage(t, [pending.promise, github(21)], '5', 60000);
  assert.equal(page.calls.length, 1);
  window.dispatchEvent(new Event('focus'));
  await nextTurn();
  assert.ok(page.calls[0].signal.aborted);
  pending.resolve(github(20));
  await nextTurn();
  page.check('21', [sources[0], sources[0]]);
});

// 只模拟选择器和工坊用到的节点操作。筛选、选中状态、分页和回写都由生产模块执行。
class Element extends EventTarget {
  constructor(tag) {
    super();
    this.tag = tag;
    this.children = [];
    this.attributes = new Map();
    this.dataset = {};
    this.style = { setProperty(key, value) { this[key] = value; } };
    this.value = this.className = this.textContent = '';
    this.hidden = this.disabled = this.inert = false;
  }
  get childElementCount() { return this.children.length; }
  get parentElement() { return this.parentNode; }
  get isConnected() { return this === document || !!this.parentNode?.isConnected; }
  get selectedOptions() { return this.children.filter(child => child.value === this.value); }
  get classList() {
    const names = new Set(this.className.split(/\s+/).filter(Boolean));
    return {
      contains: name => names.has(name),
      toggle: (name, active) => {
        if (active) names.add(name);
        else names.delete(name);
        this.className = [...names].join(' ');
      },
    };
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
    if (name === 'class') this.className = value;
    if (['id', 'name', 'type', 'value'].includes(name)) this[name] = value;
    if (['hidden', 'checked', 'disabled'].includes(name)) this[name] = true;
    if (name.startsWith('data-')) this.dataset[name.slice(5)] = value;
  }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  removeAttribute(name) { this.attributes.delete(name); }
  append(...nodes) {
    for (const node of nodes) {
      if (this.tag === 'select' && !this.children.length) this.value = node.value;
      node.parentNode = this;
      this.children.push(node);
    }
  }
  add(option) { this.append(option); }
  prepend(node) { node.parentNode = this; this.children.unshift(node); }
  replaceChildren(...nodes) {
    for (const child of this.children) child.parentNode = null;
    this.children = [];
    this.append(...nodes);
  }
  remove() {
    const parent = this.parentNode;
    if (parent) parent.children.splice(parent.children.indexOf(this), 1);
    this.parentNode = null;
  }
  // 只读取项目固定模板中的标签与属性，不执行脚本、不加载图片。
  set innerHTML(html) {
    this.replaceChildren();
    let parent = this;
    for (const [, end, tag, attrs] of html.matchAll(/<(\/?)([\w-]+)\b([^>]*)>/g)) {
      if (end) { parent = parent.parentNode; continue; }
      const node = new Element(tag);
      for (const [, key, value] of attrs.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
        node.setAttribute(key, value ?? '');
      }
      parent.append(node);
      if (!attrs.endsWith('/') && !['input', 'img', 'br'].includes(tag)) parent = node;
    }
  }
  *descendants() {
    for (const child of this.children) {
      yield child;
      yield* child.descendants();
    }
  }
  querySelectorAll(selector) {
    let scope = [this];
    for (const token of selector.split(/\s+/)) {
      const [, base, attr, value] = token.match(/^([.#]?[\w-]+)?(?:\[([\w-]+)(?:="([^"]*)")?\])?$/);
      scope = scope.flatMap(node => [...node.descendants()].filter(el => {
        if (attr && (!el.attributes.has(attr) || (value !== undefined && el.getAttribute(attr) !== value))) return false;
        if (base?.startsWith('.')) return el.classList.contains(base.slice(1));
        if (base?.startsWith('#')) return el.id === base.slice(1);
        return !base || el.tag === base;
      }));
    }
    return scope;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }
  closest(selector) {
    return this.classList.contains(selector.slice(1)) ? this : this.parentNode?.closest(selector);
  }
  focus() { document.activeElement = this; }
  click() {
    assert.equal(this.disabled, false, '不可点击禁用按钮 ' + (this.id || this.textContent));
    return this.onclick();
  }
  showModal() { this.open = true; }
  close() { this.open = false; this.dispatchEvent(new Event('close')); }
  getContext() { return null; }
  scrollIntoView() {}
  scrollTo() {}
  // 用选项对象移除捕获监听器，兼容 Node 22 的事件实现。
  removeEventListener(type, listener, capture) {
    super.removeEventListener(type, listener, capture === true ? { capture } : capture);
  }
}

function browser(t, fetch = () => assert.fail('不应发起请求')) {
  const document = Object.assign(new Element('document'), {
    head: new Element('head'), body: new Element('body'), documentElement: { lang: 'zh-CN', dataset: {} },
    baseURI: 'https://example.test/', createElement: tag => new Element(tag),
  });
  document.append(document.head, document.body);
  globals(t, { document, window: new EventTarget(), fetch, localStorage: storage() });
  return document;
}

const patterns = ['conceptual', 'framework', 'pipeline', 'architecture', 'sequence', 'taxonomy', 'data_chart'];
const venues = { acm_ccs: { short: 'CCS' }, ndss: { short: 'NDSS' } };
const figures = n => Array.from({ length: n }, (_, i) => ({
  figure_id: 'f' + i, paper_id: 'p' + i, title: '论文 ' + i, caption: '图注 ' + i,
  thumb_path: 'assets/thumb-' + i, preview_path: 'assets/preview-' + i, quality_score: 100 - i,
  venue: i % 2 ? 'ndss' : 'acm_ccs', year: 2026, category: 'system_arch', visual_pattern: patterns[i % 7],
  font_info: { primary_font: '字体 ' + i, font_style: 'serif', font_size_pt: { median: 8 + i / 2 } },
  palette: [{ hex: '#a0b1c2' }], column_layout: 'single_column',
}));

async function openPicker(t, catalog, selectedIds = []) {
  const doc = browser(t);
  const dialog = doc.createElement('dialog');
  const trigger = doc.createElement('button');
  doc.body.append(dialog);
  dialog.append(trigger);
  dialog.showModal();
  trigger.focus();
  const onApply = t.mock.fn();
  const picker = createReferencePicker({
    dialog, t: zh => zh, getAllFigures: () => catalog, getCatalogMeta: () => ({ venues }),
    bindImageFallback: (img, src) => { img.src = src; }, onApply,
  });
  await picker.open(selectedIds);
  const $ = selector => dialog.querySelector(selector);
  const controls = Object.fromEntries($('.sf-picker-filters').querySelectorAll('select').map(el => [el.name, el]));
  const grid = $('.sf-picker-grid');
  const [prev, info, next] = $('.sf-picker-pager').children;
  return {
    picker, dialog, trigger, onApply, $, grid, prev, info, next,
    ids: () => grid.children.map(card => card.dataset.id),
    choices: name => controls[name].children.map(option => option.value),
    search(value) {
      const input = $('.sf-picker-filters input');
      input.value = value;
      input.oninput();
    },
    filter(name, value) {
      const control = controls[name];
      assert.ok(control.children.some(option => option.value === value), '缺少选项 ' + value);
      control.value = value;
      control.onchange();
    },
    only: $('.sf-picker-filters button'), apply: $('.sf-picker-foot .sf-primary'),
  };
}

test('选图器接受一个配置对象，Escape 阻止默认关闭和事件传播并归还焦点', async t => {
  assert.equal(typeof createReferencePicker, 'function');
  assert.equal(createReferencePicker.length, 1);
  const { picker, dialog, trigger, onApply, $ } = await openPicker(t, figures(2));
  for (const method of ['open', 'close', 'isOpen', 'destroy']) assert.equal(typeof picker[method], 'function');
  assert.ok(picker.isOpen() && trigger.inert);
  assert.equal(document.activeElement, $('.sf-picker-filters input'));
  const escape = Object.assign(new Event('keydown', { cancelable: true, bubbles: true }), { key: 'Escape' });
  const stop = t.mock.method(escape, 'stopPropagation');
  dialog.dispatchEvent(escape);
  assert.equal(stop.mock.callCount(), 1);
  assert.ok(escape.defaultPrevented);
  assert.equal(picker.isOpen(), false);
  assert.equal($('.sf-picker-overlay'), null);
  assert.ok(dialog.open && !trigger.inert);
  assert.equal(document.activeElement, trigger);
  assert.equal(onApply.mock.callCount(), 0);
  picker.destroy();
  await picker.open();
  assert.equal(picker.isOpen(), false);
});

test('多关键词跨标题、图注、作者和标签匹配，支持全角字符及会议交叉筛选', async t => {
  const data = figures(4);
  for (const fig of data.slice(0, 3)) {
    Object.assign(fig, { title: 'Atlas', caption: '测试曲线', authors: ['Lin'], tags: ['Latency'] });
  }
  data[2].tags = ['Throughput'];
  const view = await openPicker(t, data);
  view.search('  ＡＴＬＡＳ   曲线 lin LATENCY  ');
  assert.deepEqual(view.ids(), ['f0', 'f1']);
  view.filter('venue', 'acm_ccs');
  assert.deepEqual(view.ids(), ['f0']);
  view.filter('venue', 'ndss');
  assert.deepEqual(view.ids(), ['f1']);
  view.search('不存在的图注');
  assert.deepEqual(view.ids(), []);
  assert.equal(view.$('.sf-picker-message').hidden, false);
  view.search('');
  assert.deepEqual(view.ids(), ['f1', 'f3']);
});

test('七种视觉图式的选项与画廊一致，各自只返回该图式的卡片', async t => {
  const view = await openPicker(t, figures(14));
  assert.deepEqual(Object.keys(VISUAL_PATTERNS), patterns);
  assert.deepEqual(view.choices('visual_pattern'), ['', ...patterns]);
  for (const [i, id] of patterns.entries()) {
    view.filter('visual_pattern', id);
    assert.deepEqual(view.ids(), ['f' + i, 'f' + (i + 7)], id);
  }
});

test('旧报告形式链接保持筛选范围，画廊不再将其作为荣誉名称', () => {
  const data = figures(4);
  ['best_paper', 'honorable_mention', 'artifact_certified', 'main_track']
    .forEach((key, i) => { data[i].paper_tier = key; });
  const catalog = { figures: data, venues: {}, categories: {} };
  const search = createSearch(catalog);
  for (const [key, ids] of Object.entries({ spotlight: ['f1', 'f2'], poster: ['f3'] })) {
    const results = search(readFilters('?paper_tier=' + key, catalog));
    assert.deepEqual(results.map(f => f.figure_id).sort(), ids);
    const tier = PAPER_TIERS[key];
    for (const label of [...tier.label, ...tier.short]) assert.doesNotMatch(label, /spotlight|poster/i);
  }
});

test('三档分级兼容原始索引和画廊归并值，缺失分级时才参考奖项和徽章', async t => {
  const data = figures(9);
  ['best_paper', 'honorable_mention', 'artifact_certified', 'main_track', 'spotlight', 'poster']
    .forEach((tier, i) => { data[i].paper_tier = tier; });
  data[3].awards = ['Best Paper'];
  data[6].awards = ['Distinguished Paper'];
  data[7].artifact_badges = ['Available'];
  const view = await openPicker(t, data);
  const groups = { best_paper: ['f0', 'f6'], spotlight: ['f1', 'f2', 'f4', 'f7'], poster: ['f3', 'f5', 'f8'] };
  assert.deepEqual(Object.keys(PAPER_TIERS), Object.keys(groups));
  assert.deepEqual(view.choices('paper_tier'), ['', ...Object.keys(groups)]);
  for (const [id, expected] of Object.entries(groups)) {
    view.filter('paper_tier', id);
    assert.deepEqual(view.ids(), expected, id);
  }
});

test('49 张按 24、24、1 分页，跨页多选可仅看已选并按选择顺序提交原对象', async t => {
  const data = figures(49);
  const view = await openPicker(t, data, ['f48', 'f48', '已失效']);
  const { grid, prev, next, info, only, apply, onApply } = view;
  assert.ok(prev.disabled && !next.disabled);
  for (const [page, size] of [[1, 24], [2, 24], [3, 1]]) {
    if (page > 1) next.click();
    assert.deepEqual(view.ids(), data.slice((page - 1) * 24, page * 24).map(f => f.figure_id));
    assert.equal(grid.childElementCount, size);
    assert.match(info.textContent, new RegExp(page + ' / 3.*49'));
    if (page < 3) grid.children[0].click();
  }
  assert.ok(next.disabled && !prev.disabled);
  assert.equal(grid.children[0].getAttribute('aria-pressed'), 'true');
  prev.click();
  assert.ok(grid.children[0].classList.contains('is-selected'));
  only.click();
  assert.equal(only.getAttribute('aria-pressed'), 'true');
  assert.deepEqual(view.ids(), ['f0', 'f24', 'f48']);
  assert.ok(prev.disabled && next.disabled);
  grid.children[0].click();
  assert.deepEqual(view.ids(), ['f24', 'f48']);
  only.click();
  assert.equal(only.getAttribute('aria-pressed'), 'false');
  assert.equal(grid.children[0].getAttribute('aria-pressed'), 'false');
  apply.click();
  assert.equal(view.picker.isOpen(), false);
  assert.equal(onApply.mock.callCount(), 1);
  const [selection] = onApply.mock.calls[0].arguments;
  assert.deepEqual(selection.map(f => f.figure_id), ['f48', 'f24']);
  assert.equal(selection[0], data[48]);
  assert.equal(selection[1], data[24]);
});

test('仅看已选时移除末页最后一张回到有效页，清空后可以提交空池', async t => {
  const data = figures(25);
  const view = await openPicker(t, data, data.map(f => f.figure_id));
  view.only.click();
  view.next.click();
  view.grid.children[0].click();
  assert.equal(view.ids().length, 24);
  assert.ok(view.prev.disabled && view.next.disabled);
  assert.match(view.info.textContent, /1 \/ 1.*24/);
  view.$('.sf-picker-clear').click();
  assert.deepEqual(view.ids(), []);
  assert.match(view.$('.sf-picker-message').textContent, /尚未选择/);
  view.apply.click();
  assert.deepEqual(view.onApply.mock.calls[0].arguments, [[]]);
});

// 在同一页面挂载画廊和工坊，使用本地蓝图模板，并从模拟请求中读取实际生成的提示词。
async function studioPage(t) {
  const requests = [];
  const doc = browser(t, async (url, options) => {
    if (options?.method === 'POST') {
      requests.push(JSON.parse(options.body));
      return Response.json({ choices: [{ message: { content: '<svg/>' } }] });
    }
    const pathname = new URL(url, document.baseURI).pathname;
    if (pathname === '/data/asset_config.json') return Response.json({});
    if (pathname === '/data/figures.json') return Response.json({ figures: figures(8), venues });
    if (pathname.endsWith('/web/templates/blueprints.json')) return Response.json(require('../web/templates/blueprints.json'));
    throw new Error('未配置的模拟请求 ' + url);
  });
  const $ = selector => doc.querySelector(selector);
  doc.body.innerHTML = read('index.html').match(/<body\b[^>]*>([\s\S]*)<\/body>/i)[1];
  // 首页排序框在表单外，单选组会随筛选器重绘而改变。
  const form = $('#filters');
  Object.defineProperty(form, 'elements', { get() {
    const fields = {};
    for (const el of [...form.descendants(), ...doc.querySelectorAll('[form="filters"]')]) {
      if (!el.name) continue;
      if (el.type === 'radio') (fields[el.name] ??= []).push(el);
      else fields[el.name] = el;
    }
    return fields;
  } });
  globals(t, {
    location: new URL(doc.baseURI), history: { replaceState() {} }, RadioNodeList: Array,
    Option: class extends Element {
      constructor(text, value) { super('option'); this.text = text; this.value = String(value); }
    },
    requestAnimationFrame() {}, cancelAnimationFrame() {},
  });
  await load('app');
  await nextTurn();
  const studio = await load('studio');
  t.after(() => studio.close());
  assert.equal(window.SecFigStudio.open, studio.open);
  const app = window.SecFigApp;
  return {
    app, studio, $, requests,
    selected: () => app.getSelectedReferenceFigures().map(f => f.figure_id),
    thumbs: () => doc.querySelectorAll('.sf-ref-thumb'),
    current: () => doc.querySelectorAll('.sf-ref-thumb[aria-current="true"]').map(el => el.title),
  };
}

test('画廊公开七个工坊接口，收藏按顺序去重并过滤失效图号', async t => {
  const { app, $, selected } = await studioPage(t);
  for (const key of [
    'getSelectedReferenceFigures', 'getAllFigures', 'getCatalogMeta', 'setReferenceIds',
    'addReferenceIds', 'removeReferenceId', 'openStudio',
  ]) assert.equal(typeof app[key], 'function', key);
  assert.deepEqual(app.getCatalogMeta().venues, venues);
  assert.ok(app.getCatalogMeta().categories.system_arch);
  const copy = app.getAllFigures();
  assert.equal(copy.length, 8);
  copy.pop();
  assert.equal(app.getAllFigures().length, 8);
  app.setReferenceIds(['f2', 'f0', 'f2', 'missing']);
  assert.deepEqual(selected(), ['f2', 'f0']);
  app.addReferenceIds(['f2', 'f1']);
  assert.deepEqual(selected(), ['f2', 'f0', 'f1']);
  app.removeReferenceId('f0');
  assert.deepEqual(selected(), ['f2', 'f1']);
  assert.equal($('#saved-count').textContent, '2');
  assert.deepEqual(JSON.parse(localStorage.getItem('secfig.references')), selected());
  const buttons = $('#gallery').querySelectorAll('[data-action="save"]');
  assert.deepEqual(buttons.slice(0, 3).map(el => el.getAttribute('aria-pressed')), ['false', 'true', 'true']);
});

test('工坊显式空数组显示空池，省略参数读取收藏，焦点图和对照选项可独立指定', async t => {
  const { app, studio, $, thumbs, current, selected } = await studioPage(t);
  app.setReferenceIds(['f0', 'f1', 'f2']);
  const write = t.mock.method(app, 'setReferenceIds');
  await studio.open([], { openCompare: true });
  assert.equal($('.sf-ref-empty').hidden, false);
  assert.ok($('.sf-ref-strip').hidden && $('.sf-ref-pane').hidden);
  assert.equal(thumbs().length, 0);
  await studio.open();
  assert.ok($('.sf-ref-empty').hidden && !$('.sf-ref-strip').hidden);
  assert.equal(thumbs().length, 3);
  assert.deepEqual(current(), [thumbs()[0].title]);
  assert.equal($('.sf-ref-pane').hidden, false);
  const subset = app.getAllFigures().slice(1, 3);
  await app.openStudio(subset, { focusFigureId: 'f2', openCompare: false });
  assert.equal(thumbs().length, 2);
  assert.deepEqual(current(), [thumbs()[1].title]);
  assert.equal($('.sf-ref strong').textContent, '论文 2');
  assert.ok($('.sf-ref-pane').hidden);
  assert.equal($('.sf-stage-body').classList.contains('sf-stage-split'), false);
  $('#sf-compare-toggle').click();
  assert.ok($('.sf-stage-body').classList.contains('sf-stage-split'));
  assert.equal($('.sf-ref-pane-img').src, './assets/preview-2');
  thumbs()[0].click();
  assert.deepEqual(current(), [thumbs()[0].title]);
  assert.equal($('.sf-ref-pane-img').src, './assets/preview-1');
  assert.deepEqual(selected(), ['f0', 'f1', 'f2']);
  assert.equal(write.mock.callCount(), 0);
});

test('工坊应用多选、移除和清空均回写画廊，删除前一张保留当前主图', async t => {
  const { app, studio, $, selected, current, thumbs } = await studioPage(t);
  const write = t.mock.method(app, 'setReferenceIds');
  await studio.open([]);
  await $('#sf-pick-empty').click();
  const cards = $('.sf-picker-grid').children;
  cards[1].click();
  cards[3].click();
  assert.deepEqual(selected(), []);
  $('.sf-picker-foot .sf-primary').click();
  assert.deepEqual(selected(), ['f1', 'f3']);
  assert.equal(thumbs().length, 2);
  assert.equal($('.sf-ref-pane').hidden, false);
  thumbs()[1].click();
  await $('#sf-pick-refs').click();
  const grid = $('.sf-picker-grid');
  assert.deepEqual(grid.querySelectorAll('.is-selected').map(card => card.dataset.id), ['f1', 'f3']);
  grid.children[5].click();
  $('.sf-picker-foot .sf-primary').click();
  assert.deepEqual(current(), [thumbs()[1].title]);
  $('.sf-ref-remove').click();
  assert.deepEqual(selected(), ['f3', 'f5']);
  assert.deepEqual(current(), [thumbs()[0].title]);
  assert.equal($('.sf-ref strong').textContent, '论文 3');
  $('#sf-clear-refs').click();
  assert.deepEqual(selected(), []);
  assert.equal(thumbs().length, 0);
  assert.equal($('.sf-ref-empty').hidden, false);
  assert.ok($('.sf-ref-pane').hidden);
  assert.deepEqual(write.mock.calls.map(call => call.arguments[0]), [
    ['f1', 'f3'], ['f1', 'f3', 'f5'], ['f3', 'f5'], [],
  ]);
});

test('AI 提示词最多使用六图，末位主图优先且保留各图的字体、图式和配色', async t => {
  const { app, $, requests, selected } = await studioPage(t);
  const data = app.getAllFigures();
  const ids = data.map(f => f.figure_id);
  app.setReferenceIds(ids);
  await app.openStudio(data, { focusFigureId: 'f7', openCompare: true });
  assert.equal($('.sf-ref-pane').hidden, false);
  $('#sf-ai').click();
  $('#sf-abstract').value = '模拟摘要';
  $('#sf-key').value = 'offline-test';
  await $('#sf-generate').click();
  assert.equal(requests.length, 1);
  const user = requests[0].messages.find(message => message.role === 'user');
  const { references } = JSON.parse(user.content);
  assert.equal(references.length, 6);
  const order = [7, 0, 1, 2, 3, 4];
  assert.deepEqual(references.map(ref => ref.caption), order.map(i => '图注 ' + i));
  for (const [i, ref] of references.entries()) {
    const n = order[i];
    assert.equal(ref.primary, i === 0);
    assert.equal(ref.visualPattern, patterns[n % 7]);
    assert.deepEqual(ref.font, { primary: '字体 ' + n, style: 'serif', medianPt: 8 + n / 2 });
    assert.deepEqual(ref.palette, ['#A0B1C2']);
    assert.equal(ref.layout, 'single_column');
  }
  assert.deepEqual(selected(), ids);
});

// 分开读取选择器与声明，排除注释和同名前缀的干扰，也要覆盖媒体查询中的规则。
function cssRules(file) {
  const css = read('web/styles/' + file).replace(/\/\*[\s\S]*?\*\//g, '');
  return Array.from(css.matchAll(/([^{}]+)\{([^{}]+)\}/g), ([, selector, body]) => ({
    selector: selector.trim().replace(/\s+/g, ' '), body: body.trim(),
  }));
}

test('工坊导入选图器，参考池、分栏与选图器使用的类名均有对应样式', () => {
  const studio = read('web/js/studio.js');
  const picker = read('web/js/studio_picker.js');
  assert.match(studio, /import\s*\{\s*createReferencePicker\s*\}\s*from\s*['"]\.\/studio_picker\.js['"]/);
  const studioClasses = [...studio.matchAll(/(?:\bclass(?:Name)?\s*=\s*|\.classList\.toggle\(\s*)['"]([^'"]+)['"]/g)]
    .flatMap(match => match[1].split(/\s+/)).filter(name => /^sf-(?:stage|ref)-/.test(name));
  const pickerClasses = Array.from(picker.matchAll(/['"](sf-picker-[\w-]+)/g), match => match[1]);
  for (const name of ['sf-ref-strip', 'sf-ref-thumb', 'sf-stage-split', 'sf-ref-pane']) {
    assert.ok(studioClasses.includes(name), '工坊缺少类名 ' + name);
  }
  for (const name of ['sf-picker-overlay', 'sf-picker-modal', 'sf-picker-grid', 'sf-picker-card']) {
    assert.ok(pickerClasses.includes(name), '选图器缺少类名 ' + name);
  }
  // 只统计被样式直接修饰的元素，避免仅有缩略图内的 img 样式也算作按钮定义。
  const targets = cssRules('studio.css').flatMap(rule => rule.selector.split(','))
    .map(selector => selector.trim().split(/\s+/).at(-1));
  const defined = new Set(targets.flatMap(target => Array.from(target.matchAll(/\.(sf-[\w-]+)/g), m => m[1])));
  const used = new Set([...studioClasses, ...pickerClasses]);
  assert.deepEqual([...used].filter(name => !defined.has(name)), [], '缺少对应的工坊样式');
});

test('主样式仅在网格中隐藏论文标题，列表保留标题，全屏灯箱铺满视口并隐藏侧栏', () => {
  const rules = cssRules('main.css');
  function declarations(target) {
    const matches = rules.filter(rule => rule.selector.split(/,\s*/).includes(target));
    assert.ok(matches.length, '缺少样式选择器 ' + target);
    return matches.map(rule => rule.body).join('\n');
  }
  const hidden = /display\s*:\s*none\b/i;
  assert.match(declarations('.gallery:not(.list) .card-title'), hidden);
  // 列表沿用基础标题的显示方式，只在专属规则中调整字号和边距。
  assert.doesNotMatch(declarations('.card-title'), hidden);
  assert.doesNotMatch(declarations('.list .card-title'), hidden);
  const fullscreen = declarations('#lightbox.is-fullscreen');
  assert.match(fullscreen, /(?:^|;)\s*width\s*:\s*100vw\b/);
  assert.match(fullscreen, /(?:^|;)\s*height\s*:\s*100d?vh\b/);
  assert.match(declarations('#lightbox.is-fullscreen .sidebar'), hidden);
});
