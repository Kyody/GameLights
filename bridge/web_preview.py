"""Zero-dependency tabbed dashboard, setup wizard & updater UI."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Game Light Sync</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    min-height: 100vh;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #0d0f14;
    color: #e8ecf2;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 20px;
  }
  .glow-bg {
    position: fixed;
    inset: 0;
    pointer-events: none;
    background: radial-gradient(circle at 50% 20%, var(--glow, rgba(90,110,140,0.28)), transparent 58%);
    transition: background 0.14s linear;
  }
  .card {
    position: relative;
    z-index: 1;
    width: 100%;
    max-width: 860px;
    background: rgba(18, 22, 30, 0.84);
    backdrop-filter: blur(18px);
    border: 1px solid rgba(255,255,255,0.1);
    border-radius: 20px;
    padding: 22px 24px;
    box-shadow: 0 24px 64px rgba(0,0,0,0.55);
  }
  .header { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
  .header h1 { margin: 0; font-size: 20px; font-weight: 700; letter-spacing: -0.02em; }
  .version { font-size: 12px; color: #94a3b8; }
  .tabs { display: flex; gap: 6px; background: rgba(255,255,255,0.05); padding: 4px; border-radius: 12px; margin-bottom: 18px; }
  .tab {
    flex: 1; border: none; background: transparent; color: #94a3b8;
    padding: 8px 12px; border-radius: 9px; font-size: 13px; font-weight: 600; cursor: pointer;
  }
  .tab.active { background: rgba(255,255,255,0.12); color: #fff; }
  .panel { display: none; }
  .panel.active { display: block; }
  .top { display: flex; align-items: center; gap: 20px; margin-bottom: 16px; flex-wrap: wrap; }
  .bulb {
    width: 96px; height: 96px; border-radius: 50%;
    background: var(--bulb, #5a6e8c);
    box-shadow: 0 0 38px var(--bulb, #5a6e8c), 0 0 96px var(--glow, rgba(90,110,140,0.4)), inset 0 0 20px rgba(255,255,255,0.35);
    border: 2px solid rgba(255,255,255,0.25);
    transition: all 0.10s linear; flex-shrink: 0;
  }
  .bulb.muted { opacity: 0.3; filter: grayscale(1); box-shadow: none; }
  .meta { flex: 1; min-width: 240px; }
  .reason { font-size: 19px; color: #fff; font-weight: 600; margin-bottom: 6px; }
  .sub { font-size: 13px; color: #a7b1c2; display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px;
    background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.1);
    border-radius: 999px; padding: 4px 10px; font-size: 12px;
  }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: #4ade80; display: inline-block; }
  .dot.sim { background: #fbbf24; }
  .dot.idle { background: #64748b; }
  .controls, .box {
    background: rgba(255,255,255,0.04);
    border: 1px solid rgba(255,255,255,0.09);
    border-radius: 12px; padding: 13px 14px; margin-bottom: 14px;
  }
  .controls { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; }
  .controls label { font-size: 13px; color: #cbd5e1; display: flex; align-items: center; gap: 10px; }
  input[type=range] { accent-color: #60a5fa; width: 145px; cursor: pointer; }
  input[type=text], input[type=number] {
    background: rgba(0,0,0,0.35); color: #fff; border: 1px solid rgba(255,255,255,0.15);
    border-radius: 8px; padding: 7px 10px; font-size: 13px;
  }
  .section-title { font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: #8c97aa; margin: 14px 0 8px; }
  .adapters { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px; }
  .adapter-card { background: rgba(255,255,255,0.045); border: 1px solid rgba(255,255,255,0.1); border-radius: 12px; padding: 11px 13px; font-size: 12px; }
  .adapter-card.winner { border-color: rgba(74, 222, 128, 0.55); background: rgba(74, 222, 128, 0.07); }
  .adapter-head { display: flex; justify-content: space-between; align-items: center; font-size: 13px; font-weight: 600; margin-bottom: 4px; }
  .row { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid rgba(255,255,255,0.06); font-size: 13px; flex-wrap: wrap; }
  .row:last-child { border-bottom: none; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(136px, 1fr)); gap: 8px; }
  button {
    background: rgba(255,255,255,0.07); color: #eef2f7; border: 1px solid rgba(255,255,255,0.12);
    border-radius: 9px; padding: 8px 11px; font-size: 13px; cursor: pointer; transition: background 0.12s, transform 0.08s;
  }
  button:hover { background: rgba(255,255,255,0.15); }
  button:active { transform: scale(0.97); }
  button.primary { background: rgba(59,130,246,0.28); border-color: rgba(96,165,250,0.55); }
  button.primary:hover { background: rgba(59,130,246,0.42); }
  button.active-toggle { border-color: rgba(251,191,36,0.6); background: rgba(251,191,36,0.18); color: #fde68a; }
  .danger { border-color: rgba(255,70,70,0.45); background: rgba(255,40,40,0.12); }
  .danger:hover { background: rgba(255,40,40,0.24); }
  .banner {
    background: rgba(59,130,246,0.16); border: 1px solid rgba(96,165,250,0.45);
    border-radius: 12px; padding: 10px 14px; margin-bottom: 14px;
    display: none; justify-content: space-between; align-items: center; gap: 10px; font-size: 13px;
  }
  .banner.show { display: flex; }
  .hint { font-size: 12px; color: #94a3b8; line-height: 1.45; }
  .msg { font-size: 12px; color: #86efac; margin-top: 8px; min-height: 16px; }
  .msg.err { color: #fca5a5; }
  .footer { margin-top: 16px; font-size: 12px; color: #7e899c; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; align-items: center; }
</style>
</head>
<body>
<div class="glow-bg" id="bg"></div>
<div class="card">
  <div class="header">
    <div>
      <h1>Game Light Sync</h1>
      <div class="version" id="versionLine">v1.0.0</div>
    </div>
    <span class="pill"><span class="dot" id="modeDot"></span><span id="modeText">Connecting…</span></span>
  </div>

  <div class="banner" id="updateBanner">
    <span id="updateBannerText">Update available!</span>
    <button class="primary" onclick="downloadUpdate()">Download Update</button>
  </div>

  <div class="tabs">
    <button class="tab active" onclick="showTab('live', this)">Live</button>
    <button class="tab" onclick="showTab('setup', this)">Lights &amp; Setup</button>
    <button class="tab" onclick="showTab('settings', this)">Settings &amp; Updates</button>
  </div>

  <!-- TAB 1: LIVE -->
  <div class="panel active" id="tab-live">
    <div class="top">
      <div class="bulb" id="bulb"></div>
      <div class="meta">
        <div class="reason" id="reason">Waiting for game…</div>
        <div class="sub">
          <span id="hex">#------</span>
          <span id="bri">--%</span>
          <span id="state">state: -</span>
          <span id="prio">P0</span>
        </div>
        <div class="sub" style="margin-top:8px">
          <span class="pill" id="adapterPill">Active: none</span>
        </div>
      </div>
    </div>

    <div class="controls">
      <button id="muteBtn" onclick="toggleMute()">Mute Output</button>
      <label>
        Brightness Cap
        <input id="briSlider" type="range" min="10" max="100" value="100" oninput="setBrightness(this.value)" />
        <span id="briCapVal">100%</span>
      </label>
      <button onclick="resetPin()" style="margin-left:auto;font-size:12px;padding:6px 10px">Adapter: Auto</button>
    </div>

    <div class="section-title">Adapters</div>
    <div class="adapters" id="adapters"></div>

    <div id="scenarioContainer"></div>

    <div class="footer">
      <span id="details">Waiting for telemetry…</span>
      <button onclick="resetLive()" style="padding:5px 10px;font-size:12px">Reset to Live</button>
    </div>
  </div>

  <!-- TAB 2: LIGHTS & SETUP -->
  <div class="panel" id="tab-setup">
    <div class="box">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px">
        <strong>Govee Lights</strong>
        <button class="primary" onclick="scanGovee()">Scan</button>
      </div>
      <div class="hint">Enable <b>LAN Control</b> in the Govee Home app, then scan.</div>
      <div id="goveeScanResults" style="margin-top:10px"></div>
      <div id="goveeSavedList" style="margin-top:10px"></div>
      <div class="msg" id="goveeMsg"></div>
    </div>

    <div class="box">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
        <strong>Feit Electric</strong>
        <button class="primary" onclick="toggleFeitForm()">Add Bulb</button>
      </div>
      <div id="feitForm" style="display:none;margin-top:10px;gap:8px;flex-wrap:wrap">
        <input type="text" id="feitName" placeholder="Name (e.g. Bedroom)" style="width:140px" />
        <input type="text" id="feitIp" placeholder="IP (or Auto)" style="width:120px" />
        <input type="text" id="feitId" placeholder="Device ID" style="width:170px" />
        <input type="text" id="feitKey" placeholder="Local Key" style="width:170px" />
        <input type="number" id="feitVer" value="3.3" step="0.1" style="width:68px" />
        <button class="primary" onclick="saveFeitBulb()">Save</button>
      </div>
      <div id="feitList" style="margin-top:8px"></div>
      <div class="msg" id="feitMsg"></div>
    </div>

    <div class="box">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
        <div>
          <strong>7 Days to Die Mod</strong>
          <div class="hint" id="modStatusText">Checking…</div>
        </div>
        <button class="primary" id="modInstallBtn" onclick="installMod()">Install</button>
      </div>
      <div class="msg" id="modMsg"></div>
    </div>
  </div>

  <!-- TAB 3: SETTINGS & UPDATES -->
  <div class="panel" id="tab-settings">
    <div class="box">
      <div class="row">
        <strong>Start with Windows</strong>
        <button id="autostartBtn" onclick="toggleAutostart()">Off</button>
      </div>
      <div class="row">
        <strong>Updates</strong>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <input type="text" id="repoInput" placeholder="owner/repo" style="width:190px" />
          <button onclick="saveRepo()">Save</button>
          <button class="primary" onclick="checkUpdates()">Check</button>
        </div>
      </div>
      <div class="msg" id="updateMsg"></div>
    </div>

    <div class="box">
      <strong style="display:block;margin-bottom:8px">Game Adapters</strong>
      <div id="settingsAdapters"></div>
      <div class="msg" id="settingsMsg"></div>
    </div>

    <div class="box">
      <strong style="display:block;margin-bottom:8px">Event Toggles</strong>
      <div class="grid" id="eventToggles"></div>
    </div>
  </div>
</div>

<script>
let currentMuted = false;
let currentAutostart = false;
let latestUpdate = null;
let scenarioRenderedFor = '';
let briDebounce = null;
let lastStatus = null;

function showTab(name, btn) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  btn.classList.add('active');
  document.getElementById('tab-' + name).classList.add('active');
}

async function postJson(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  return res.json();
}

function setMsg(id, text, isErr=false) {
  const el = document.getElementById(id);
  el.textContent = text || '';
  el.className = isErr ? 'msg err' : 'msg';
}

async function sim(adapterId, payload) {
  await postJson('/api/simulate', Object.assign({ _adapter: adapterId }, payload));
}
async function resetLive() { await postJson('/api/simulate', { in_game: false }); }

async function toggleMute() {
  currentMuted = !currentMuted;
  await postJson('/api/control', { muted: currentMuted });
  renderMute();
}
function renderMute() {
  const btn = document.getElementById('muteBtn');
  btn.textContent = currentMuted ? 'Unmute Output' : 'Mute Output';
  btn.className = currentMuted ? 'active-toggle' : '';
  document.getElementById('bulb').classList.toggle('muted', currentMuted);
}
function setBrightness(val) {
  document.getElementById('briCapVal').textContent = `${val}%`;
  clearTimeout(briDebounce);
  briDebounce = setTimeout(() => {
    postJson('/api/control', { brightness_scale: Number(val) / 100 });
  }, 60);
}
async function pinAdapter(gameId) { await postJson('/api/control', { pin_adapter: gameId }); }
async function resetPin() { await postJson('/api/control', { pin_adapter: null }); }

async function scanGovee() {
  setMsg('goveeMsg', 'Scanning local Wi-Fi for Govee LAN lights…');
  const res = await postJson('/api/setup/scan_govee', { timeout_s: 2.5 });
  const root = document.getElementById('goveeScanResults');
  root.innerHTML = '';
  const devs = res.devices || [];
  if (!devs.length) {
    setMsg('goveeMsg', 'No Govee LAN lights answered. Make sure LAN Control is ON in the Govee Home app and you are on the same Wi-Fi.', true);
    return;
  }
  setMsg('goveeMsg', `Found ${devs.length} Govee light(s)! Click Add to connect.`);
  for (const d of devs) {
    const row = document.createElement('div');
    row.className = 'row';
    row.innerHTML = `<span><b>${d.name}</b> • ${d.ip}</span>`;
    const btn = document.createElement('button');
    btn.className = 'primary';
    btn.textContent = 'Add Light';
    btn.onclick = async () => {
      await postJson('/api/setup/govee_save', { action: 'upsert', device: d });
      setMsg('goveeMsg', `Added ${d.name} (${d.ip})!`);
      poll();
    };
    row.appendChild(btn);
    root.appendChild(row);
  }
}

async function removeGovee(devId) {
  await postJson('/api/setup/govee_save', { action: 'remove', device_id: devId });
  setMsg('goveeMsg', 'Removed Govee light.');
  poll();
}

async function toggleGovee(devId, enabled) {
  await postJson('/api/setup/govee_save', { action: 'toggle', device_id: devId, enabled });
  poll();
}

async function installMod() {
  setMsg('modMsg', 'Installing 7D2D mod…');
  const res = await postJson('/api/setup/install_mod', {});
  if (res.ok) {
    setMsg('modMsg', `Installed to ${res.installed_to}`);
  } else {
    setMsg('modMsg', res.error || 'Install failed.', true);
  }
  poll();
}

async function toggleAutostart() {
  const next = !currentAutostart;
  const res = await postJson('/api/settings/save', { autostart: next });
  if (res.ok) {
    currentAutostart = next;
    renderAutostart();
    setMsg('settingsMsg', next ? 'Enabled Start with Windows.' : 'Disabled Start with Windows.');
  } else {
    setMsg('settingsMsg', res.error || 'Failed to update startup setting.', true);
  }
}
function renderAutostart() {
  const btn = document.getElementById('autostartBtn');
  btn.textContent = currentAutostart ? 'On' : 'Off';
  btn.className = currentAutostart ? 'primary' : '';
}

async function saveRepo() {
  const repo = document.getElementById('repoInput').value.trim();
  await postJson('/api/settings/save', { github_repo: repo });
  setMsg('updateMsg', repo ? `Saved repo: ${repo}` : 'Cleared GitHub repo.');
}

async function checkUpdates() {
  const repo = document.getElementById('repoInput').value.trim();
  setMsg('updateMsg', 'Checking GitHub Releases…');
  const res = await postJson('/api/updates/check', { github_repo: repo });
  if (!res.ok) {
    setMsg('updateMsg', res.error || 'Could not check updates.', true);
    return;
  }
  latestUpdate = res;
  if (res.update_available) {
    setMsg('updateMsg', `Update available: ${res.latest_version} (you have v${res.current_version}).`);
    document.getElementById('updateBannerText').textContent = `New version ${res.latest_version} is available!`;
    document.getElementById('updateBanner').classList.add('show');
  } else {
    setMsg('updateMsg', `You're up to date (v${res.current_version}).`);
    document.getElementById('updateBanner').classList.remove('show');
  }
}

async function downloadUpdate() {
  if (!latestUpdate) return;
  const res = await postJson('/api/updates/download', latestUpdate);
  if (res.downloaded_to) {
    setMsg('updateMsg', `Downloaded to ${res.downloaded_to}`);
  } else if (res.opened_browser) {
    setMsg('updateMsg', 'Opened release page in your browser.');
  }
}

async function saveAdapterToggle(game, enabled, priority) {
  const res = await postJson('/api/settings/save', { adapter_toggle: { game, enabled, priority } });
  setMsg('settingsMsg', res.restart_note || 'Saved.');
}

function renderScenarios(registered) {
  const key = (registered || []).map(a => `${a.game}:${(a.scenarios || []).length}`).join('|');
  if (key === scenarioRenderedFor) return;
  scenarioRenderedFor = key;
  const container = document.getElementById('scenarioContainer');
  container.innerHTML = '';
  for (const a of (registered || [])) {
    const scenarios = a.scenarios || [];
    if (!scenarios.length) continue;
    const title = document.createElement('div');
    title.className = 'section-title';
    title.textContent = `${a.display_name || a.game} — Test Scenarios`;
    const grid = document.createElement('div');
    grid.className = 'grid';
    for (const s of scenarios) {
      const btn = document.createElement('button');
      btn.textContent = s.label;
      if (s.danger) btn.className = 'danger';
      btn.onclick = () => sim(a.game, s.payload || {});
      grid.appendChild(btn);
    }
    container.appendChild(title);
    container.appendChild(grid);
  }
}

function renderAdapters(registered, statuses) {
  const byGame = {};
  for (const st of (statuses || [])) byGame[st.game] = st;
  const root = document.getElementById('adapters');
  root.innerHTML = '';
  for (const a of (registered || [])) {
    const st = byGame[a.game] || {};
    const card = document.createElement('div');
    card.className = 'adapter-card' + (st.is_winner ? ' winner' : '');
    const statusLabel = st.active ? (st.is_winner ? 'ACTIVE (winning)' : 'ACTIVE') : (st.stale ? 'STALE' : 'IDLE');
    const dotCls = st.active ? 'dot' : 'dot idle';
    const pkt = (a.packets_received !== undefined) ? `Packets: ${a.packets_received}` : '';
    const ep = a.endpoint ? ` • ${a.endpoint}` : '';
    card.innerHTML = `
      <div class="adapter-head">
        <span><span class="${dotCls}" style="margin-right:6px"></span>${a.display_name || a.game}</span>
        <span style="font-size:11px;color:#94a3b8">${statusLabel}</span>
      </div>
      <div style="color:#94a3b8">Priority ${a.priority}${ep}</div>
      <div style="color:#94a3b8;margin-top:4px;display:flex;justify-content:space-between;align-items:center">
        <span>${pkt}</span>
        <button style="padding:3px 8px;font-size:11px" onclick="pinAdapter('${a.game}')">Pin</button>
      </div>`;
    root.appendChild(card);
  }
}

function toggleFeitForm() {
  const f = document.getElementById('feitForm');
  f.style.display = f.style.display === 'none' ? 'flex' : 'none';
}

async function saveFeitBulb() {
  const device = {
    name: document.getElementById('feitName').value.trim() || 'Feit Bulb',
    ip: document.getElementById('feitIp').value.trim() || 'Auto',
    id: document.getElementById('feitId').value.trim(),
    local_key: document.getElementById('feitKey').value.trim(),
    version: Number(document.getElementById('feitVer').value) || 3.3,
    enabled: true
  };
  const res = await postJson('/api/setup/feit_save', { action: 'upsert', device });
  if (res.ok) {
    setMsg('feitMsg', `Saved ${device.name}!`);
    document.getElementById('feitId').value = '';
    document.getElementById('feitKey').value = '';
    document.getElementById('feitForm').style.display = 'none';
    poll();
  } else {
    setMsg('feitMsg', res.error || 'Could not save bulb.', true);
  }
}

async function toggleFeit(name, enabled) {
  await postJson('/api/setup/feit_save', { action: 'toggle', name, enabled });
  poll();
}

async function removeFeit(name) {
  await postJson('/api/setup/feit_save', { action: 'remove', name });
  setMsg('feitMsg', `Removed ${name}.`);
  poll();
}

function renderSetupLights(lights) {
  const gRoot = document.getElementById('goveeSavedList');
  const govee = (lights && lights.govee_lan) || [];
  gRoot.innerHTML = govee.length ? '<div class="section-title">Saved Govee Lights</div>' : '';
  for (const g of govee) {
    const row = document.createElement('div');
    row.className = 'row';
    row.innerHTML = `<span><b>${g.name}</b> • ${g.ip}</span>`;
    const actions = document.createElement('div');
    actions.style.display = 'flex'; actions.style.gap = '6px';
    const tBtn = document.createElement('button');
    tBtn.textContent = g.enabled ? 'Enabled' : 'Disabled';
    tBtn.className = g.enabled ? 'primary' : '';
    tBtn.onclick = () => toggleGovee(g.device_id || g.ip, !g.enabled);
    const rBtn = document.createElement('button');
    rBtn.className = 'danger';
    rBtn.textContent = 'Remove';
    rBtn.onclick = () => removeGovee(g.device_id || g.ip);
    actions.appendChild(tBtn); actions.appendChild(rBtn);
    row.appendChild(actions);
    gRoot.appendChild(row);
  }

  const fRoot = document.getElementById('feitList');
  const feit = (lights && lights.feit_bulbs) || [];
  if (!feit.length) {
    fRoot.innerHTML = '<div class="hint">None configured.</div>';
  } else {
    fRoot.innerHTML = '';
    for (const f of feit) {
      const row = document.createElement('div');
      row.className = 'row';
      row.innerHTML = `<span><b>${f.name}</b> • ${f.ip || 'Auto'} (v${f.version})</span>`;
      const actions = document.createElement('div');
      actions.style.display = 'flex'; actions.style.gap = '6px';
      const tBtn = document.createElement('button');
      tBtn.textContent = f.enabled ? 'Enabled' : 'Disabled';
      tBtn.className = f.enabled ? 'primary' : '';
      tBtn.onclick = () => toggleFeit(f.name, !f.enabled);
      const rBtn = document.createElement('button');
      rBtn.className = 'danger';
      rBtn.textContent = 'Remove';
      rBtn.onclick = () => removeFeit(f.name);
      actions.appendChild(tBtn); actions.appendChild(rBtn);
      row.appendChild(actions);
      fRoot.appendChild(row);
    }
  }
}

async function toggleEvent(id, enabled, btn) {
  if (btn) {
    const label = btn.dataset.label || id;
    btn.dataset.enabled = enabled ? '1' : '0';
    btn.textContent = (enabled ? '✓ ' : '✕ ') + label;
    btn.className = enabled ? 'primary' : '';
  }
  await postJson('/api/settings/save', { event_toggle: { id, enabled } });
}

function renderEventToggles(toggles) {
  const root = document.getElementById('eventToggles');
  if (!root || !toggles) return;
  const key = toggles.map(ev => ev.id).join('|');
  if (root.dataset.key !== key) {
    root.dataset.key = key;
    root.innerHTML = '';
    for (const ev of toggles) {
      const btn = document.createElement('button');
      btn.dataset.id = ev.id;
      btn.dataset.label = ev.label;
      btn.dataset.enabled = ev.enabled ? '1' : '0';
      btn.textContent = (ev.enabled ? '✓ ' : '✕ ') + ev.label;
      btn.className = ev.enabled ? 'primary' : '';
      btn.style.fontSize = '12px';
      btn.onclick = () => {
        const next = btn.dataset.enabled !== '1';
        toggleEvent(ev.id, next, btn);
      };
      root.appendChild(btn);
    }
    return;
  }
  // Update existing buttons in place so hover/clicks are never interrupted.
  for (const ev of toggles) {
    const btn = root.querySelector(`button[data-id="${ev.id}"]`);
    if (!btn) continue;
    const want = ev.enabled ? '1' : '0';
    if (btn.dataset.enabled !== want) {
      btn.dataset.enabled = want;
      btn.textContent = (ev.enabled ? '✓ ' : '✕ ') + ev.label;
      btn.className = ev.enabled ? 'primary' : '';
    }
  }
}

function renderSettingsAdapters(allAdapters) {
  const root = document.getElementById('settingsAdapters');
  if (!root || root.dataset.rendered === String((allAdapters || []).length)) return;
  root.dataset.rendered = String((allAdapters || []).length);
  root.innerHTML = '';
  for (const a of (allAdapters || [])) {
    const row = document.createElement('div');
    row.className = 'row';
    const label = document.createElement('span');
    label.innerHTML = `<b>${a.display_name || a.game}</b> <span class="hint">(${a.game})</span>`;
    const controls = document.createElement('div');
    controls.style.display = 'flex'; controls.style.gap = '8px'; controls.style.alignItems = 'center';
    const prio = document.createElement('input');
    prio.type = 'number'; prio.value = a.priority; prio.style.width = '72px';
    const tog = document.createElement('button');
    let enabled = !!a.enabled;
    const sync = () => { tog.textContent = enabled ? 'Enabled' : 'Disabled'; tog.className = enabled ? 'primary' : ''; };
    sync();
    tog.onclick = () => { enabled = !enabled; sync(); saveAdapterToggle(a.game, enabled, Number(prio.value)); };
    prio.onchange = () => saveAdapterToggle(a.game, enabled, Number(prio.value));
    controls.appendChild(document.createTextNode('Priority'));
    controls.appendChild(prio);
    controls.appendChild(tog);
    row.appendChild(label); row.appendChild(controls);
    root.appendChild(row);
  }
}

async function poll() {
  try {
    const res = await fetch('/api/status');
    const data = await res.json();
    lastStatus = data;

    document.getElementById('versionLine').textContent = `v${data.app_version || '1.0.0'}`;

    const c = data.command;
    const alpha = Math.max(0.14, (c.brightness / 100) * 0.62);
    document.documentElement.style.setProperty('--bulb', `rgb(${c.r},${c.g},${c.b})`);
    document.documentElement.style.setProperty('--glow', `rgba(${c.r},${c.g},${c.b},${alpha.toFixed(2)})`);
    document.getElementById('reason').textContent = c.reason;
    document.getElementById('hex').textContent = c.hex.toUpperCase();
    document.getElementById('bri').textContent = `${c.brightness}% brightness`;
    document.getElementById('state').textContent = c.state;
    document.getElementById('prio').textContent = `P${c.priority}`;

    const dot = document.getElementById('modeDot');
    const bulbs = data.active_bulbs || [];
    if (bulbs.length > 0) {
      dot.className = 'dot';
      document.getElementById('modeText').textContent = `Live: ${bulbs.join(', ')}`;
    } else {
      dot.className = 'dot sim';
      document.getElementById('modeText').textContent = 'Simulator Mode';
    }
    document.getElementById('adapterPill').textContent = data.active_adapter ? `Active: ${data.active_adapter}` : 'Active: none';

    const out = data.output || {};
    if (typeof out.muted === 'boolean' && out.muted !== currentMuted) {
      currentMuted = out.muted;
      renderMute();
    }
    if (typeof out.brightness_scale === 'number') {
      const pct = Math.round(out.brightness_scale * 100);
      const slider = document.getElementById('briSlider');
      if (document.activeElement !== slider) {
        slider.value = pct;
        document.getElementById('briCapVal').textContent = `${pct}%`;
      }
    }

    const ms = data.mod_status || {};
    document.getElementById('modStatusText').textContent = ms.installed
      ? 'Installed'
      : (ms.game_found ? 'Not installed' : 'Game not found');
    const modBtn = document.getElementById('modInstallBtn');
    if (modBtn) modBtn.textContent = ms.installed ? 'Update' : 'Install';

    const sets = data.settings || {};
    if (typeof sets.autostart === 'boolean' && sets.autostart !== currentAutostart) {
      currentAutostart = sets.autostart;
      renderAutostart();
    }
    const repoInput = document.getElementById('repoInput');
    if (document.activeElement !== repoInput && !repoInput.value && sets.github_repo) {
      repoInput.value = sets.github_repo;
    }

    renderAdapters(data.registered_adapters, data.adapters);
    renderScenarios(data.registered_adapters);
    renderSetupLights(data.lights);
    renderSettingsAdapters(data.all_adapters);
    renderEventToggles(data.event_toggles);

    const g = data.game || {};
    document.getElementById('details').textContent = g.in_game
      ? `Day ${g.day ?? 1} ${String(g.hour ?? 0).padStart(2,'0')}:${String(g.minute ?? 0).padStart(2,'0')} • HP ${Math.round((g.health_pct ?? 1)*100)}% • Biome: ${g.biome || 'unknown'} • Targeting: ${g.zombies_targeted || 0}`
      : 'Launch a supported game or click any test scenario above.';
  } catch (e) {}
}
setInterval(poll, 220);
poll();
</script>
</body>
</html>
"""


