// DeftlyDrop Mode B Workspace Console.
// Generates 256-bit room fragment keys locally in the browser; the server never sees them.

const $ = (id) => document.getElementById(id);

let mode = 'login';
let currentUser = null;
let workspaces = [];
let activeWsId = null;

function randomLinkKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function showToast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.hidden = false;
  setTimeout(() => { el.hidden = true; }, 4000);
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function setAuthMode(nextMode) {
  mode = nextMode;
  $('tab-login').classList.toggle('active', mode === 'login');
  $('tab-register').classList.toggle('active', mode === 'register');
  $('tab-login').setAttribute('aria-selected', String(mode === 'login'));
  $('tab-register').setAttribute('aria-selected', String(mode === 'register'));
  $('auth-name-wrap').hidden = mode === 'login';
  $('auth-submit').textContent = mode === 'login' ? 'Sign in' : 'Create account';
  $('auth-error').hidden = true;
}

async function loadWorkspaceDetails() {
  if (!activeWsId) return;
  const ws = workspaces.find((w) => w.id === activeWsId);
  $('m-role').textContent = ws ? ws.role : '—';

  const [analytics, rooms, members, history] = await Promise.all([
    api(`/api/v1/workspaces/${activeWsId}/analytics`),
    api(`/api/v1/workspaces/${activeWsId}/rooms`),
    api(`/api/v1/workspaces/${activeWsId}/members`),
    api(`/api/v1/workspaces/${activeWsId}/transfers?limit=8`),
  ]);

  $('export-csv-btn').href = `/api/v1/workspaces/${activeWsId}/transfers?format=csv`;
  const histList = $('history-list');
  histList.replaceChildren();
  for (const t of history.transfers) {
    const li = document.createElement('li');
    const left = document.createElement('span');
    left.textContent = `${t.room_id} · ${t.file_count} file(s) · ${formatBytes(t.total_bytes)}`;
    const right = document.createElement('code');
    right.textContent = t.status;
    li.append(left, right);
    histList.append(li);
  }
  if (!history.transfers.length) {
    const li = document.createElement('li');
    li.textContent = 'No transfer metadata recorded yet.';
    histList.append(li);
  }

  $('m-transfers').textContent = String(analytics.summary.completed_transfers);
  $('m-rooms').textContent = String(analytics.summary.active_rooms);
  $('m-quota').textContent = `${formatBytes(analytics.quota.workspace_used_bytes)} / ${formatBytes(analytics.quota.workspace_quota_bytes)}`;

  const roomsList = $('rooms-list');
  roomsList.replaceChildren();
  for (const r of rooms.rooms.slice(0, 8)) {
    const li = document.createElement('li');
    const left = document.createElement('span');
    left.textContent = `${r.label || r.room_id} (${r.recipient_mode})`;
    const right = document.createElement('code');
    right.textContent = r.status;
    li.append(left, right);
    roomsList.append(li);
  }
  if (!rooms.rooms.length) {
    const li = document.createElement('li');
    li.textContent = 'No managed rooms created yet.';
    roomsList.append(li);
  }

  const membersList = $('members-list');
  membersList.replaceChildren();
  for (const m of members.members) {
    const li = document.createElement('li');
    const left = document.createElement('span');
    left.textContent = `${m.display_name} (${m.email})`;
    const right = document.createElement('code');
    right.textContent = m.role;
    li.append(left, right);
    membersList.append(li);
  }

  if (ws && (ws.role === 'owner' || ws.role === 'admin')) {
    const [hooks, audit] = await Promise.all([
      api(`/api/v1/workspaces/${activeWsId}/webhooks`),
      api(`/api/v1/workspaces/${activeWsId}/audit?limit=12`),
    ]);
    const whList = $('webhooks-list');
    whList.replaceChildren();
    for (const h of hooks.webhooks) {
      const li = document.createElement('li');
      li.textContent = h.url;
      whList.append(li);
    }
    if (!hooks.webhooks.length) {
      const li = document.createElement('li');
      li.textContent = 'No webhooks configured.';
      whList.append(li);
    }
    const auditList = $('audit-list');
    auditList.replaceChildren();
    for (const ev of audit.events) {
      const li = document.createElement('li');
      const left = document.createElement('span');
      left.textContent = ev.action;
      const right = document.createElement('span');
      right.className = 'muted';
      right.textContent = new Date(ev.created_at * 1000).toLocaleTimeString();
      li.append(left, right);
      auditList.append(li);
    }
  }
}

async function refreshWorkspaces() {
  const data = await api('/api/v1/workspaces');
  workspaces = data.workspaces;
  const sel = $('ws-select');
  sel.replaceChildren();
  for (const ws of workspaces) {
    const opt = document.createElement('option');
    opt.value = ws.id;
    opt.textContent = `${ws.name} (${ws.role})`;
    sel.append(opt);
  }
  const hasWs = workspaces.length > 0;
  $('empty-ws').hidden = hasWs;
  $('ws-content').hidden = !hasWs;
  if (hasWs) {
    activeWsId = activeWsId && workspaces.some((w) => w.id === activeWsId) ? activeWsId : workspaces[0].id;
    sel.value = activeWsId;
    await loadWorkspaceDetails();
  }
}

