const preference = 'secfig.asset_source';
const endpoints = { hf: 'https://huggingface.co', mirror: 'https://hf-mirror.com' };
const labels = {
  auto: ['自动', 'Auto'], local: ['本地', 'Local'], hf: ['HF', 'HF'], mirror: ['国内镜像', 'Mirror'],
};
const bases = { local: './' };
let mode;
let source = 'local';
let autoProbe, autoSource;
let sample;

// 配置和本地图包都允许缺失。只探测可选资源，不把预期的 404 当成页面加载错误。
async function requestLocal({ url, method }) {
  try {
    const response = await fetch(url, { method, signal: AbortSignal.timeout(method === 'HEAD' ? 1500 : 4000) });
    if (method === 'HEAD') {
      if ([405, 501].includes(response.status)) return 'unsupported';
      return response.ok && !response.headers.get('content-type')?.startsWith('text/html');
    }
    return response.ok ? await response.json() : null;
  } catch { return null; }
}

// 同一个模块也用作短生命周期的探测线程，页面传入绝对地址以兼容子目录部署。
if (typeof WorkerGlobalScope !== 'undefined') {
  self.onmessage = async event => self.postMessage(await requestLocal(event.data));
}

async function optionalResource(path, method = 'GET') {
  const request = { url: new URL(path, document.baseURI).href, method };
  let worker, timer;
  try {
    worker = new Worker(import.meta.url, { type: 'module' });
    return await new Promise((resolve, reject) => {
      worker.onmessage = event => resolve(event.data);
      worker.onerror = event => { event.preventDefault(); reject(); };
      timer = setTimeout(reject, method === 'HEAD' ? 2000 : 5000);
      worker.postMessage(request);
    });
  } catch {
    // 浏览器禁用工作线程时仍能从主线程加载。
    return requestLocal(request);
  } finally {
    clearTimeout(timer);
    worker?.terminate();
  }
}

const configReady = typeof document !== 'undefined' && optionalResource('./data/asset_config.json');

function configure(config) {
  const repo = config?.hf_repo_id;
  if (typeof repo !== 'string' || !/^[\w-][\w.-]*(?:\/[\w-][\w.-]*)?$/.test(repo.trim())) return;
  const revision = (typeof config.revision === 'string' && config.revision.trim()) || 'main';
  const suffix = `/datasets/${repo.trim()}/resolve/${encodeURIComponent(revision)}/`;
  for (const [key, fallback] of Object.entries(endpoints)) {
    let base = fallback;
    try {
      const url = new URL(config.endpoints?.[key] || fallback);
      if (['https:', 'http:'].includes(url.protocol) && !url.search && !url.hash && !url.username && !url.password) {
        base = url.href.replace(/\/+$/, '');
      }
    } catch {}
    bases[key] = base + suffix;
  }
}

function urlFor(path, key) {
  return bases[key] + path.replace(/^\.\//, '').split('/').map(encodeURIComponent).join('/');
}

export function resolveAssetUrl(relPath) {
  return urlFor(relPath, source);
}

// 直接解码样图，避免因跨域响应不允许脚本读取而误判可用的图源。
function probeImage(key, signal) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.referrerPolicy = 'no-referrer';
    image.onload = () => resolve(key);
    image.onerror = reject;
    signal.addEventListener('abort', () => {
      image.removeAttribute('src');
      reject();
    }, { once: true });
    image.src = urlFor(sample, key);
  });
}

async function detectSource() {
  if (!sample) return 'local';
  const local = await optionalResource(urlFor(sample, 'local'), 'HEAD');
  if (local === true) return 'local';
  if (local === 'unsupported') {
    try { return await probeImage('local', AbortSignal.timeout(1500)); } catch {}
  }
  const race = new AbortController();
  const timer = setTimeout(() => race.abort(), 4000);
  try {
    return await Promise.any(['hf', 'mirror'].map(key => probeImage(key, race.signal)));
  } catch {
    // 两个远端暂时都不可达时，仍允许每张图独立尝试各个来源。
    return 'local';
  } finally {
    clearTimeout(timer);
    race.abort();
  }
}

export function bindImageFallback(image, relPath) {
  image.dataset.assetPath = relPath;
  image.hidden = false;
  const url = resolveAssetUrl(relPath);
  if (image.getAttribute('src') === url && image.naturalWidth) return;
  const media = image.closest('.media');
  if (media?.classList.contains('failed')) {
    media.classList.replace('failed', 'skeleton');
  }
  image.src = url;
}

function retryImage(event) {
  const image = event.target;
  const path = image.dataset?.assetPath;
  if (!path || !bases.hf || !(image instanceof HTMLImageElement)) return;
  const urls = [...new Set([source, 'local', 'mirror', 'hf'].map(key => urlFor(path, key)))];
  const index = urls.indexOf(image.getAttribute('src'));
  if (index < 0 || index + 1 === urls.length) return;
  // 中间失败不触发画廊的失败占位或工坊的隐藏逻辑。
  event.stopPropagation();
  image.closest('.media')?.classList.add('skeleton');
  image.src = urls[index + 1];
}

export function renderAssetSource() {
  const select = document.querySelector('#asset-source');
  if (!select || !mode) return;
  const en = document.documentElement.lang.startsWith('en');
  const name = key => labels[key][en ? 1 : 0];
  select.replaceChildren(...Object.keys(labels).map(key => new Option(name(key), key)));
  select.disabled = !bases.hf;
  select.value = mode;
  select.setAttribute('aria-label', en ? 'Assets' : '图源');
  const picker = select.parentElement;
  const pending = mode === 'auto' && !autoSource;
  picker.querySelector('.asset-mode').textContent = name(mode);
  picker.querySelector('.asset-active').textContent = mode === 'auto' ? ' · ' + (pending ? '…' : name(source)) : '';
  let hint = (en ? 'Current source: ' : '当前图源：') + name(source);
  if (pending) hint = en ? 'Checking image sources…' : '正在检测图源…';
  if (!bases.hf) hint = en ? 'Using local images. No remote dataset configured.' : '使用本地图库，尚未配置远程数据集。';
  picker.title = select.title = hint;
}

async function chooseSource(next) {
  mode = next;
  if (next === 'auto' && !autoSource) {
    // 探测期间保留原图，用户仍可直接切到指定图源。
    renderAssetSource();
    autoSource = await (autoProbe ??= detectSource());
    if (mode !== next) return;
  }
  source = next === 'auto' ? autoSource : next;
  renderAssetSource();
  for (const image of document.querySelectorAll('img[data-asset-path]')) {
    if (image.closest('dialog:not([open]), [hidden]:not(img)')) continue;
    bindImageFallback(image, image.dataset.assetPath);
  }
}

export async function initAssetLoader(firstThumb) {
  const config = await configReady;
  configure(config);
  sample = firstThumb;
  document.addEventListener('error', retryImage, true);
  let saved;
  try { saved = localStorage.getItem(preference); } catch {}
  const preferred = Object.hasOwn(labels, saved) ? saved : config?.default_mode;
  const initial = Object.hasOwn(labels, preferred) ? preferred : 'auto';
  const select = document.querySelector('#asset-source');
  // 首屏只等到第一次选源完成，手动选择无需等待后台竞速结束。
  await new Promise((resolve, reject) => {
    if (select) select.onchange = () => {
      const next = select.value;
      if (!bases.hf || !Object.hasOwn(labels, next)) return;
      try { localStorage.setItem(preference, next); } catch {}
      chooseSource(next).then(resolve, reject);
    };
    chooseSource(bases.hf ? initial : 'local').then(resolve, reject);
  });
}
