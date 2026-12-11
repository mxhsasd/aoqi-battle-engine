/* 奥奇传说战斗工作台 · 前端逻辑（无框架，原生 DOM） */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const S = {
  overview: null,
  replays: [],
  pets: [],
  loadedPetPath: null,
  // Tab1
  upload: null,
  compare: null,
  // Tab2
  lineup0: {},   // "x,y" -> name
  lineup1: {},
  selSlot: null, // {grid:'s0', x, y}
  // Tab3
  solveEnemy: {}, // "x,y" -> name
  pool: new Set(),
  jobId: null,
  timer: null,
};

const slotKey = (x, y) => `${x},${y}`;
const nameOf = (n) => n || '';

function toast(msg, isErr) {
  const el = $('#toast');
  el.textContent = msg;
  el.className = 'toast on' + (isErr ? ' err' : '');
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.className = 'toast'; }, isErr ? 5200 : 2600);
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  let data = null;
  try { data = await res.json(); } catch (e) { data = { ok: false, error: '响应不是 JSON' }; }
  if (!res.ok || data.ok === false) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

const post = (path, body) => api(path, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body || {}),
});

const num = (v) => (typeof v === 'number' ? v.toLocaleString('zh-CN') : (v == null ? '-' : v));

/* ------------------------------------------------ 九宫格渲染 */
function renderGrid(container, lineup, opts) {
  const { grid = 's0', clickable = true, extra = null } = opts || {};
  container.innerHTML = '';
  for (let y = 0; y < 3; y++) {
    for (let x = 0; x < 3; x++) {
      const key = slotKey(x, y);
      const name = lineup[key];
      const cell = document.createElement('div');
      cell.className = 'cell' + (name ? ' filled' : '');
      cell.dataset.x = x; cell.dataset.y = y; cell.dataset.grid = grid;
      if (S.selSlot && S.selSlot.grid === grid && S.selSlot.x === x && S.selSlot.y === y) {
        cell.classList.add('sel');
      }
      if (name) {
        const extraInfo = extra ? extra[key] : null;
        cell.innerHTML = `<b>${escapeHtml(name)}</b>` +
          (extraInfo ? `<small>${escapeHtml(extraInfo)}</small>` : `<small>(${x},${y})</small>`);
      } else {
        cell.innerHTML = `<small>(${x},${y})</small>`;
      }
      if (clickable) {
        cell.addEventListener('click', () => {
          if (S.selSlot && S.selSlot.grid === grid && S.selSlot.x === x && S.selSlot.y === y && lineup[key]) {
            delete lineup[key];       // 再点一次已填充格 = 移除
            S.selSlot = null;
            refreshLineupGrids();
            return;
          }
          S.selSlot = { grid, x, y };
          if (lineup === S.solveEnemy) renderSolveEnemy();
          else refreshLineupGrids();
        });
        cell.addEventListener('dragover', (ev) => { ev.preventDefault(); cell.classList.add('drag'); });
        cell.addEventListener('dragleave', () => cell.classList.remove('drag'));
        cell.addEventListener('drop', (ev) => {
          ev.preventDefault(); cell.classList.remove('drag');
          const name = ev.dataTransfer.getData('text/plain');
          if (!name) return;
          if (lineup === S.solveEnemy) { S.solveEnemy[key] = name; renderSolveEnemy(); }
          else { lineup[key] = name; refreshLineupGrids(); }
        });
      }
      container.appendChild(cell);
    }
  }
}

