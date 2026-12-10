/* Pingpal interface. One page that can be a bubble, a small chat panel, or the full app.
   Security: model text is NEVER inserted as HTML. fmt() escapes first, then adds a tiny
   set of safe formats (bold, code, lists, and pictures from Pingpal's own folders only). */
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const params = new URLSearchParams(location.search);
  const WINDOW_ROLE = params.get('window');            // 'widget' | 'app' | null (plain browser)
  const NATIVE = params.get('native') === '1';
  if (NATIVE) document.body.classList.add('native');

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  };
  const state = { mode: 'app', page: 'home', busy: false, imageId: null, imageUrl: null, profile: {}, brain: null };
  state.sessionId = store.get('pp_session', '') || (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
  store.set('pp_session', state.sessionId);

  // ---------- helpers ----------
  const esc = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const SAFE_IMG = /^(\/static\/illustrations\/[\w\-]+\.svg|\/api\/uploads\/[0-9a-f]{32})$/;

  function fmt(text) {
    const blocks = [];
    let s = esc(text).replace(/```([\s\S]*?)```/g, (_, code) => { blocks.push('<pre><code>' + code.trim() + '</code></pre>'); return '\u0000' + (blocks.length - 1) + '\u0000'; });
    s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, url) => SAFE_IMG.test(url) ? '<img src="' + url + '" alt="' + alt + '">' : '');
    s = s.replace(/`([^`\n]+)`/g, '<code>$1</code>').replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/(^|[\s(])(https:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>');
    const out = []; let list = null;
    const close = () => { if (list) { out.push('</' + list + '>'); list = null; } };
    s.split('\n').forEach((line) => {
      const ul = line.match(/^\s*[-*•]\s+(.*)/), ol = line.match(/^\s*\d+[.)]\s+(.*)/);
      if (ul || ol) {
        const kind = ul ? 'ul' : 'ol';
        if (list !== kind) { close(); out.push('<' + kind + '>'); list = kind; }
        out.push('<li>' + (ul || ol)[1] + '</li>');
      } else if (!line.trim()) { close(); out.push('\u0001'); }
      else { close(); out.push('<p>' + line + '</p>'); }
    });
    close();
    return out.join('').replace(/\u0001/g, '').replace(/\u0000(\d+)\u0000/g, (_, i) => blocks[+i]);
  }

  async function api(path, opts) {
    const res = await fetch(path, Object.assign({ headers: { 'Content-Type': 'application/json' } }, opts || {}));
    return res.json();
  }
  const when = (iso) => { try { return new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }); } catch (e) { return ''; } };

  // ---------- modes & pages ----------
  const TITLES = { home: 'Home', chat: 'Chat', fixes: 'Past fixes', reminders: 'Reminders', contacts: 'Contacts', company: 'Company help', ideas: 'What can I ask?', notes: 'Notes & routines', account: 'Account', privacy: 'Privacy', brain: 'Advanced' };

  function setMode(mode, fromNative) {
    if (WINDOW_ROLE === 'widget' && mode === 'app') mode = 'panel';
    state.mode = mode;
    document.body.dataset.mode = mode;
    if (!NATIVE) store.set('pp_mode', mode);
    if (mode === 'panel') { document.body.dataset.page = 'chat'; scrollDown(); setTimeout(() => $('#input').focus(), 50); }
    else if (mode === 'app') { document.body.dataset.page = state.page; }
    if (!fromNative && NATIVE && window.pywebview && window.pywebview.api) { try { window.pywebview.api.set_mode(mode); } catch (e) {} }
    if (mode !== 'bubble' && mode !== 'hover') refreshAll();
  }
  // The desktop shell asks where the hover-bar buttons are so it can handle clicks itself (see desktop.py).
  window.ppHoverRects = function () {
    return ['chat', 'max', 'min', 'exit'].map(function (n) {
      var r = document.getElementById('hb-' + n).getBoundingClientRect();
      return { name: n, x: r.left, y: r.top, w: r.width, h: r.height };
    });
  };
  window.ppSetMode = setMode;                 // called by the desktop shell
  window.ppOnShow = () => { loadHistory(); refreshAll(); };
  window.ppPoll = () => pollDue();             // also used by the tests

  function go(page) {
    state.page = page;
    document.body.dataset.page = page;
    $('#page-title').textContent = TITLES[page] || '';
    $$('.nav-item').forEach((b) => b.classList.toggle('active', b.dataset.page === page));
    if (page === 'chat') { scrollDown(); setTimeout(() => $('#input').focus(), 50); }
    if (page === 'fixes') loadFixes();
    if (page === 'reminders') { loadReminders(); loadMyReminders(); }
    if (page === 'contacts') loadContacts();
    if (page === 'company') loadDocs();
    if (page === 'notes') { loadNotes(); loadRoutines(); }
    if (page === 'account') loadAutostart();
    if (page === 'brain') loadBrain();
    if (page === 'privacy') loadPrivacy();
  }

  // ---------- chat ----------
  function scrollDown() { const m = $('#messages'); m.scrollTop = m.scrollHeight; }
  function addMessage(role, text, extra) {
    const el = document.createElement('div');
    el.className = 'm ' + role;
    el.innerHTML = fmt(text);
    if (extra && extra.imageUrl) { const im = document.createElement('img'); im.src = extra.imageUrl; im.alt = 'Your attached picture'; el.prepend(im); }
    $('#messages').appendChild(el);
    $$('img', el).forEach((im) => im.addEventListener('load', scrollDown));
    scrollDown();
    return el;
  }
  function addApproval(el) {
    const box = document.createElement('div');
    box.className = 'approve';
    const yes = document.createElement('button'); yes.textContent = 'Yes, do it';
    const no = document.createElement('button'); no.textContent = 'No thanks'; no.className = 'no';
    const done = (text) => { yes.disabled = no.disabled = true; send(text); };
    yes.onclick = () => done('Yes, go ahead.'); no.onclick = () => done('No thanks, don\'t do that.');
    box.append(yes, no); el.appendChild(box); scrollDown();
  }
  function typing(on) {
    let t = $('#typing');
    if (on && !t) { t = document.createElement('div'); t.id = 'typing'; t.className = 'typing'; t.innerHTML = '<i></i><i></i><i></i>'; $('#messages').appendChild(t); scrollDown(); }
    if (!on && t) t.remove();
  }
  async function send(text) {
    text = (text || '').trim();
    if (!text || state.busy) return;
    if (state.mode === 'app' && state.page !== 'chat') go('chat');
    state.busy = true; $('#btn-send').disabled = true;
    const imageId = state.imageId, imageUrl = state.imageUrl;
    addMessage('user', text, imageUrl ? { imageUrl } : null);
    clearAttachment(true);
    typing(true);
    try {
      const data = await api('/api/chat', { method: 'POST', body: JSON.stringify({ message: text, session_id: state.sessionId, os_type: 'auto', image_ids: imageId ? [imageId] : [] }) });
      typing(false);
      if (data.error) { addMessage('bot', 'I couldn\'t think that through just now. Check your internet connection and try again.'); }
      else {
        const el = addMessage('bot', data.response || 'Done.');
        loadState();
        if (data.approval_required) addApproval(el);
        if (data.tool_results && data.tool_results.length) { addDoneChips(el, data.tool_results); refreshAll(); }
      }
    } catch (e) {
      typing(false);
      addMessage('bot', 'I couldn\'t connect to Pingpal\'s engine. Is it still running?');
    }
    state.busy = false; $('#btn-send').disabled = false;
  }
  // A small green tick for every job that really finished, like "Print job confirmed".
  const DONE_LABELS = { print_file: 'Print job confirmed', print_text: 'Print job confirmed', print_test_page: 'Test page sent',
    open_browser_tab: 'Page opened', open_application: 'App opened', draft_email: 'Draft ready', draft_teams_message: 'Draft ready',
    set_reminder: 'Reminder set', save_note: 'Note saved', take_screenshot: 'Screenshot saved', delete_file: 'Moved to Trash',
    close_application: 'App closed', restart_application: 'App restarted', run_automation: 'Done on your computer' };
  function addDoneChips(el, results) {
    const seen = new Set(); const row = document.createElement('div'); row.className = 'done-chips';
    results.forEach((r) => {
      if (!r || !r.success || r.read_only) return;
      const label = DONE_LABELS[r.operation] || 'Done';
      if (seen.has(label)) return; seen.add(label);
      const c = document.createElement('span'); c.className = 'done-chip'; c.textContent = '✓ ' + label; row.appendChild(c);
    });
    if (row.childNodes.length) { el.appendChild(row); scrollDown(); }
  }
  window.ppSend = send;

  async function loadHistory() {
    try {
      const d = await api('/pp/api/history?session_id=' + encodeURIComponent(state.sessionId));
      const box = $('#messages'); box.innerHTML = '';
      if (!d.messages.length) addMessage('bot', 'Hi! I\'m Pingpal, your personal assistant. Ask me to open an app, look something up, write an email, print a file, or fix a computer problem.');
      d.messages.forEach((m) => addMessage(m.role, m.text));
    } catch (e) { /* offline: leave as is */ }
  }

  // ---------- attachments ----------
  function clearAttachment(keepUrl) {
    state.imageId = null; if (!keepUrl && state.imageUrl) URL.revokeObjectURL(state.imageUrl); state.imageUrl = null;
    $('#attach-row').hidden = true;
  }
  async function attach(file) {
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) { addMessage('bot', 'That picture is over 4 MB. Please pick a smaller one.'); return; }
    const form = new FormData(); form.append('image', file);
    try {
      const res = await fetch('/api/upload-image', { method: 'POST', body: form });
      const d = await res.json();
      if (!d.success) { addMessage('bot', d.error || 'I couldn\'t attach that picture.'); return; }
      state.imageId = d.image_id; state.imageUrl = URL.createObjectURL(file);
      $('#attach-thumb').src = state.imageUrl; $('#attach-row').hidden = false; $('#input').focus();
    } catch (e) { addMessage('bot', 'The picture upload failed.'); }
  }

  // ---------- data pages ----------
  function rowHtml(dot, title, sub) { return '<div class="row"><span class="dot ' + dot + '"></span><div class="t">' + esc(title) + '<small>' + esc(sub) + '</small></div></div>'; }

  async function loadFixes(targetId, limit) {
    const box = $('#' + (targetId || 'fixes-list'));
    try {
      const d = await api('/pp/api/fixes?limit=' + (limit || 50));
      if (!d.fixes.length) { box.innerHTML = targetId ? 'Nothing yet.' : '<div class="empty">Pingpal hasn\'t changed anything yet.</div>'; return; }
      box.innerHTML = d.fixes.map((f) => rowHtml(f.success ? '' : 'bad', f.summary + (f.success ? '' : ' (didn\'t work)'), when(f.when) + (f.undo_hint ? ' · ' + f.undo_hint : ''))).join('');
    } catch (e) { box.textContent = 'Could not load.'; }
  }

  async function loadReminders(targetId) {
    let d; try { d = await api('/pp/api/recurring'); } catch (e) { return; }
    const n = d.reminders.length;
    state.recurring = n; updateBadge();
    if (targetId) {
      $('#' + targetId).innerHTML = n ? d.reminders.slice(0, 2).map((r) => rowHtml('warn', r.label, r.message)).join('') : 'Nothing keeps coming back. 🎉';
      return;
    }
    const box = $('#reminders-list');
    box.innerHTML = n ? '' : '<div class="empty">Nothing keeps coming back. Nice.</div>';
    d.reminders.forEach((r) => {
      const div = document.createElement('div'); div.className = 'reminder';
      div.innerHTML = '<b>' + esc(r.label) + '</b><span>' + esc(r.message) + '</span><br>';
      const b = document.createElement('button'); b.textContent = 'Ask Pingpal why';
      b.onclick = () => { go('chat'); send(r.ask_prompt); };
      div.appendChild(b); box.appendChild(div);
    });
  }

  function setPill(brain) {
    const pill = $('#brain-pill'); if (!brain) return;
    pill.classList.toggle('ok', !!brain.ready); pill.classList.toggle('bad', !brain.ready);
    $('span', pill).textContent = brain.offline_mode ? 'Offline: limited help' : (brain.ready ? 'Ready' : 'Not ready');
    pill.title = brain.offline_mode ? 'Pingpal can\'t reach the internet, so it is giving simpler help. It goes back to full help by itself.' : '';
    $('#panel-status').textContent = brain.ready ? 'Ready to help' : 'Not ready';
  }

  async function loadState() {
    try {
      const s = await api('/pp/api/state');
      state.profile = s.profile; state.brain = s.brain; setPill(s.brain);
      showConsent(!!(s.privacy && s.privacy.consent_required));
      const name = s.profile.display_name;
      const h = new Date().getHours();
      $('#greeting').textContent = (h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening') + (name ? ', ' + name : '');
      $('#acc-name').value = name || ''; $('#acc-email').value = s.profile.email || ''; $('#acc-mail').value = s.profile.mail_provider || 'default';
      $('#acc-city').value = s.profile.city || ''; $('#acc-units').value = s.profile.units || 'metric';
      $('#computer-info').textContent = s.computer.system + (s.computer.name ? ' · ' + s.computer.name : '');
    } catch (e) { setPill({ ready: false, provider: 'engine' }); }
  }

  async function loadBrain() {
    const box = $('#brain-info'); box.textContent = 'Checking…';
    try {
      const b = await api('/pp/api/brain'); state.brain = b; setPill(b);
      const role = b.role === 'testing' ? 'Testing brain: free, private, runs on this computer.' : 'Production brain: runs in the cloud.';
      box.innerHTML = '<p><b>' + esc(b.provider) + '</b> · ' + esc(b.model || 'default model') + '</p><p>' + esc(role) + '</p><p>' + (b.ready ? '✅ ' : '⚠️ ') + esc(b.message || b.status) + '</p><p class="tiny">' + (b.vision ? 'Can read pictures you attach.' : 'Cannot read attached pictures with this brain.') + '</p>';
      const models = b.installed_models || [];
      $('#brain-models').hidden = b.provider !== 'ollama';
      fillBrainExtras(b);
      $('#brain-model-list').innerHTML = models.length ? models.map((m) => '<li>' + esc(m) + (m === b.model ? ' ✓ in use' : '') + '</li>').join('') : '<li>No models found. Is Ollama running?</li>';
    } catch (e) { box.textContent = 'Could not check the brain.'; }
  }


  // ---------- badge, toast ----------
  function updateBadge() {
    const total = (state.recurring || 0) + (state.headsup || 0);
    const badge = $('#bubble-badge'), nav = $('#nav-count');
    badge.hidden = !total; badge.textContent = total;
    const n = state.recurring || 0; nav.hidden = !n; nav.textContent = n;
  }
  let toastTimer = null;
  function toast(text) {
    const t = $('#toast'); t.textContent = text; t.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, 6000);
  }
  function listItem(title, sub, onDelete, label) {
    const row = document.createElement('div'); row.className = 'item';
    const t = document.createElement('div'); t.className = 't'; t.textContent = title;
    if (sub) { const sm = document.createElement('small'); sm.textContent = sub; t.appendChild(sm); }
    row.appendChild(t);
    if (onDelete) { const b = document.createElement('button'); b.className = 'del'; b.type = 'button'; b.textContent = '✕'; b.setAttribute('aria-label', label || 'Delete'); b.onclick = onDelete; row.appendChild(b); }
    return row;
  }

  // ---------- heads-up ----------
  async function loadHeadsUp() {
    let d; try { d = await api('/pp/api/heads-up'); } catch (e) { return; }
    state.headsup = d.items.length; updateBadge();
    const card = $('#headsup'), box = $('#headsup-list');
    card.hidden = !d.items.length; box.innerHTML = '';
    d.items.forEach((i) => {
      const row = document.createElement('div'); row.className = 'row';
      const dot = document.createElement('span'); dot.className = 'dot ' + (i.level === 'warn' ? 'bad' : 'warn');
      const t = document.createElement('div'); t.className = 't'; t.textContent = i.title;
      const sm = document.createElement('small'); sm.textContent = i.detail; t.appendChild(sm);
      const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Ask Pingpal';
      b.onclick = () => { go('chat'); send(i.ask_prompt); };
      row.append(dot, t, b); box.appendChild(row);
    });
  }

  // ---------- my reminders ----------
  async function loadMyReminders() {
    const box = $('#my-reminders'); let d;
    try { d = await api('/pp/api/my-reminders'); } catch (e) { return; }
    box.innerHTML = '';
    if (!d.reminders.length) { box.innerHTML = '<div class="empty">No reminders yet.</div>'; return; }
    d.reminders.forEach((r) => box.appendChild(listItem(r.text, (r.delivered ? 'Done · ' : 'Due ') + when(r.due_utc) + (r.repeat && r.repeat !== 'none' ? ' · repeats ' + ({ daily: 'every day', weekdays: 'every weekday', weekly: 'every week', monthly: 'every month' }[r.repeat] || r.repeat) : ''), async () => { await api('/pp/api/my-reminders/' + r.id, { method: 'DELETE' }); loadMyReminders(); }, 'Delete reminder')));
  }
  async function pollDue() {
    let d; try { d = await api('/pp/api/reminders/due'); } catch (e) { return; }
    d.due.forEach((r) => {
      const el = addMessage('bot', '⏰ **Reminder:** ' + r.text); el.classList.add('reminder');
      toast('⏰ ' + r.text);
      if (state.mode === 'bubble') setMode('panel');
    });
    if (d.due.length) loadMyReminders();
  }

  window.ppPollDue = pollDue;                 // the desktop shell calls this the moment a reminder is due

  // ---------- briefing, focus, routines, notes ----------
  async function loadRoutines() {
    let d; try { d = await api('/pp/api/routines'); } catch (e) { return; }
    const box = $('#routines-list'); box.innerHTML = '';
    if (!d.routines.length) { box.innerHTML = '<div class="empty">No routines yet.</div>'; return; }
    d.routines.forEach((r) => box.appendChild(listItem(r.name, 'Opens ' + r.apps.join(', '), async () => { await api('/pp/api/routines/' + r.id, { method: 'DELETE' }); loadRoutines(); }, 'Delete routine ' + r.name)));
  }
  async function loadNotes() {
    const box = $('#notes-list'); let d;
    try { d = await api('/pp/api/notes'); } catch (e) { return; }
    box.innerHTML = '';
    if (!d.notes.length) { box.innerHTML = '<div class="empty">No notes yet.</div>'; return; }
    d.notes.forEach((n) => box.appendChild(listItem(n.text, when(n.created.replace(' ', 'T') + 'Z'), async () => { await api('/pp/api/notes/' + n.id, { method: 'DELETE' }); loadNotes(); }, 'Delete note')));
  }

  // ---------- contacts ----------
  async function loadContacts() {
    const box = $('#contacts-list'); let d;
    try { d = await api('/pp/api/contacts'); } catch (e) { return; }
    box.innerHTML = '';
    if (!d.contacts.length) { box.innerHTML = '<div class="empty">No contacts yet. Add the people you email most.</div>'; return; }
    d.contacts.forEach((c) => box.appendChild(listItem(c.name + (c.nickname ? ' (' + c.nickname + ')' : ''), c.email, async () => { await api('/pp/api/contacts/' + c.id, { method: 'DELETE' }); loadContacts(); }, 'Delete contact')));
  }

  // ---------- company notes ----------
  async function loadDocs() {
    const box = $('#docs-list'); let d;
    try { d = await api('/pp/api/company-help'); } catch (e) { return; }
    box.innerHTML = '';
    if (!d.docs.length) { box.innerHTML = '<div class="empty">No notes yet.</div>'; return; }
    d.docs.forEach((x) => box.appendChild(listItem(x.title, x.chars + ' characters', async () => { await api('/pp/api/company-help/' + x.id, { method: 'DELETE' }); loadDocs(); }, 'Delete notes')));
  }

  // ---------- start at login ----------
  async function loadAutostart() {
    try { const d = await api('/pp/api/autostart'); $('#autostart').checked = !!d.enabled; } catch (e) { /* ignore */ }
  }

  // ---------- Claude / Ollama switch ----------
  function fillBrainExtras(b) {
    const sel = $('#claude-model');
    if (!sel.options.length && b.claude_models) b.claude_models.forEach((m) => { const o = document.createElement('option'); o.value = m.id; o.textContent = m.label; sel.appendChild(o); });
    $('#claude-limits').textContent = 'Pingpal stops after ' + b.daily_limit + ' messages a day (change FREE_DAILY_AI_MESSAGES in .env). That is a safety net, not a billing cap, so set a spending limit with Anthropic too.';
    $('#claude-key').placeholder = b.api_key_saved ? 'A key is already saved. Leave blank to reuse it.' : 'sk-ant-…';
    $('#claude-go').textContent = b.provider === 'anthropic' ? 'Update Claude settings' : 'Switch to Claude';
    $('#ollama-go').hidden = b.provider === 'ollama';
  }

  // ---------- privacy ----------
  let consentShown = false;
  function showConsent(on) {
    const el = $('#consent'); if (!el || WINDOW_ROLE === 'widget' && state.mode === 'bubble') return;
    if (on && !consentShown) { el.hidden = false; consentShown = true; $('#consent-yes').focus(); if (state.mode === 'bubble') setMode('panel'); }
    if (!on) { el.hidden = true; consentShown = false; }
  }
  async function loadPrivacy() {
    try {
      const ac = await api('/pp/api/access'); $('#ac-fix').value = ac.fix_mode;
      $('#ac-fix').onchange = async () => { try { await api('/pp/api/access', { method: 'POST', body: JSON.stringify({ fix_mode: $('#ac-fix').value }) }); $('#ac-msg').textContent = 'Saved.'; } catch (e) { $('#ac-msg').textContent = 'Could not save.'; } };
    } catch (e) { /* older server */ }
    let d; try { d = await api('/pp/api/privacy'); } catch (e) { return; }
    $('#pv-consent').checked = d.consent_given; $('#pv-images').checked = d.send_images; $('#pv-images').disabled = !d.consent_given;
    $('#pv-retention').value = String(d.retention_days);
    $('#pv-status').textContent = d.test_mode ? 'TEST BUILD: the agreement step is skipped for testing. It must be switched back on before real users.' : d.cloud_brain ? (d.consent_given ? 'Your messages are processed by our AI provider, Anthropic, because you allowed it' + (d.consent_at ? ' on ' + when(d.consent_at) : '') + '.' : 'Pingpal is waiting for your OK before it can answer. Turn it on below.') : 'Nothing is sent out of this computer.';
    const s = d.stored; $('#pv-stored').textContent = s.messages + ' chat messages, ' + s.actions + ' logged actions, ' + s.contacts + ' contacts, ' + s.company_notes + ' company notes, ' + s.reminders + ' reminders, ' + s.notes + ' notes, ' + s.pictures + ' pictures (pictures are removed after 24 hours).';
    try {
      const a = await api('/pp/api/audit?limit=60');
      $('#pv-audit').innerHTML = a.entries.length ? a.entries.map((e) => rowHtml(e.success ? '' : 'bad', e.summary || e.label, when(e.when) + ' · ' + e.how + (e.success ? '' : ' · didn\'t work') + (e.undo_hint ? ' · ' + e.undo_hint : ''))).join('') : '<div class="empty">Nothing yet.</div>';
    } catch (e) { /* leave as is */ }
  }
  async function savePrivacy(path, body, msgEl) {
    const d = await api(path, { method: 'POST', body: JSON.stringify(body) });
    if (msgEl) msgEl.textContent = d.success ? 'Saved ✓' : (d.error || 'Could not save.');
    loadPrivacy(); loadState(); return d;
  }
  async function wipe(scope) {
    const msg = $('#pv-del-msg');
    const d = await api('/pp/api/privacy/delete', { method: 'POST', body: JSON.stringify({ scope, confirm: $('#pv-confirm').value }) });
    msg.textContent = d.success ? 'Deleted ✓' : (d.error || 'Could not delete.');
    if (d.success) { $('#pv-confirm').value = ''; $('#messages').innerHTML = ''; loadPrivacy(); loadState(); refreshAll(); }
  }

  function refreshAll() { loadState(); loadReminders(); loadHeadsUp(); if (state.mode === 'app' && state.page === 'fixes') loadFixes(); }

  // ---------- wiring ----------
  $$('.nav-item').forEach((b) => b.addEventListener('click', () => go(b.dataset.page)));
  $$('[data-say]').forEach((b) => b.addEventListener('click', () => { go('chat'); send(b.dataset.say); }));
  $('#bubble').addEventListener('click', () => setMode('panel'));
  // Back to the welcome page (keeps the window type, drops view=app so the hero page shows).
  function goWelcome() { const q = new URLSearchParams(location.search); q.delete('view'); location.href = '/' + (q.toString() ? '?' + q.toString() : ''); }
  const welcomeBtn = document.getElementById('nav-welcome'); if (welcomeBtn) welcomeBtn.addEventListener('click', goWelcome);
  const brandHome = document.getElementById('brand-home'); if (brandHome) brandHome.addEventListener('click', goWelcome);
  $('#btn-min').addEventListener('click', () => { const a = (window.pywebview && window.pywebview.api) || null; if (WINDOW_ROLE === 'widget' && a) a.minimize(); else setMode('bubble'); });
  const closeBtn = document.getElementById('btn-close');
  if (closeBtn && WINDOW_ROLE === 'widget') closeBtn.hidden = false;
  if (closeBtn) closeBtn.addEventListener('click', () => { const a = (window.pywebview && window.pywebview.api) || null; if (a) a.quit(); });

  // ---------- side widget: hover opens a small bar of options; leaving closes it again ----------
  const nativeApi = () => (window.pywebview && window.pywebview.api) || null;
  let hoverIn = null, hoverOut = null, hoverIdle = null;
  function armIdleClose() { clearTimeout(hoverIdle); hoverIdle = setTimeout(() => { if (state.mode === 'hover') setMode('bubble'); }, 4000); }
  if (WINDOW_ROLE === 'widget') {
    $('#bubble').addEventListener('mouseenter', () => { clearTimeout(hoverOut); hoverIn = setTimeout(() => { if (state.mode === 'bubble') { setMode('hover'); armIdleClose(); } }, 120); });
    $('#bubble').addEventListener('mouseleave', () => clearTimeout(hoverIn));
    const bar = $('#hoverbar');
    bar.addEventListener('mouseenter', () => { clearTimeout(hoverOut); clearTimeout(hoverIdle); });
    bar.addEventListener('mousemove', () => { clearTimeout(hoverOut); armIdleClose(); });
    bar.addEventListener('mouseleave', () => { clearTimeout(hoverIdle); hoverOut = setTimeout(() => { if (state.mode === 'hover') setMode('bubble'); }, 450); });
    $('#hb-chat').addEventListener('click', () => { clearTimeout(hoverIdle); setMode('panel'); });
    $('#hb-max').addEventListener('click', () => { clearTimeout(hoverIdle); const a = nativeApi(); if (a) a.set_mode('app'); else setMode('panel'); });
    $('#hb-min').addEventListener('click', () => { clearTimeout(hoverIdle); const a = nativeApi(); if (a) a.minimize(); else setMode('bubble'); });
    $('#hb-exit').addEventListener('click', () => { const a = nativeApi(); if (a) a.quit(); });
  }
  $('#btn-newchat').addEventListener('click', () => {
    state.sessionId = crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2);
    store.set('pp_session', state.sessionId);
    $('#messages').innerHTML = '';
    addMessage('bot', 'Fresh start. What can I help with?');
    $('#input').focus();
  });
  $('#btn-ideas').addEventListener('click', () => go('ideas'));
  $('#btn-fixes').addEventListener('click', () => go('fixes'));
  $('#btn-expand').addEventListener('click', () => { const a = nativeApi(); if (WINDOW_ROLE === 'widget' && a) a.set_mode('app'); else setMode('app'); });
  $('#composer').addEventListener('submit', (e) => { e.preventDefault(); const t = $('#input'); const v = t.value; t.value = ''; t.style.height = 'auto'; send(v); });
  $('#input').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('#composer').requestSubmit(); } });
  $('#input').addEventListener('input', (e) => { e.target.style.height = 'auto'; e.target.style.height = Math.min(e.target.scrollHeight, 160) + 'px'; });
  $('#btn-attach').addEventListener('click', () => $('#file').click());
  $('#file').addEventListener('change', (e) => { attach(e.target.files[0]); e.target.value = ''; });
  $('#attach-remove').addEventListener('click', () => clearAttachment());
  $('#acc-save').addEventListener('click', async () => {
    const msg = $('#acc-msg'); msg.textContent = 'Saving…';
    const d = await api('/pp/api/profile', { method: 'POST', body: JSON.stringify({ display_name: $('#acc-name').value, email: $('#acc-email').value, mail_provider: $('#acc-mail').value, city: $('#acc-city').value, units: $('#acc-units').value }) });
    msg.textContent = d.success ? 'Saved ✓' : (d.error || 'Could not save.'); if (d.success) loadState();
  });
  $('#brain-test').addEventListener('click', async () => {
    const msg = $('#brain-msg'); msg.textContent = 'Checking… (this can take a few seconds)';
    try { const d = await api('/pp/api/brain/test', { method: 'POST', body: '{}' });
      msg.textContent = d.success ? '✅ It answered in ' + d.seconds + 's: “' + d.reply + '”' : '⚠️ ' + (d.error || 'No answer.'); } catch (e) { msg.textContent = '⚠️ Could not reach the engine.'; }
  });


  $('#home-ask').addEventListener('submit', (e) => { e.preventDefault(); const v = $('#home-input').value; $('#home-input').value = ''; if (v.trim()) { go('chat'); send(v); } });
  $('#see-ideas').addEventListener('click', (e) => { e.preventDefault(); go('ideas'); });
  $('#routine-form').addEventListener('submit', async (e) => {
    e.preventDefault(); const msg = $('#rt-msg');
    const d = await api('/pp/api/routines', { method: 'POST', body: JSON.stringify({ name: $('#rt-name').value, apps: $('#rt-apps').value }) });
    msg.textContent = d.success ? 'Saved ✓' : (d.error || 'Could not save.');
    if (d.success) { $('#routine-form').reset(); loadRoutines(); }
  });
  $('#note-form').addEventListener('submit', async (e) => {
    e.preventDefault(); const msg = $('#note-msg');
    const d = await api('/pp/api/notes', { method: 'POST', body: JSON.stringify({ text: $('#note-text').value }) });
    msg.textContent = d.success ? 'Saved ✓' : (d.error || 'Could not save.');
    if (d.success) { $('#note-text').value = ''; loadNotes(); }
  });
  $('#rem-form').addEventListener('submit', async (e) => {
    e.preventDefault(); const msg = $('#rem-msg');
    const d = await api('/pp/api/my-reminders', { method: 'POST', body: JSON.stringify({ text: $('#rem-text').value, at: $('#rem-when').value, repeat: $('#rem-repeat').value }) });
    msg.textContent = d.success ? 'Saved ✓' : (d.error || 'Could not save.');
    if (d.success) { $('#rem-text').value = ''; loadMyReminders(); }
  });
  $('#contact-form').addEventListener('submit', async (e) => {
    e.preventDefault(); const msg = $('#ct-msg');
    const d = await api('/pp/api/contacts', { method: 'POST', body: JSON.stringify({ name: $('#ct-name').value, nickname: $('#ct-nick').value, email: $('#ct-email').value }) });
    msg.textContent = d.success ? 'Added ✓' : (d.error || 'Could not add.');
    if (d.success) { $('#contact-form').reset(); loadContacts(); }
  });
  $('#doc-pick').addEventListener('click', () => $('#doc-file').click());
  $('#doc-file').addEventListener('change', (e) => {
    const f = e.target.files[0]; e.target.value = ''; if (!f) return;
    if (f.size > 100000) { $('#doc-msg').textContent = 'That file is too big (limit about 100 KB). Split it into smaller notes.'; return; }
    const r = new FileReader();
    r.onload = () => { $('#doc-text').value = String(r.result || ''); if (!$('#doc-title').value) $('#doc-title').value = f.name.replace(/\.[^.]+$/, ''); };
    r.readAsText(f);
  });
  $('#doc-form').addEventListener('submit', async (e) => {
    e.preventDefault(); const msg = $('#doc-msg');
    const d = await api('/pp/api/company-help', { method: 'POST', body: JSON.stringify({ title: $('#doc-title').value, text: $('#doc-text').value }) });
    msg.textContent = d.success ? 'Saved ✓ Pingpal can use these notes now.' : (d.error || 'Could not save.');
    if (d.success) { $('#doc-form').reset(); loadDocs(); }
  });
  $('#autostart').addEventListener('change', async (e) => {
    const msg = $('#autostart-msg'); msg.textContent = '…';
    const d = await api('/pp/api/autostart', { method: 'POST', body: JSON.stringify({ enabled: e.target.checked }) });
    msg.textContent = d.message || d.error || ''; if (!d.success) e.target.checked = !e.target.checked;
  });
  $('#claude-go').addEventListener('click', async () => {
    const msg = $('#claude-msg'); msg.textContent = 'Connecting to Claude… (this sends one tiny test message)';
    const d = await api('/pp/api/brain/use-claude', { method: 'POST', body: JSON.stringify({ api_key: $('#claude-key').value, model: $('#claude-model').value, accept_cost: $('#claude-accept').checked, allow_images: $('#claude-images').checked, offline_fallback: true }) });
    msg.textContent = (d.success ? '✅ ' : '⚠️ ') + (d.message || d.error || '');
    if (d.success) { $('#claude-key').value = ''; $('#claude-accept').checked = false; loadBrain(); loadState(); }
  });
  $('#pv-consent').addEventListener('change', (e) => savePrivacy('/pp/api/privacy/consent', { allow: e.target.checked }, $('#pv-msg')));
  $('#pv-images').addEventListener('change', (e) => savePrivacy('/pp/api/privacy/settings', { send_images: e.target.checked }, $('#pv-msg')));
  $('#pv-retention').addEventListener('change', (e) => savePrivacy('/pp/api/privacy/settings', { retention_days: parseInt(e.target.value, 10) }, $('#pv-msg')));
  $('#pv-del-history').addEventListener('click', () => wipe('history'));
  $('#pv-del-all').addEventListener('click', () => wipe('everything'));
  $('#consent-yes').addEventListener('click', async () => { await api('/pp/api/privacy/consent', { method: 'POST', body: JSON.stringify({ allow: true, send_images: $('#consent-images').checked }) }); showConsent(false); loadState(); toast('Saved. You can change this on the Privacy page.'); });
  $('#consent-no').addEventListener('click', () => { $('#consent').hidden = true; consentShown = false; toast('OK. Pingpal will give simple offline help until you allow it.'); });
  $('#ollama-go').addEventListener('click', async () => {
    const msg = $('#claude-msg');
    const d = await api('/pp/api/brain/use-ollama', { method: 'POST', body: '{}' });
    msg.textContent = (d.success ? '✅ ' : '⚠️ ') + (d.message || d.error || '');
    if (d.success) { loadBrain(); loadState(); }
  });
  // paste or drop a screenshot into the chat
  document.addEventListener('paste', (e) => {
    const files = (e.clipboardData && e.clipboardData.files) || [];
    const img = Array.from(files).find((f) => f.type.startsWith('image/'));
    if (img && $('#page-chat').offsetParent !== null) { e.preventDefault(); attach(img); }
  });
  ['dragenter', 'dragover'].forEach((ev) => document.addEventListener(ev, (e) => { if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) { e.preventDefault(); document.body.classList.add('drag'); } }));
  ['dragleave', 'drop'].forEach((ev) => document.addEventListener(ev, () => document.body.classList.remove('drag')));
  document.addEventListener('drop', (e) => {
    const img = e.dataTransfer && Array.from(e.dataTransfer.files || []).find((f) => f.type.startsWith('image/'));
    if (img) { e.preventDefault(); if (state.mode === 'app') go('chat'); attach(img); }
  });
  // keyboard: Esc tucks the chat away, Ctrl/Cmd+K jumps to the message box
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && state.mode === 'panel') setMode('bubble');
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); if (state.mode === 'bubble') setMode('panel'); else if (state.mode === 'app') go('chat'); $('#input').focus(); }
  });

  if (NATIVE) { const q = $('#btn-quit'); q.hidden = false; q.addEventListener('click', () => { if (window.pywebview && window.pywebview.api) window.pywebview.api.quit(); }); }

  // ---------- start ----------
  let startMode = WINDOW_ROLE === 'widget' ? (params.get('mode') || 'bubble') : WINDOW_ROLE === 'app' ? 'app' : (params.get('mode') || store.get('pp_mode', 'app'));
  if (!['bubble', 'panel', 'app'].includes(startMode)) startMode = 'app';
  go('home');
  loadHistory();
  setMode(startMode, true);
  refreshAll();
  setInterval(() => { if (document.visibilityState === 'visible') { loadReminders(); loadHeadsUp(); } }, 5 * 60 * 1000);
  setInterval(pollDue, 20 * 1000);
  pollDue();
})();
