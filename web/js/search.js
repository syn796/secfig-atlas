const all = Object.freeze([]);
export const DEFAULT_FILTERS = Object.freeze({
  q: '', venue: all, venue_tier: all, paper_tier: all, year: all, category: all, visual_pattern: all,
  award: false, artifact: false, layout: all, hue: all, sort: 'quality',
});

// 空数组表示不限。兼容旧版直接传入单个筛选值的调用方。
const values = value => Array.isArray(value) ? value : value ? [value] : [];
export function toggleChoice(selected, id) {
  if (!id) return all;
  return selected.includes(id) ? selected.filter(value => value !== id) : [...selected, id];
}

// 沿用旧链接的筛选键。按已记录的奖项与徽章分组，不推断会议报告形式。
export const PAPER_TIERS = {
  best_paper: {
    icon: 'award', label: ['论文奖', 'Paper awards'], short: ['论文奖', 'Awards'],
    hint: ['最佳、杰出、最佳学生论文或时间考验奖', 'Best, distinguished, best student or test-of-time paper'],
  },
  spotlight: {
    icon: 'medal', label: ['提名与研究制品', 'Mentions & artifacts'], short: ['提名/制品', 'HM / AE'],
    hint: ['荣誉提名、亚军、研究制品奖或认证', 'Honorable mentions, runners-up, artifact awards or badges'],
  },
  poster: {
    icon: 'pages', label: ['未记录奖项或认证', 'No record'], short: ['未记录', 'No record'],
    hint: ['当前索引未记录上述奖项或研究制品徽章', 'No listed award or artifact badge in this index'],
  },
};
const tierOrder = Object.keys(PAPER_TIERS);
const paperTierAliases = {
  best_paper: 'best_paper',
  spotlight: 'spotlight',
  honorable_mention: 'spotlight',
  artifact_certified: 'spotlight',
  artifact_evaluated: 'spotlight',
  poster: 'poster',
  main_track: 'poster',
  regular: 'poster',
};
function normalizePaperTier(value) {
  if (typeof value !== 'string') return '';
  const id = normalize(value).trim().replace(/[\s-]+/g, '_');
  return Object.hasOwn(paperTierAliases, id) ? paperTierAliases[id] : '';
}

export const VENUE_TIERS = {
  big4: ['安全四大 Big 4', 'Big 4 security conferences'],
  top_journal: ['安全顶刊 TIFS·TDSC', 'Top journals · TIFS / TDSC'],
  top_specialized: ['细分顶会', 'Specialized conferences'],
  preprint: ['开放预印本', 'Open preprints'],
};
const venueGroups = {
  usenix_sec: 'big4', ndss: 'big4', ieee_sp: 'big4', acm_ccs: 'big4',
  ieee_tifs: 'top_journal', ieee_tdsc: 'top_journal',
  popets: 'top_specialized', eurosp: 'top_specialized', acsac: 'top_specialized', raid: 'top_specialized', asiaccs: 'top_specialized',
  iacr_eprint: 'preprint',
};

// 旧目录将隐私会议单列，并用 Crypto OA 表示预印本存档。
const venueAliases = {
  big_4: 'big4', top_conf: 'top_specialized', privacy_top: 'top_specialized',
  crypto_oa: 'preprint', open_preprint: 'preprint',
};
function venueTier(value) {
  if (typeof value !== 'string') return '';
  const id = normalize(value).trim().replace(/[\s-]+/g, '_');
  if (Object.hasOwn(VENUE_TIERS, id)) return id;
  return Object.hasOwn(venueAliases, id) ? venueAliases[id] : '';
}

