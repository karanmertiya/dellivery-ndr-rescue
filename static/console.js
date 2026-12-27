const paths = {
  refresh: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.6 9a7 7 0 0 1 12-2L20 12M4 12l2.4 5a7 7 0 0 0 12-2"/>',
  inbox: '<path d="M4 5h16l2 10v5H2v-5z"/><path d="M2 15h6l2 3h4l2-3h6"/>',
  sliders: '<path d="M4 7h10m4 0h2M4 17h2m4 0h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  pin: '<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4"/>',
  package: '<path d="m3 7 9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  message: '<path d="M21 11a8 8 0 0 1-8 8H7l-4 3V6a3 3 0 0 1 3-3h7a8 8 0 0 1 8 8Z"/><path d="M7 9h9M7 13h6"/>',
  send: '<path d="m3 4 18 8-18 8 3-8-3-8Zm3 8h15"/>',
  x: '<path d="m6 6 12 12M18 6 6 18"/>',
  contacts: '<circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2M16 5a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 5v1"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  trend: '<path d="m3 17 6-6 4 4 8-9m-6 0h6v6"/>',
  rupee: '<path d="M6 4h12M6 8h12M8 4c7 0 7 9 0 9l9 7"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>'
};
function icon(name) {
  return '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (paths[name] || '') + '</svg>';
}
document.querySelectorAll('[data-icon]').forEach(el => { el.innerHTML = icon(el.dataset.icon); });
const $ = id => document.getElementById(id);
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const labels = {active:'Active', awaiting_confirm:'Awaiting confirmation', resolved:'Resolved', opted_out:'Opted out', handed_to_ops:'With ops', closed:'Closed'};
const languages = {en:'English', hi:'Hindi', hinglish:'Hinglish', ta:'Tamil'};
const reasons = {CUSTOMER_NOT_REACHABLE:'Customer unreachable', ADDRESS_ISSUE:'Address issue', COD_NOT_READY:'COD not ready', CUSTOMER_REFUSED:'Customer refused'};
const events = {ndr_fetched:'NDR received', opener_sent:'Opening message sent', opt_out:'Customer opted out', reminder_sent:'Reminder sent', handed_to_ops:'Handed to operations', closed_politely:'Conversation closed', human_takeover:'Conversation ownership changed', tms_write_reattempt:'Re-attempt written to TMS', tms_write_address_update:'Address updated in TMS', tms_write_prepaid:'Prepaid switch written to TMS', tms_write_rto:'RTO confirmed in TMS', outbound_voice_call_triggered:'Voice fallback recorded'};
const humanize = value => String(value || 'Unknown').toLowerCase().replace(/_/g, ' ').replace(/^./, c => c.toUpperCase());
const reason = value => reasons[value] || humanize(value);
const status = value => labels[value] || humanize(value);
const lang = value => languages[value] || value || 'Unknown';
function avatar(brand) {
  const name = brand || 'Brand';
  const tone = Array.from(name).reduce((n, c) => n + c.charCodeAt(0), 0) % 4;
  return '<span class="avatar tone-' + tone + '" aria-hidden="true">' + escapeHtml(name.slice(0, 2).toUpperCase()) + '</span>';
}
function timeLabel(value, date = false) {
  if (!value) return '';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('en-IN', {timeZone:'Asia/Kolkata', ...(date ? {day:'numeric', month:'short'} : {}), hour:'numeric', minute:'2-digit'}).format(d);
}
let items = [], selected = null, detail = null, detailSignature = '', queueSignature = '';
let listRequest = 0, detailRequest = 0, busy = false, initial = true, tmsKey = '', toastTimer;
let simulatorEnabled = false;
function toast(message, error = false) {
  const el = $('toast');
  el.textContent = message;
  el.className = 'toast visible' + (error ? ' error' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = 'toast'; }, 4000);
}
async function request(url, options = {}) {
  const response = await fetch(url, options);
  if (!response.ok) {
    let message = 'Request failed (' + response.status + ')';
    try { const data = await response.json(); if (typeof data.detail === 'string') message = data.detail; } catch (_) {}
    throw new Error(message);
  }
  return response.json();
}
const post = (url, body) => request(url, {method:'POST', ...(body === undefined ? {} : {headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)})});
function renderMetrics(m) {
  const minutes = m.median_resolution_minutes;
  const values = [
    ['Contacted', m.contacted, 'contacts', 'blue', 'Conversations opened'],
    ['Resolved', m.resolved, 'check', '', 'Conversations resolved'],
    ['Rescue rate', (m.rescued_pct ?? 0) + '%', 'trend', '', 'Confirmed rescue actions / contacted', true],
    ['Median resolution', minutes == null ? '—' : minutes >= 60 ? (minutes / 60).toFixed(1) + ' h' : minutes + ' min', 'clock', 'amber', 'Time from opening to resolution'],
    ['Cost / rescue', m.cost_per_rescued_inr == null ? '—' : '₹' + m.cost_per_rescued_inr, 'rupee', 'blue', 'Estimated model cost per rescue']
  ];
  const html = values.map(([label, value, ico, tone, description, highlight]) =>
    '<div class="kpi' + (highlight ? ' highlight' : '') + '" title="' + escapeHtml(description) + '">' +
    '<div><span class="kpi-label">' + label + '</span><strong class="kpi-value">' + escapeHtml(value ?? '—') + '</strong></div>' +
    '<span class="kpi-icon ' + tone + '">' + icon(ico) + '</span></div>').join('');
  if ($('metrics').innerHTML !== html) $('metrics').innerHTML = html;
}
function visibleItems() {
  const q = $('search').value.trim().toLowerCase(), s = $('statusFilter').value, l = $('languageFilter').value;
  return items.filter(c => (!q || (c.awb + ' ' + (c.brand || '')).toLowerCase().includes(q)) && (!s || c.status === s) && (!l || c.language === l));
}
function renderQueue() {
  const list = visibleItems();
  $('queueCount').textContent = list.length;
  const signature = JSON.stringify([list, selected]);
  if (signature === queueSignature) return;
  queueSignature = signature;
  $('queueList').innerHTML = list.length ? list.map(c =>
    '<button class="queue-item' + (c.conversation_id === selected ? ' selected' : '') + '" data-id="' + escapeHtml(c.conversation_id) + '" aria-pressed="' + (c.conversation_id === selected) + '">' +
    avatar(c.brand) + '<span class="queue-text"><strong class="queue-title">' + escapeHtml(c.awb) + '</strong>' +
    '<span class="queue-sub">' + escapeHtml(c.brand || 'Brand') + ' · ' + escapeHtml(reason(c.reason_code)) + '</span>' +
    '<span class="pill ' + escapeHtml(c.status) + '">' + escapeHtml(status(c.status)) + '</span></span></button>'
  ).join('') : '<p class="empty">' + (items.length ? 'No shipments match your filters.' : 'No shipments yet. Sync TMS to populate the queue.') + '</p>';
}
function renderDetail(c) {
  detail = c;
  const signature = JSON.stringify(c);
  if (signature === detailSignature) return;
  detailSignature = signature;
  const n = c.ndr || {}, ended = ['resolved','opted_out','closed'].includes(c.status);
  const header = '<div class="conversation-identity">' + avatar(n.brand) + '<div><h3>' + escapeHtml(c.awb) + '</h3><p>' + escapeHtml(n.brand || 'Brand') + ' · ' + escapeHtml(lang(c.language)) + '</p></div></div>' +
    '<div class="conversation-actions">' +
    (!ended ? '<button class="outline-button" data-action="takeover">' + icon('user') + (c.human_takeover ? 'Resume AI' : 'Take over') + '</button>' : '') +
    (c.status === 'active' && !c.human_takeover && !c.reminder_sent && !(c.messages || []).some(m => m.sender === 'customer') ? '<button class="outline-button" data-action="remind" title="Send one reminder">Remind</button>' : '') + '</div>';
  if ($('conversationHeader').innerHTML !== header) $('conversationHeader').innerHTML = header;
  const chat = $('chatScroll'), nearBottom = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 60;
  const oldTop = chat.scrollTop;
  const date = c.created_at ? new Intl.DateTimeFormat('en-IN', {timeZone:'Asia/Kolkata', day:'numeric', month:'short', year:'numeric'}).format(new Date(c.created_at)) : '';
  chat.innerHTML = (date ? '<span class="date-chip">' + escapeHtml(date) + '</span>' : '') + (c.messages || []).map(m =>
    '<div class="message ' + escapeHtml(m.sender) + '"><div class="message-meta">' +
    escapeHtml(({agent:'AI agent', customer:'Customer', ops:'Operations'})[m.sender] || m.sender) +
    (m.at ? '<span>· ' + escapeHtml(timeLabel(m.at)) + '</span>' : '') + '</div><div class="bubble">' + escapeHtml(m.text) + '</div></div>'
  ).join('');
  chat.scrollTop = nearBottom ? chat.scrollHeight : oldTop;
  $('shipmentDetails').innerHTML = '<dl class="detail-list">' + [
    ['Brand', n.brand || '—'], ['Failure reason', reason(n.reason_code)], ['Language', lang(c.language)],
    ['Status', status(c.status)], ['Owner', c.human_takeover ? 'Operations' : 'AI agent']
  ].map(([k,v]) => '<div><dt>' + escapeHtml(k) + '</dt><dd>' + escapeHtml(v) + '</dd></div>').join('') + '</dl>';
  $('timeline').innerHTML = (c.timeline || []).length ? '<ol class="events">' + [...c.timeline].reverse().map(e => {
    let name = events[e.event] || humanize(e.event);
    if (c.is_demo && String(e.event).startsWith('tms_write_')) name = 'Demo outcome confirmed';
    if (e.event === 'human_takeover') name = e.enabled ? 'Operations took over' : 'AI resumed';
    return '<li class="event"><strong>' + escapeHtml(name) + '</strong>' + (e.at ? '<time datetime="' + escapeHtml(e.at) + '">' + escapeHtml(timeLabel(e.at, true)) + '</time>' : '') + '</li>';
  }).join('') + '</ol>' : '<p class="empty small">No events yet.</p>';
  $('composer').hidden = ended || (!c.human_takeover && !simulatorEnabled);
  $('composerMode').textContent = c.human_takeover ? 'Operations message' : 'Customer simulator';
  $('composerHint').textContent = c.human_takeover ? 'Human takeover active' : 'Preview the agent’s response';
  $('messageInput').placeholder = c.human_takeover ? 'Write an operations message…' : 'Type a customer reply…';
  $('quickReplies').hidden = c.human_takeover;
}
async function selectConversation(id, reset = true) {
  const changed = selected !== id;
  selected = id;
  if (changed) { detail = null; detailSignature = ''; $('messageInput').value = ''; }
  renderQueue();
  const sequence = ++detailRequest;
  try {
    const c = await request('/api/conversations/' + encodeURIComponent(id));
    if (selected !== id || sequence !== detailRequest) return;
    renderDetail(c);
    if (changed && reset) $('chatScroll').scrollTop = $('chatScroll').scrollHeight;
  } catch (e) { if (selected === id) toast(e.message, true); }
}
async function refreshWorkspace(seed = false) {
  const sequence = ++listRequest;
  try {
    const [m, list] = await Promise.all([request('/api/metrics'), request('/api/conversations')]);
    if (sequence !== listRequest) return;
    if (seed && !list.length) {
      await post('/api/demo/seed');
      return refreshWorkspace(false);
    }
    const hasLive = list.some(c => !c.is_demo);
    items = hasLive ? list.filter(c => !c.is_demo) : list;
    renderMetrics(m);
    const demoOnly = list.length && !hasLive;
    $('environmentLabel').textContent = demoOnly ? 'Demo workspace' : 'Pilot workspace';
    $('updatedLabel').textContent = 'Updated ' + timeLabel(new Date().toISOString()) + ' IST';
    renderQueue();
    if (selected && items.some(c => c.conversation_id === selected)) await selectConversation(selected, false);
    else if (visibleItems().length) await selectConversation(visibleItems()[0].conversation_id);
    else if (selected) {
      selected = null; detail = null; detailSignature = ''; renderQueue();
      $('conversationHeader').innerHTML = '<div><h3>Select a shipment</h3><p>Conversation details appear here</p></div>';
      $('chatScroll').innerHTML = '<p class="empty">Choose a shipment from the queue.</p>';
      $('shipmentDetails').innerHTML = '<p class="empty small">Select a shipment to view details.</p>';
      $('timeline').innerHTML = '<p class="empty small">No events yet.</p>';
      $('composer').hidden = true;
    }
  } catch (e) {
    $('updatedLabel').textContent = 'Update failed';
    if (initial) $('queueList').innerHTML = '<p class="empty">Could not load the workspace. Use refresh to retry.</p>';
    toast(e.message, true);
  } finally { initial = false; }
}
$('queueList').addEventListener('click', e => {
  const button = e.target.closest('[data-id]');
  if (button) {
    selectConversation(button.dataset.id);
    if (window.matchMedia('(max-width: 690px)').matches) document.querySelector('.conversation').scrollIntoView({behavior:'smooth', block:'start'});
  }
});
['search','statusFilter','languageFilter'].forEach(id => $(id).addEventListener(id === 'search' ? 'input' : 'change', renderQueue));
$('refresh').addEventListener('click', () => refreshWorkspace());
async function action(fn) {
  if (busy) return;
  busy = true;
  $('sendButton').disabled = true;
  try { await fn(); } catch (e) { toast(e.message, true); }
  finally { busy = false; $('sendButton').disabled = false; }
}
$('conversationHeader').addEventListener('click', e => {
  const btn = e.target.closest('[data-action]');
  if (!btn || !selected || !detail) return;
  const id = selected, mode = btn.dataset.action;
  action(async () => {
    if (mode === 'takeover') {
      await post('/api/conversations/' + id + '/takeover', {human_takeover: !detail.human_takeover});
      toast(detail.human_takeover ? 'AI resumed' : 'Operations takeover enabled');
    } else {
      await post('/api/conversations/' + id + '/remind');
      toast('Reminder sent');
    }
    await refreshWorkspace();
  });
});
$('messageForm').addEventListener('submit', e => {
  e.preventDefault();
  const text = $('messageInput').value.trim(), id = selected;
  if (!text || !id || !detail || busy) return;
  const human = detail.human_takeover;
  action(async () => {
    if (human) await post('/api/conversations/' + id + '/takeover', {human_takeover:true, message:text});
    else await post('/api/eval/conversations/' + id + '/messages', {text});
    if (selected === id && $('messageInput').value.trim() === text) $('messageInput').value = '';
    await refreshWorkspace();
  });
});
$('quickReplies').addEventListener('click', e => {
  const button = e.target.closest('[data-reply]');
  if (button) { $('messageInput').value = button.dataset.reply; $('messageInput').focus(); }
});
function openDialog(title, html) {
  document.querySelector('.menu').open = false;
  $('dialogTitle').textContent = title;
  $('dialogBody').innerHTML = html;
  $('toolDialog').showModal();
}
$('closeDialog').addEventListener('click', () => $('toolDialog').close());
$('openSync').addEventListener('click', () => {
  openDialog('Sync from TMS', '<form class="dialog-form" id="syncForm"><p>Import open NDRs from your TMS sandbox into the shipment queue.</p><label>Sandbox API key<input name="key" type="password" required autocomplete="off" placeholder="Enter tenant key"></label><label>Maximum new shipments<input name="limit" type="number" min="1" max="2000" value="50" required></label><button class="primary" type="submit">' + icon('refresh') + ' Start sync</button></form>');
  $('syncForm').addEventListener('submit', e => {
    e.preventDefault();
    const form = new FormData(e.currentTarget), key = String(form.get('key')).trim(), limit = Number(form.get('limit'));
    if (!key) return;
    const button = e.currentTarget.querySelector('button');
    button.disabled = true; button.textContent = 'Syncing…';
    action(async () => {
      try {
        const result = await post('/api/tms/sync', {tms_api_key:key, limit});
        tmsKey = key; $('toolDialog').close();
        toast(result.synced + ' shipments imported');
        await refreshWorkspace();
      } finally { button.disabled = false; button.innerHTML = icon('refresh') + ' Start sync'; }
    });
  });
});
$('openPin').addEventListener('click', () => {
  openDialog('Check pincode', '<form class="dialog-form" id="pinForm"><p>' + (tmsKey ? 'Check serviceability against the synced TMS tenant.' : 'Sync a TMS tenant to check serviceability. Without a tenant, only the six-digit format can be checked.') + '</p><label>Pincode<input name="pin" inputmode="numeric" pattern="[1-9][0-9]{5}" maxlength="6" required placeholder="e.g. 560038"></label><button class="primary" type="submit">Check pincode</button><p id="pinResult" role="status"></p></form>');
  $('pinForm').addEventListener('submit', async e => {
    e.preventDefault();
    const pin = String(new FormData(e.currentTarget).get('pin'));
    try {
      if (!tmsKey) { $('pinResult').textContent = 'Valid six-digit format. Serviceability requires a TMS tenant.'; return; }
      const result = await request('/api/pincodes/' + encodeURIComponent(pin) + '?' + new URLSearchParams({tms_api_key:tmsKey}));
      $('pinResult').textContent = result.serviceable ? 'Serviceable in TMS.' : 'Not serviceable in TMS.';
    } catch (err) { $('pinResult').textContent = err.message; }
  });
});
$('openBrands').addEventListener('click', async () => {
  openDialog('Brand policies', '<p class="dialog-copy">Loading policies…</p>');
  try {
    const brands = await request('/api/brands');
    $('dialogBody').innerHTML = Object.entries(brands).map(([name, cfg]) => '<div class="brand-row"><strong>' + escapeHtml(name) + '</strong><p>' +
      escapeHtml(cfg.tone) + ' · ' + escapeHtml(cfg.allowed_actions.map(humanize).join(', ')) + '</p></div>').join('');
  } catch (e) { $('dialogBody').textContent = e.message; }
});
document.addEventListener('click', e => { if (!e.target.closest('.menu')) document.querySelector('.menu').open = false; });
async function startConsole() {
  try {
    const config = await request('/api/console/config');
    simulatorEnabled = config.customer_simulator_enabled;
  } catch (e) { toast(e.message, true); }
  await refreshWorkspace(simulatorEnabled);
}
startConsole();
setInterval(() => { if (!document.hidden && !busy) refreshWorkspace(); }, 10000);