class WebPreviewServer:
    def __init__(
        self,
        host: str,
        port: int,
        get_status: Callable[[], dict[str, Any]],
        on_simulate: Callable[[dict[str, Any]], None],
        on_control: Callable[[dict[str, Any]], None] | None = None,
        on_api: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self._get_status = get_status
        self._on_simulate = on_simulate
        self._on_control = on_control
        self._on_api = on_api
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        get_status = self._get_status
        on_simulate = self._on_simulate
        on_control = self._on_control
        on_api = self._on_api

        class Handler(BaseHTTPRequestHandler):
            def _send_json(self, payload: dict[str, Any], code: int = 200) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}

            def do_GET(self) -> None:
                if self.path == "/" or self.path == "/index.html":
                    body = HTML_PAGE.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/api/status":
                    self._send_json(get_status())
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self) -> None:
                if self.path == "/api/simulate":
                    try:
                        on_simulate(self._read_json())
                    except Exception:
                        pass
                    self._send_json({"ok": True})
                elif self.path == "/api/control":
                    try:
                        if on_control is not None:
                            on_control(self._read_json())
                    except Exception:
                        pass
                    self._send_json({"ok": True})
                elif self.path.startswith("/api/") and on_api is not None:
                    try:
                        res = on_api(self.path, self._read_json())
                        self._send_json(res)
                    except Exception as exc:
                        self._send_json({"ok": False, "error": str(exc)}, code=500)
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, format: str, *args: Any) -> None:
                return

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, name="web-preview", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