export function paperTier({ paper_tier, awards, artifact_badges }) {
  const mapped = normalizePaperTier(paper_tier);
  if (mapped) return mapped;
  // 同一奖名中的提名或亚军不计入论文奖。
  let spotlight = false;
  for (const award of [awards ?? []].flat()) {
    const name = normalize(String(award)).replace(/[\W_]+/g, ' ');
    if (/\b(?:honou?rable mention|runner ?up)\b/.test(name)) spotlight = true;
    else if (/\b(?:best (?:student )?paper|distinguished paper|test of time)\b/.test(name)) return 'best_paper';
    else if (/\b(?:spotlight|(?:distinguished|best) artifact|artifact (?:evaluated|certified))\b/.test(name)) spotlight = true;
  }
  if (spotlight || artifact_badges?.length) return 'spotlight';
  return 'poster';
}

// 顺序同时用于筛选栏和图例。短名用于紧凑视图，全名用于检索和详情。
export const VISUAL_PATTERNS = {
  conceptual: { short: '概念对比', zh: '概念与范式对比', en: 'Conceptual' },
  framework: { short: '系统框架', zh: '系统框架与信任边界', en: 'Framework' },
  pipeline: { short: '流程图', zh: '流水线与攻击/分析流程', en: 'Pipeline' },
  architecture: { short: '组件架构', zh: '内部组件与微架构', en: 'Architecture' },
  sequence: { short: '协议时序', zh: '协议交互与时序图', en: 'Sequence' },
  taxonomy: { short: '分类矩阵', zh: '分类全景与对比矩阵', en: 'Taxonomy' },
  data_chart: { short: '数据图表', zh: '实验数据与评估图表', en: 'Data Chart' },
};

// 旧索引中，研究方向只能提供默认值。图注明确写出构图时优先使用图注。
const patternDefaults = {
  threat_model: 'framework', attack_flow: 'pipeline', system_arch: 'framework',
  protocol_seq: 'sequence', analysis_pipeline: 'pipeline', llm_ai_sec: 'conceptual',
  hardware_sidechannel: 'architecture', empirical_measurement: 'data_chart',
};

const captionRules = [
  ['taxonomy',
    /\b(taxonom(?:y|ies)|classification (tree|scheme|hierarchy)|(?:comparison|feature) (matrix|table)|landscape|various types of|venn diagram)\b/,
    /分类(?:体系|树|全景|图谱)|(?:对比|比较)矩阵|生态图谱|维恩图/],
  ['sequence',
    /\b(sequence diagram|message (exchange|sequence|flow)|protocol (run|interaction|transcript)|handshake|timing diagram|swimlane)\b/,
    /时序图|序列图|消息(?:交换|交互|序列)|协议交互|握手过程|泳道图/],
  ['data_chart',
    /\b((bar|pie|line) charts?|(?:scatter|box|violin|bar|line) ?plots?|histograms?|heat ?maps?|e?cdfs?|t sne|(?:roc|precision recall|learning) curves?|latency breakdown)\b/,
    /柱状图|条形图|折线图|散点图|直方图|饼图|箱线图|热力图|曲线图/],
  ['conceptual',
    /\b(conceptual|paradigms?|motivating example|illustration of why|principle of|causal (graph|relationships)|before and after|side by side|study setup with|approaches for)\b/,
    /概念|范式|原理图|动机示例|前后对比|场景对比/],
  ['pipeline',
    /\b(pipelines?|workflows?|flow ?charts?|(?:attack|analysis|data|control) flow|attack chain|step by step|process of)\b/,
    /流水线|流程|工作流|攻击链|分步/],
  ['architecture',
    /\b(micro ?architecture|internal (structure|architecture|components?)|architectural components?|block diagram|(?:packet|memory) (layout|formats?|partition)|(?:model|layer|layered) architecture|structure overview|(?:binary|merkle) trees?|tree for input)\b/,
    /微架构|内部(?:结构|组件|架构)|分层架构|模块结构|内存布局/],
  ['framework',
    /\b(framework|system (overview|model|architecture)|high level architecture|trust boundar(?:y|ies)|(?:threat|adversary) model)\b/,
    /系统(?:框架|总览|架构|模型)|信任边界|威胁模型/],
  // 数值词也会出现在流程图的说明中，优先级低于直接描述画法的词。
  ['data_chart',
    /\b((experimental|evaluation) results?|performance (comparison|of)|proportion of|accuracy|throughput|latenc(?:y|ies)|distribution of|overhead)\b/,
    /实验结果|评估结果|性能对比|准确率|吞吐量|延迟分布/],
];

