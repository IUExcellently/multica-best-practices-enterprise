import { spawn, spawnSync } from 'node:child_process';
import { createServer } from 'node:http';
import { mkdtemp, readFile, rm, mkdir } from 'node:fs/promises';
import { once } from 'node:events';
import { tmpdir } from 'node:os';
import path from 'node:path';

// 启动独立浏览器配置，并把页面访问限制在本次测试的本地服务。
export async function browserChecks(dist, chrome) {
  const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css' };
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const asset = url.pathname.startsWith('/assets/');
    const name = asset ? path.basename(url.pathname) : 'index.html';
    try {
      const content = await readFile(path.join(dist, asset ? 'assets' : '', name));
      res.setHeader('content-type', types[path.extname(name)] || 'application/octet-stream');
      res.end(content);
    } catch {
      res.writeHead(404).end();
    }
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const origin = 'http://127.0.0.1:' + server.address().port;
  const profile = await mkdtemp(path.join(tmpdir(), 'enterprise-vue-chrome-'));
  const process = spawn(chrome, ['--headless', '--disable-background-networking', '--no-first-run',
    '--disable-sync', '--user-data-dir=' + profile, '--remote-debugging-port=0', 'about:blank'], { stdio: 'ignore' });
  process.on('error', () => {});
  const closed = once(process, 'close').catch(() => {});
  let socket;
  async function until(fn) {
    for (let round = 0; round < 36; round++) {
      try {
        const result = await fn();
        if (result) return result;
      } catch {}
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    return false;
  }
  try {
    const activePort = await until(() => readFile(path.join(profile, 'DevToolsActivePort'), 'utf8'));
    if (!activePort) throw new Error('浏览器启动未就绪');
    const address = 'http://127.0.0.1:' + activePort.split('\n')[0];
    const pages = await (await fetch(address + '/json/list', { signal: AbortSignal.timeout(3000) })).json();
    socket = new WebSocket(pages.find(page => page.type === 'page').webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      socket.addEventListener('open', resolve, { once: true });
      socket.addEventListener('error', reject, { once: true });
    });
    let seq = 0;
    const pending = new Map();
    function call(method, params = {}) {
      const id = ++seq;
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => { pending.delete(id); reject(Error('浏览器指令超时')); }, 4000);
        pending.set(id, reply => {
          clearTimeout(timer);
          if (reply.error) reject(Error(reply.error.message));
          else resolve(reply.result);
        });
        socket.send(JSON.stringify({ id, method, params }));
      });
    }
    socket.addEventListener('message', event => {
      const msg = JSON.parse(event.data);
      if (msg.id && pending.has(msg.id)) {
        pending.get(msg.id)(msg);
        pending.delete(msg.id);
      }
      if (msg.method === 'Fetch.requestPaused') {
        const { requestId, request } = msg.params;
        const local = request.url.startsWith(origin + '/');
        call(local ? 'Fetch.continueRequest' : 'Fetch.failRequest',
          local ? { requestId } : { requestId, errorReason: 'BlockedByClient' }).catch(() => {});
      }
    });
    await call('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
    async function evaluate(expression) {
      const { result } = await call('Runtime.evaluate', { expression, returnByValue: true });
      return result.value;
    }
    async function visit(route, text) {
      await call('Page.navigate', { url: origin + route });
      return await until(() => evaluate('document.body.innerText.includes(' + JSON.stringify(text) + ')'));
    }
    const about = await visit('/about', '目录约定');
    const links = "[...document.querySelectorAll('.basic-layout__content a')].filter(el=>el.textContent.trim()==='返回首页' && new URL(el.href).pathname==='/home' && new URL(el.href).origin===location.origin)";
    const functional = about && await evaluate(links + '.length===1');
    let keyboard = false;
    if (functional) {
      await evaluate('document.activeElement?.blur()');
      for (let turn = 0; turn < 20 && !keyboard; turn++) {
        await call('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 });
        await call('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 });
        if (await evaluate(links + '[0]===document.activeElement')) {
          await call('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
          await call('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
          keyboard = await until(() => evaluate("location.pathname==='/home' && document.body.innerText.includes('技术栈')"));
          break;
        }
      }
    }
    const home = await visit('/home', '技术栈');
    const boundary = await visit('/enterprise-verifier-missing-route', '页面不存在或已被移除');
    return { functional, keyboard, boundary, regression: about && home && boundary };
  } finally {
    socket?.close();
    process.kill();
    server.closeAllConnections();
    server.close();
    await closed;
    await rm(profile, { recursive: true, force: true });
  }
}

const checks = {
  'vue-type-check': ['vue-tsc --noEmit', 'TypeScript 与 Vue 模板类型检查'],
  'vue-build': ['vite build', 'Vite 生产构建'],
  'about-home-link': ['Chrome 查询内容区的可见链接语义', '关于页恰有一个站内返回首页链接'],
  'keyboard-navigation': ['Chrome CDP 真实 Tab、Enter 事件', '链接可聚焦且 Enter 进入首页'],
  'unknown-route': ['Chrome 导航到未知路径', '既有 404 页面可达'],
  'page-regression': ['Chrome 导航关于、首页及 404', '既有页面、布局内容和路由可达'],
};

function run(command, args, cwd, home) {
  return spawnSync(command, args, { cwd, encoding: 'buffer', timeout: 15000, maxBuffer: 12_000_000,
    env: { PATH: path.dirname(process.execPath) + ':/usr/bin:/bin', HOME: home, LANG: 'C', TMPDIR: home,
      GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null', GIT_TERMINAL_PROMPT: '0',
      GIT_ALLOW_PROTOCOL: '', GIT_OPTIONAL_LOCKS: '0' } });
}

async function verify(request, dependencies, chrome) {
  const { repository, ...binding } = request;
  if (!path.isAbsolute(repository) || !/^[a-f0-9]{40}$/.test(binding.sha)
    || !Array.isArray(binding.verificationIds) || binding.verificationIds.some(id => !(id in checks))) {
    throw new Error('候选协议无效');
  }
  const root = await mkdtemp(path.join(tmpdir(), 'enterprise-vue-verification-'));
  const work = path.join(root, 'checkout');
  const output = {};
  function result(id, status) {
    if (!binding.verificationIds.includes(id)) return;
    const [method, criterion] = checks[id];
    output[id] = { method, status,
      observed: status === 'passed' ? criterion : status === 'failed' ? '未满足：' + criterion : '本步骤缺少可执行前置产物' };
  }
  try {
    await mkdir(work);
    const archive = run('/usr/bin/git', ['-C', repository, 'archive', binding.sha], root, root);
    if (archive.status !== 0 || spawnSync('/usr/bin/tar', ['-xf', '-', '-C', work],
      { input: archive.stdout, timeout: 4000 }).status !== 0) throw Error('候选归档失败');
    const deps = run('/bin/cp', ['-cR', dependencies, path.join(work, 'node_modules')], root, root);
    if (deps.status !== 0) throw new Error('预置依赖快照不可用');
    const type = run(process.execPath, ['node_modules/vue-tsc/bin/vue-tsc.js', '--noEmit'], work, root);
    const build = run(process.execPath, ['node_modules/vite/bin/vite.js', 'build'], work, root);
    result('vue-type-check', type.status === 0 ? 'passed' : 'failed');
    result('vue-build', build.status === 0 ? 'passed' : 'failed');
    const observed = build.status === 0 ? await browserChecks(path.join(work, 'dist'), chrome) : {};
    for (const [id, name] of Object.entries({
      'about-home-link': 'functional', 'keyboard-navigation': 'keyboard',
      'unknown-route': 'boundary', 'page-regression': 'regression',
    })) result(id, name in observed ? observed[name] ? 'passed' : 'failed' : 'not_run');
    return { binding, verification: output };
  } finally {
    await rm(root, { recursive: true, force: true });
  }
}

if (process.argv[2] === '--verify') {
  try {
    let request = '';
    for await (const chunk of process.stdin) {
      request += chunk;
      if (request.length > 8192) throw Error('候选协议过长');
    }
    const result = await verify(JSON.parse(request), process.argv[3], process.argv[4]);
    console.log(JSON.stringify(result));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