function escapeHtml(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

function lineupToArray(lineup) {
  return Object.entries(lineup).map(([key, name]) => {
    const [x, y] = key.split(',').map(Number);
    return { name, x, y };
  });
}

/* ------------------------------------------------ Tab 切换 */
$$('nav button').forEach((btn) => {
  btn.addEventListener('click', () => {
    $$('nav button').forEach((b) => b.classList.remove('on'));
    btn.classList.add('on');
    $$('.tab').forEach((t) => t.classList.remove('on'));
    $('#tab-' + btn.dataset.tab).classList.add('on');
    if (btn.dataset.tab === 'solve' && !$('#pool-chips').children.length) loadPoolChips();
  });
});

/* ------------------------------------------------ 初始化 */
async function init() {
  try {
    S.overview = await api('/api/overview');
    $('#meta').textContent =
      `精灵库 ${S.overview.pet_count} · 战报 ${S.overview.replay_count} 个`;
    fillSelect($('#pet-attr'), [['', '全部属性'], ...S.overview.attrs.map((a) => [a, a])]);
    if ($('#solve-vseeds')) $('#solve-vseeds').max = 30;
    await Promise.all([loadReplays(), loadPets('', '')]);
    renderGrid($('#g0'), {}, { clickable: false });
    renderGrid($('#g1'), {}, { clickable: false });
    renderGrid($('#s0'), S.lineup0, { grid: 's0' });
    renderGrid($('#s1'), S.lineup1, { grid: 's1' });
    loadDefaultEnemy();
  } catch (e) {
    toast('初始化失败：' + e.message, true);
  }
}

function fillSelect(sel, pairs, keepValue) {
  const prev = sel.value;
  sel.innerHTML = pairs.map(([v, t]) =>
    `<option value="${escapeHtml(v)}">${escapeHtml(t)}</option>`).join('');
  if (keepValue && pairs.some(([v]) => v === prev)) sel.value = prev;
}

async function loadReplays() {
  const data = await api('/api/replays');
  S.replays = data.replays || [];
  const opts = S.replays.map((r, i) => [String(i), `${r.name}（${r.report_count} 场） · ${r.dir}`]);
  fillSelect($('#rep-select'), opts);
  fillSelect($('#imp-replay'), opts, true);
  fillSelect($('#solve-replay'), opts, true);
  if (S.replays.length) updateIndexOptions();
}

function updateIndexOptions() {
  const idx = Number($('#rep-select').value || 0);
  const rep = S.replays[idx];
  const n = rep ? Math.max(1, rep.report_count) : 1;
  const cur = $('#rep-index').value;
  fillSelect($('#rep-index'), Array.from({ length: n }, (_, i) => [String(i), `#${i}`]), true);
  if (cur && Number(cur) < n) $('#rep-index').value = cur;
}

function currentReplayPath() {
  const idx = Number($('#rep-select').value || 0);
  const rep = S.replays[idx];
  if (!rep) return null;
  return { path: rep.path, index: Number($('#rep-index').value || 0) };
}

/* ------------------------------------------------ Tab1 对比 */
$('#rep-select').addEventListener('change', updateIndexOptions);
$('#btn-reload').addEventListener('click', async () => {
  try { await loadReplays(); toast(`已重新扫描：${S.replays.length} 个战报`); }
  catch (e) { toast(e.message, true); }
});

$('#btn-compare').addEventListener('click', async () => {
  const cur = currentReplayPath();
  if (!cur) return toast('请先选择战报', true);
  const seed = $('#rep-seed').value ? Number($('#rep-seed').value) : 42;
  try {
    const trial = $('#trial-mode').checked ? 'true' : 'false';
    const data = await api(`/api/compare?path=${encodeURIComponent(cur.path)}&report_index=${cur.index}&seed=${seed}&trial=${trial}`);
    renderCompare(data);
  } catch (e) { toast('对比失败：' + e.message, true); }
});

function renderCompare(data) {
  S.compare = data;
  const g0 = {}, g1 = {};
  data.team0.forEach((u) => { g0[slotKey(u.x, u.y)] = `${u.name}`; });
  data.team1.forEach((u) => { g1[slotKey(u.x, u.y)] = `${u.name}`; });
  const extra0 = {}, extra1 = {};
  data.team0.forEach((u) => {
    extra0[slotKey(u.x, u.y)] = `r${u.race_id} · HP ${num(u.hp_max)} · 气${u.vigour}`;
  });
  data.team1.forEach((u) => {
    extra1[slotKey(u.x, u.y)] = `r${u.race_id} · HP ${num(u.hp_max)} · 气${u.vigour}`;
  });
  renderGrid($('#g0'), g0, { clickable: false, extra: extra0 });
  renderGrid($('#g1'), g1, { clickable: false, extra: extra1 });

  const wm = data.winner_matches
    ? '<span class="pill ok">胜负一致</span>' : '<span class="pill bad">胜负不一致</span>';
  const fd = data.first_divergence;
  const fdt = fd
    ? `<span class="pill bad">首个分叉 @行动 ${fd.action} · ${escapeHtml(fd.field)} · 官方 ${num(fd.official)} vs 引擎 ${num(fd.engine)}</span>`
    : '<span class="pill ok">无分叉</span>';
  $('#rep-summary').innerHTML = `
    <span class="k">文件</span><span>${escapeHtml(data.path)} · #${data.report_index} · seed ${data.seed}</span>
    <span class="k">面板</span><span>${data.trial ? '官方试用' : '普通满配'}</span>
    <span class="k">场景</span><span>${escapeHtml(data.scene || '-')}</span>
    <span class="k">官方胜方</span><span>team${data.official_winner}</span>
    <span class="k">引擎胜方</span><span>team${data.engine_winner}</span>
    <span class="k">结论</span><span>${wm} ${fdt}</span>
    <span class="k">行动数</span><span>官方 ${data.action_count.official} · 引擎 ${data.action_count.engine}</span>
    <span class="k">缺面板</span><span>${(data.missing_stats || []).length} 只</span>`;

  const tb = $('#timeline tbody');
  tb.innerHTML = '';
  let reachedDiv = false;
  data.timeline.forEach((row) => {
    if (row.divergent) reachedDiv = true;
    const tr = document.createElement('tr');
    if (reachedDiv) tr.className = 'div';
    const br = (t) => {
      if (!t) return '<em class="k">—</em>';
      const tg = (t.targets || []).map((x) => {
        if (typeof x !== 'object') return escapeHtml(x);
        const bits = [];
        if (x.hp_damage) bits.push(`-${num(Math.abs(x.hp_damage))}`);
        if (x.crit) bits.push('暴');
        if (x.block) bits.push('格');
        return `${escapeHtml(x.key)}${bits.length ? `(${bits.join('/')})` : ''}`;
      }).join(', ');
      const who = Array.isArray(t.actor) ? t.actor.join(':') : '-';
      return `${escapeHtml(who)} si=${escapeHtml(t.skill_id)}<br><span class="k">${tg || '无目标'}</span>`;
    };
    tr.innerHTML = `<td>${row.index}</td><td>${br(row.official)}</td><td>${br(row.engine)}</td>
      <td>${row.divergent ? '<span class="pill bad">分叉</span>' : '<span class="pill dim">一致</span>'}</td>`;
    tb.appendChild(tr);
  });
  if (!data.timeline.length) {
    tb.innerHTML = '<tr><td colspan="4" class="k">无行动可比</td></tr>';
  }
  toast(`对比完成：${data.winner_matches ? '胜负一致' : '胜负不一致'}`);
}

/* 拖拽 / 上传战报 */
const dropEl = $('#drop');
dropEl.addEventListener('click', () => $('#file-input').click());
dropEl.addEventListener('dragover', (ev) => { ev.preventDefault(); dropEl.classList.add('hover'); });
dropEl.addEventListener('dragleave', () => dropEl.classList.remove('hover'));
dropEl.addEventListener('drop', async (ev) => {
  ev.preventDefault(); dropEl.classList.remove('hover');
  const f = ev.dataTransfer.files && ev.dataTransfer.files[0];
  if (f) await handleUpload(f);
});
$('#file-input').addEventListener('change', async (ev) => {
  const f = ev.target.files && ev.target.files[0];
  if (f) await handleUpload(f);
});

async function handleUpload(file) {
  try {
    const text = await file.text();
    const data = JSON.parse(text);
    S.upload = data;
    dropEl.textContent = `已上传：${file.name}（${(file.size / 1024).toFixed(1)} KB）— 点击可重新选择`;
    // 上传的 JSON 交给后端需要落盘；这里用本地解析展示基本信息
    const reports = Array.isArray(data.records) && data.records[0] && data.records[0].reports
      ? data.records.flatMap((r) => r.reports || []) : (data.reports || []);
    toast(`已解析上传文件：${reports.length} 场战报（后端对比需该文件位于战报目录）`);
  } catch (e) {
    toast('上传解析失败：' + e.message, true);
  }
}

/* ------------------------------------------------ Tab2 精灵库 */
async function loadPets(q, attr) {
  const qs = new URLSearchParams({ q: q || '', attr: attr || '', limit: '500' });
  const data = await api('/api/pets?' + qs.toString());
  S.pets = data.pets || [];
  renderPetList();
}

function renderPetList() {
  const list = $('#pet-list');
  list.innerHTML = '';
  S.pets.forEach((p) => {
    const el = document.createElement('div');
    el.className = 'petitem';
    el.draggable = true;
    el.title = `${p.name} · 攻击 ${num(p.atk)} · 生命 ${num(p.hp)}`;
    el.innerHTML = `<span>${escapeHtml(p.name)}</span>
      <span class="k">${escapeHtml(p.attr)} · r${p.race_id}</span>`;
    el.addEventListener('dragstart', (ev) => {
      ev.dataTransfer.setData('text/plain', p.name);
      ev.dataTransfer.effectAllowed = 'copy';
    });
    el.addEventListener('click', () => {
      if (!S.selSlot) return toast('先在九宫格里点选一个格子');
      if (S.selSlot.grid === 'solve-enemy') { S.solveEnemy[slotKey(S.selSlot.x, S.selSlot.y)] = p.name; renderSolveEnemy(); }
      else if (S.selSlot.grid === 's0') { S.lineup0[slotKey(S.selSlot.x, S.selSlot.y)] = p.name; refreshLineupGrids(); }
      else { S.lineup1[slotKey(S.selSlot.x, S.selSlot.y)] = p.name; refreshLineupGrids(); }
    });
    list.appendChild(el);
  });
  $('#pet-count').textContent = `命中 ${S.pets.length} 只（双击格子可清空该格）`;
}

let petTimer = null;
$('#pet-q').addEventListener('input', () => {
  clearTimeout(petTimer);
  petTimer = setTimeout(() => loadPets($('#pet-q').value, $('#pet-attr').value), 220);
});
$('#pet-attr').addEventListener('change', () => loadPets($('#pet-q').value, $('#pet-attr').value));

function refreshLineupGrids() {
  renderGrid($('#s0'), S.lineup0, { grid: 's0' });
  renderGrid($('#s1'), S.lineup1, { grid: 's1' });
}

$('#btn-clear0').addEventListener('click', () => { S.lineup0 = {}; refreshLineupGrids(); });
$('#btn-clear1').addEventListener('click', () => { S.lineup1 = {}; refreshLineupGrids(); });

async function loadDefaultEnemy() {
  if (!S.overview) return;
  S.lineup1 = {};
  (S.overview.default_enemy || []).forEach((u) => { S.lineup1[slotKey(u.x, u.y)] = u.name; });
  refreshLineupGrids();
}
$('#btn-def-enemy').addEventListener('click', loadDefaultEnemy);

$('#btn-imp-enemy').addEventListener('click', async () => {
  const cur = replayFromSelect('#imp-replay');
  if (!cur) return toast('请选择战报', true);
  try {
    const data = await api(`/api/replay?path=${encodeURIComponent(cur)}&report_index=0`);
    S.lineup1 = {};
    data.team1.forEach((u) => { S.lineup1[slotKey(u.x, u.y)] = u.name; });
    refreshLineupGrids();
    toast(`已导入敌方 ${data.team1.length} 只`);
  } catch (e) { toast('导入失败：' + e.message, true); }
});

function replayFromSelect(sel) {
  const idx = Number($(sel).value || 0);
  const rep = S.replays[idx];
  return rep ? rep.path : null;
}

$('#btn-sim').addEventListener('click', async () => {
  const lineup = lineupToArray(S.lineup0);
  if (!lineup.length) return toast('己方九宫格是空的', true);
  const btn = $('#btn-sim');
  btn.disabled = true; btn.textContent = '模拟中…';
  try {
    const data = await post('/api/simulate', {
      lineup,
      seeds: Number($('#sim-seeds').value),
      base_seed: Number($('#sim-seed').value || 42),
      enemy_lineup: lineupToArray(S.lineup1),
      trial: $('#trial-mode').checked,
    });
    renderSim(data);
  } catch (e) {
    toast('模拟失败：' + e.message, true);
  } finally {
    btn.disabled = false; btn.textContent = '开始模拟';
  }
});

function renderSim(data) {
  const wr = (data.win_rate * 100).toFixed(1);
  $('#sim-result').innerHTML = `
    <span class="k">局数</span><span>${data.games.length}（seed ${data.seeds[0]}..${data.seeds[data.seeds.length - 1]}）</span>
    <span class="k">胜率</span><span><b style="color:${data.win_rate >= 0.5 ? 'var(--ok)' : 'var(--bad)'}">${wr}%</b>（${data.wins}胜 ${data.losses}负）</span>
    <span class="k">平均回合</span><span>${data.avg_rounds}</span>
    <span class="k">敌方来源</span><span>${data.enemy_source === 'lineup' ? '九宫格' : data.enemy_source === 'replay' ? '战报' : '官方满配'}</span>
    <span class="k">面板</span><span>${data.trial ? '官方试用' : '普通满配'}</span>
    <span class="k">分布</span><span>${data.games.map((g) => `${g.winner === 0 ? '胜' : g.winner === 1 ? '负' : '平'}(R${g.rounds})`).join(' ')}</span>`;
  const tb = $('#simlog tbody');
  tb.innerHTML = '';
  const log = (data.detail && data.detail.log) || [];
  if (!log.length) { tb.innerHTML = '<tr><td colspan="5" class="k">详情局无日志</td></tr>'; return; }
  log.forEach((st) => {
    const tr = document.createElement('tr');
    const hits = (st.hits || []).map((h) => {
      const bits = [`${escapeHtml(h.target_name)} -${num(h.to_hp)}`];
      if (h.crit) bits.push('暴击');
      if (h.block) bits.push('格挡');
      if (h.dodged) bits.push('闪避');
      if (h.immune) bits.push('免伤');
      return bits.join(' ');
    }).join('；') || '—';
    tr.innerHTML = `<td>${st.big_round}</td><td>${st.team_id === 0 ? '己' : '敌'}</td>
      <td>${escapeHtml(st.actor_name)}</td>
      <td>${st.is_super ? '超杀' : '普攻'} ${escapeHtml(st.skill_id)}</td><td>${hits}</td>`;
    tb.appendChild(tr);
  });
  toast(`模拟完成：胜率 ${wr}%（${data.games.length} 局）`);
}

/* ------------------------------------------------ Tab3 破阵 */
function renderSolveEnemy() {
  renderGrid($('#solve-enemy'), S.solveEnemy, { grid: 'solve-enemy' });
}

$('#btn-solve-from-sim').addEventListener('click', () => {
  if (!Object.keys(S.lineup1).length) return toast('Tab2 的敌方九宫格是空的', true);
  S.solveEnemy = { ...S.lineup1 };
  renderSolveEnemy();
  toast('已沿用 Tab2 敌方九宫格');
});
$('#btn-solve-def').addEventListener('click', () => {
  S.solveEnemy = {};
  (S.overview.default_enemy || []).forEach((u) => { S.solveEnemy[slotKey(u.x, u.y)] = u.name; });
  renderSolveEnemy();
});
$('#btn-solve-imp').addEventListener('click', async () => {
  const cur = replayFromSelect('#solve-replay');
  if (!cur) return toast('请选择战报', true);
  try {
    const data = await api(`/api/replay?path=${encodeURIComponent(cur)}&report_index=0`);
    S.solveEnemy = {};
    data.team1.forEach((u) => { S.solveEnemy[slotKey(u.x, u.y)] = u.name; });
    renderSolveEnemy();
    toast(`已导入敌方 ${data.team1.length} 只`);
  } catch (e) { toast('导入失败：' + e.message, true); }
});

async function loadPoolChips() {
  try {
    const data = await api('/api/pool');
    const chips = $('#pool-chips');
    chips.innerHTML = '';
    (data.pool || []).forEach((name) => {
      const el = document.createElement('span');
      el.className = 'chip';
      el.textContent = name;
      el.addEventListener('click', () => {
        if (S.pool.has(name)) { S.pool.delete(name); el.classList.remove('on'); }
        else { S.pool.add(name); el.classList.add('on'); }
      });
      chips.appendChild(el);
    });
  } catch (e) { toast('加载精灵池失败：' + e.message, true); }
}

$('#btn-solve').addEventListener('click', async () => {
  if (!Object.keys(S.solveEnemy).length) return toast('请先设置目标敌阵', true);
  const body = {
    enemy_lineup: lineupToArray(S.solveEnemy),
    pool: Array.from(S.pool),
    exclude: ($('#solve-exclude').value || '').split(',').map((s) => s.trim()).filter(Boolean),
    iterations: Number($('#solve-iters').value || 40),
    time_limit: Number($('#solve-time').value || 60),
    search_seeds: Number($('#solve-sseeds').value || 2),
    verify_seeds: Number($('#solve-vseeds').value || 5),
    trial: $('#trial-mode').checked,
  };
  try {
    const data = await post('/api/solve', body);
    S.jobId = data.job_id;
    $('#cands').innerHTML = '';
    $('#job-status').innerHTML = `<span class="k">作业</span><span>${data.job_id}</span>
      <span class="k">状态</span><span>排队中…</span>`;
    pollJob();
    toast('已启动作业 ' + data.job_id);
  } catch (e) { toast('启动失败：' + e.message, true); }
});

$('#btn-cancel').addEventListener('click', async () => {
  if (!S.jobId) return;
  try { await post('/api/solve/cancel', { job_id: S.jobId }); toast('已请求取消'); }
  catch (e) { toast(e.message, true); }
});

function pollJob() {
  clearInterval(S.timer);
  if (!S.jobId) return;
  const tick = async () => {
    try {
      const st = await api(`/api/solve?job_id=${encodeURIComponent(S.jobId)}`);
      renderJob(st);
      if (['done', 'error', 'cancelled'].includes(st.status)) clearInterval(S.timer);
    } catch (e) {
      clearInterval(S.timer);
      toast('查询失败：' + e.message, true);
    }
  };
  tick();
  S.timer = setInterval(tick, 700);
}

function renderJob(st) {
  $('#job-status').innerHTML = `
    <span class="k">作业</span><span>${escapeHtml(st.job_id)}</span>
    <span class="k">状态</span><span>${escapeHtml(st.status)}${st.error ? ' · ' + escapeHtml(st.error) : ''}</span>
    <span class="k">面板</span><span>${st.trial ? '官方试用' : '普通满配'}</span>
    <span class="k">已评估</span><span>${st.evaluated}</span>
    <span class="k">耗时</span><span>${st.elapsed}s</span>`;
  $('#job-bar').style.width = `${Math.round((st.progress || 0) * 100)}%`;
  const box = $('#cands');
  box.innerHTML = '';
  (st.top || []).forEach((c, i) => {
    const wr = c.verify_win_rate != null ? c.verify_win_rate : c.search_win_rate;
    const div = document.createElement('div');
    div.className = 'cand';
    div.innerHTML = `<h3><span>#${i + 1} 验证胜率 ${(wr * 100).toFixed(0)}%</span>
      <span class="k">搜索 ${((c.search_win_rate || 0) * 100).toFixed(0)}% · 敌方残留 ${num(c.enemy_hp_left)}</span></h3>
      <div class="cand-body">
        <div class="mini"></div>
        <div class="cand-actions">
          <button class="ghost btn-fill">填入摆阵模拟复核</button>
          <button class="ghost btn-copy">复制阵型文本</button>
        </div>
      </div>`;
    const mini = $('.mini', div);
    const map = {};
    (c.lineup || []).forEach((u) => { map[slotKey(u.x, u.y)] = u.name; });
    for (let y = 0; y < 3; y++) for (let x = 0; x < 3; x++) {
      const cell = document.createElement('div');
      const nm = map[slotKey(x, y)] || '';
      cell.textContent = nm;
      if (nm) cell.className = 'on';
      mini.appendChild(cell);
    }
    $('.btn-fill', div).addEventListener('click', () => {
      S.lineup0 = {};
      (c.lineup || []).forEach((u) => { S.lineup0[slotKey(u.x, u.y)] = u.name; });
      refreshLineupGrids();
      $$('nav button').forEach((b) => b.classList.toggle('on', b.dataset.tab === 'sim'));
      $$('.tab').forEach((t) => t.classList.toggle('on', t.id === 'tab-sim'));
      toast('已填入 Tab2 己方九宫格，点「开始模拟」复核');
    });
    $('.btn-copy', div).addEventListener('click', async () => {
      const lines = (c.lineup || [])
        .slice()
        .sort((a, b) => a.y - b.y || a.x - b.x)
        .map((u) => `(${u.x},${u.y}) ${u.name}`);
      const txt = `#${i + 1} 胜率 ${(wr * 100).toFixed(0)}%\n` + lines.join('\n');
      try {
        await navigator.clipboard.writeText(txt);
        toast('已复制阵型文本到剪贴板');
      } catch {
        toast('剪贴板不可用，请手动查看坐标', true);
      }
    });
    box.appendChild(div);
  });
}

/* 键盘：Esc 取消当前格选中 */
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') { S.selSlot = null; refreshLineupGrids(); renderSolveEnemy(); }
});

init();