export function withVisualPattern(figure) {
  const { visual_pattern, category, caption } = figure;
  if (typeof visual_pattern === 'string' && Object.hasOwn(VISUAL_PATTERNS, visual_pattern)) return figure;
  const text = normalize(typeof caption === 'string' ? caption : '').replace(/[\s‐‑–—-]+/g, ' ');
  const rule = captionRules.find(([, en, zh]) => en.test(text) || zh.test(text));
  const fallback = Object.hasOwn(patternDefaults, category) ? patternDefaults[category] : 'conceptual';
  return { ...figure, visual_pattern: rule?.[0] ?? fallback };
}

export function withFigureMetadata(source) {
  const figure = withVisualPattern(source);
  const paper_tier = paperTier(figure);
  const venue_tier = venueTier(figure.venue_tier) ||
    (Object.hasOwn(venueGroups, figure.venue) ? venueGroups[figure.venue] : '');
  if (figure.paper_tier === paper_tier && figure.venue_tier === venue_tier) return figure;
  return { ...figure, paper_tier, venue_tier };
}

const layouts = ['single_column', 'double_column', 'full_page'];
const hues = ['blue', 'teal', 'amber', 'red', 'purple', 'green', 'neutral'];
const orders = {
  quality: (a, b) => b.quality_score - a.quality_score,
  paper_tier: (a, b) => tierOrder.indexOf(a.paper_tier) - tierOrder.indexOf(b.paper_tier) || b.quality_score - a.quality_score,
  year: (a, b) => b.year - a.year,
  figure: (a, b) => a.figure_number - b.figure_number,
};
export const POPULAR = Object.freeze({ hot7: 'week', hot30: 'month', likes: 'total' });

export function readFilters(search, catalog) {
  const params = new URLSearchParams(search);
  const filters = { ...DEFAULT_FILTERS };
  const read = (key, parse) => [...new Set(params.getAll(key)
    .flatMap(value => value.split(',')).map(value => parse(value.trim())).filter(Boolean))];
  const known = options => value => Object.hasOwn(options, value) && value;
  const sort = params.get('sort');

  filters.q = params.get('q') ?? '';
  filters.venue = read('venue', known(catalog.venues));
  filters.venue_tier = read('venue_tier', venueTier);
  filters.paper_tier = read('paper_tier', normalizePaperTier);
  filters.category = read('category', known(catalog.categories));
  filters.visual_pattern = read('visual_pattern', known(VISUAL_PATTERNS));
  filters.year = read('year', y => /^\d{4}$/.test(y) && +y >= 2015 && +y <= 2030 && y);
  filters.layout = read('layout', id => layouts.includes(id) && id);
  filters.hue = read('hue', id => hues.includes(id) && id);
  if (Object.hasOwn(orders, sort) || Object.hasOwn(POPULAR, sort)) filters.sort = sort;
  filters.award = ['1', 'true'].includes(params.get('award'));
  filters.artifact = ['1', 'true'].includes(params.get('artifact'));
  return filters;
}

export function writeFilters(filters, url) {
  // 仅更新画廊管理的参数，保留其他模块的参数和页面锚点。
  const next = new URL(url);
  for (const [key, initial] of Object.entries(DEFAULT_FILTERS)) {
    const value = filters[key] ?? initial;
    if (Array.isArray(initial)) {
      next.searchParams.delete(key);
      for (const id of new Set(values(value))) next.searchParams.append(key, id);
    } else if (value === initial) next.searchParams.delete(key);
    else next.searchParams.set(key, value === true ? '1' : value);
  }
  return next;
}

function normalize(text) {
  return text.normalize('NFKC').toLowerCase();
}