async function boot() {
  $('tab-login').addEventListener('click', () => setAuthMode('login'));
  $('tab-register').addEventListener('click', () => setAuthMode('register'));

  $('ws-theme-btn').addEventListener('click', () => {
    const cur = document.documentElement.getAttribute('data-theme');
    const next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem('filesync.theme', next); } catch { /* ignore */ }
  });

  $('auth-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    $('auth-error').hidden = true;
    try {
      const endpoint = mode === 'login' ? '/api/v1/auth/login' : '/api/v1/auth/register';
      const body = {
        email: $('auth-email').value,
        password: $('auth-password').value,
      };
      if (mode === 'register') body.display_name = $('auth-name').value;
      const res = await api(endpoint, { method: 'POST', body: JSON.stringify(body) });
      currentUser = res.user;
      await enterDashboard();
    } catch (err) {
      $('auth-error').textContent = err.message;
      $('auth-error').hidden = false;
    }
  });

  $('logout-btn').addEventListener('click', async () => {
    await api('/api/v1/auth/logout', { method: 'POST' });
    location.reload();
  });

  $('ws-select').addEventListener('change', async (ev) => {
    activeWsId = ev.target.value;
    await loadWorkspaceDetails();
  });

  $('new-ws-btn').addEventListener('click', () => $('ws-modal').showModal());
  $('ws-modal-cancel').addEventListener('click', () => $('ws-modal').close());
  $('expire-stale-btn').addEventListener('click', async () => {
    if (!activeWsId) return;
    try {
      const res = await api(`/api/v1/workspaces/${activeWsId}/rooms/expire-stale`, { method: 'POST' });
      showToast(`Expired ${res.expired_count} stale room(s).`);
      await loadWorkspaceDetails();
    } catch (err) {
      showToast(err.message);
    }
  });
  $('ws-modal-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try {
      const res = await api('/api/v1/workspaces', {
        method: 'POST',
        body: JSON.stringify({ name: $('new-ws-name').value, slug: $('new-ws-slug').value }),
      });
      activeWsId = res.workspace.id;
      $('ws-modal').close();
      await refreshWorkspaces();
      showToast('Workspace created.');
    } catch (err) {
      showToast(err.message);
    }
  });

  $('room-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!activeWsId) return;
    try {
      const hours = Number($('room-hours').value) || 24;
      const res = await api(`/api/v1/workspaces/${activeWsId}/rooms`, {
        method: 'POST',
        body: JSON.stringify({
          label: $('room-label').value,
          recipient_mode: $('room-mode').value,
          expiry_seconds: Math.round(hours * 3600),
        }),
      });
      const roomId = res.room.room_id;
      const key = randomLinkKey();
      try { sessionStorage.setItem(`deftlydrop.ticket.${roomId}`, res.ticket); } catch { /* ignore */ }
      $('launch-room-id').textContent = roomId;
      $('launch-room-link').href = `/${roomId}#${key}`;
      $('room-launch-box').hidden = false;
      await loadWorkspaceDetails();
    } catch (err) {
      showToast(err.message);
    }
  });

  $('invite-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!activeWsId) return;
    try {
      const res = await api(`/api/v1/workspaces/${activeWsId}/invitations`, {
        method: 'POST',
        body: JSON.stringify({ email: $('invite-email').value, role: $('invite-role').value }),
      });
      $('invite-token-val').textContent = res.invitation.invite_token;
      $('invite-token-box').hidden = false;
      await loadWorkspaceDetails();
    } catch (err) {
      showToast(err.message);
    }
  });

  $('webhook-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!activeWsId) return;
    try {
      await api(`/api/v1/workspaces/${activeWsId}/webhooks`, {
        method: 'POST',
        body: JSON.stringify({ url: $('webhook-url').value, events: ['room.created', 'transfer.completed'] }),
      });
      $('webhook-url').value = '';
      await loadWorkspaceDetails();
      showToast('Webhook added.');
    } catch (err) {
      showToast(err.message);
    }
  });

  try {
    const me = await api('/api/v1/auth/me');
    currentUser = me.user;
    await enterDashboard();
  } catch {
    $('auth-section').hidden = false;
  }
}

async function enterDashboard() {
  $('auth-section').hidden = true;
  $('dash-section').hidden = false;
  $('logout-btn').hidden = false;
  $('user-greeting').textContent = `Welcome, ${currentUser.display_name}`;
  $('user-email').textContent = currentUser.email;
  await refreshWorkspaces();
}

boot();