export function createSearch(catalog, categoryAliases = {}) {
  // 新方向名和索引里的旧分类名都可检索，已分享的关键词链接继续有效。
  const entries = catalog.figures.map(source => {
    const figure = withFigureMetadata(source);
    const venue = catalog.venues[figure.venue];
    const pattern = figure.visual_pattern;
    const { short, zh, en } = VISUAL_PATTERNS[pattern];
    const categories = [figure.category, ...(figure.secondary_categories ?? [])];
    const names = categories.flatMap(id => {
      const label = catalog.categories[id];
      const alias = categoryAliases[id];
      return [id, label?.zh, label?.en, alias?.zh, alias?.en];
    });
    const text = normalize([
      figure.title, ...(figure.authors ?? []), figure.caption, ...(figure.tags ?? []),
      figure.venue, figure.venue_name, venue?.short, venue?.name, figure.year, ...names, pattern, short, zh, en,
    ].join(' '));
    return { figure, categories, text };
  });

  // 按需缓存稳定排序。改变关键词或筛选项时只做一遍扫描。
  const sorted = new Map();
  return (filters = DEFAULT_FILTERS, { saved, counts, tierCounts, likes } = {}) => {
    const { q, award, artifact, sort } = filters;
    const venues = values(filters.venue), venueTiers = values(filters.venue_tier);
    const years = values(filters.year).map(Number), categoriesWanted = values(filters.category);
    const tiers = values(filters.paper_tier), patterns = values(filters.visual_pattern);
    const layoutsWanted = values(filters.layout), huesWanted = values(filters.hue);
    const order = Object.hasOwn(orders, sort) ? sort : DEFAULT_FILTERS.sort;
    if (!sorted.has(order)) {
      const compare = orders[order];
      sorted.set(order, entries.slice().sort((a, b) => compare(a.figure, b.figure)));
    }

    const terms = normalize(q ?? '').split(/\s+/).filter(Boolean);
    const metric = Object.hasOwn(POPULAR, sort) && POPULAR[sort];
    const score = f => likes?.get(f.figure_id)?.[metric] ?? 0;
    const results = [];
    for (const { figure, categories, text } of sorted.get(order)) {
      // 在统计筛选项之前排除本时段零赞的图，历史赞只计入相应的榜单。
      if (metric && score(figure) < 1) continue;
      if (saved && !saved.has(figure.figure_id)) continue;
      if (venues.length && !venues.includes(figure.venue)) continue;
      if (venueTiers.length && !venueTiers.includes(figure.venue_tier)) continue;
      if (years.length && !years.includes(figure.year)) continue;
      if (categoriesWanted.length && !categories.some(id => categoriesWanted.includes(id))) continue;
      if (award && !figure.awards?.length) continue;
      if (artifact && !figure.artifact_badges?.length) continue;
      if (layoutsWanted.length && !layoutsWanted.includes(figure.column_layout ?? 'double_column')) continue;
      if (huesWanted.length && !huesWanted.includes(figure.dominant_hue ?? 'blue')) continue;
      if (terms.length && !terms.every(term => text.includes(term))) continue;
      // 每组计数只忽略本组限制，切换前即可看到保留其他条件时的配图数。
      const pattern = figure.visual_pattern;
      const matchesPattern = !patterns.length || patterns.includes(pattern);
      const tier = figure.paper_tier;
      if (tierCounts && matchesPattern) tierCounts[tier] = (tierCounts[tier] ?? 0) + 1;
      if (tiers.length && !tiers.includes(tier)) continue;
      if (counts) counts[pattern] = (counts[pattern] ?? 0) + 1;
      if (matchesPattern) results.push(figure);
    }
    // 热门榜随点赞变化，不能复用静态排序缓存。稳定排序让同票配图保持质量分顺序。
    if (likes?.size && metric) {
      results.sort((a, b) => score(b) - score(a));
    }
    return results;
  };
}
