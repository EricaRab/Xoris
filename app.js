/**
 * XORIS — ATS Checker Frontend
 * Adds: Auth (register/login/logout), History panel, Save analysis
 * Fixes: Ollama status detection, async analysis flow
 */

const API_BASE = window.location.origin.startsWith('http')
  ? window.location.origin
  : 'http://localhost:8000';

// ─── App State ───────────────────────────────────────────────────────────────
const state = {
  cvFiles: [],
  jdFile: null,
  jdText: '',
  jobTitle: '',
  department: '',
  experienceLevel: '',
  jdMode: 'text',
  ollamaAvailable: false,
  rankingData: null,
  detailData: null,
  selectedIndex: 0,
  mode: 'empty',
  // Auth
  token: localStorage.getItem('xoris_token') || null,
  username: localStorage.getItem('xoris_username') || null,
};

// ─── Utilities ───────────────────────────────────────────────────────────────
const $ = (id) => document.getElementById(id);
const $$ = (sel) => document.querySelectorAll(sel);
const show = (el) => el && el.classList.remove('hidden');
const hide = (el) => el && el.classList.add('hidden');
const formatBytes = (b) => b < 1024 ? b + ' B' : b < 1048576 ? (b/1024).toFixed(1)+' KB' : (b/1048576).toFixed(2)+' MB';
const escapeHTML = (s) => s == null ? '' : String(s)
  .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
  .replace(/"/g,'&quot;').replace(/'/g,'&#039;');

function refreshIcons() { if (window.lucide) lucide.createIcons(); }

function rankBadgeClasses(rank) {
  if (rank === 1) return 'bg-gradient-to-br from-amber-100 to-orange-100 text-amber-700 ring-2 ring-amber-300/30';
  if (rank === 2) return 'bg-gradient-to-br from-slate-100 to-gray-100 text-slate-700 ring-2 ring-slate-300/30';
  if (rank === 3) return 'bg-gradient-to-br from-orange-100 to-amber-50 text-orange-700 ring-2 ring-orange-300/30';
  return 'bg-gray-100 text-gray-500';
}
function matchLabelStyle(label) {
  const map = {
    'Strong Match':   'bg-success/10 text-success border-success/20',
    'Good Match':     'bg-brand-sky/10 text-brand-sky border-brand-sky/20',
    'Moderate Match': 'bg-warning/10 text-warning border-warning/20',
    'Weak Match':     'bg-error/10 text-error border-error/20',
  };
  return map[label] || map['Moderate Match'];
}

// ─── Auth helpers ─────────────────────────────────────────────────────────────
function authHeaders() {
  return state.token ? { 'Authorization': `Bearer ${state.token}` } : {};
}

function setLoggedIn(token, username) {
  state.token = token;
  state.username = username;
  localStorage.setItem('xoris_token', token);
  localStorage.setItem('xoris_username', username);
  hide($('auth-buttons'));
  show($('user-zone'));
  $('user-name').textContent = username;
  // Show save button
  show($('btn-save-analysis'));
}

function setLoggedOut(showMessage = false) {
  state.token = null;
  state.username = null;
  localStorage.removeItem('xoris_token');
  localStorage.removeItem('xoris_username');
  show($('auth-buttons'));
  hide($('user-zone'));
  hide($('btn-save-analysis'));
  if (showMessage) {
    show($('auth-modal'));
    refreshIcons();
    $('auth-error').textContent = 'Session expirée — veuillez vous reconnecter.';
    show($('auth-error'));
  }
}

// Wrapper fetch qui gère les 401 automatiquement
async function authFetch(url, options = {}) {
  const r = await fetch(url, options);
  if (r.status === 401) {
    setLoggedOut(true);
    throw new Error('Session expirée');
  }
  return r;
}

// Init auth state from localStorage
if (state.token && state.username) {
  setLoggedIn(state.token, state.username);
}

// ─── Auth Modal ───────────────────────────────────────────────────────────────
$('btn-open-auth').addEventListener('click', () => {
  show($('auth-modal'));
  refreshIcons();
});
$('auth-modal-close').addEventListener('click', () => hide($('auth-modal')));
$('auth-modal').addEventListener('click', (e) => { if (e.target === $('auth-modal')) hide($('auth-modal')); });

// Tabs
$$('[data-tab]').forEach(btn => {
  btn.addEventListener('click', () => {
    $$('[data-tab]').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    const tab = btn.getAttribute('data-tab');
    $('tab-login').classList.toggle('hidden', tab !== 'login');
    $('tab-register').classList.toggle('hidden', tab !== 'register');
    hide($('auth-error'));
  });
});

function showAuthError(msg) {
  $('auth-error').textContent = msg;
  show($('auth-error'));
}

$('btn-login').addEventListener('click', async () => {
  const username = $('login-username').value.trim();
  const password = $('login-password').value;
  if (!username || !password) { showAuthError('Please fill in all fields.'); return; }
  try {
    const fd = new FormData();
    fd.append('username', username);
    fd.append('password', password);
    const r = await fetch(`${API_BASE}/api/auth/login`, { method: 'POST', body: fd });
    const data = await r.json();
    if (!r.ok) { showAuthError(data.detail || 'Login failed'); return; }
    setLoggedIn(data.access_token, data.username);
    hide($('auth-modal'));
  } catch (e) { showAuthError('Network error'); }
});

$('btn-register').addEventListener('click', async () => {
  const username = $('reg-username').value.trim();
  const email = $('reg-email').value.trim();
  const password = $('reg-password').value;
  if (!username || !email || !password) { showAuthError('Please fill in all fields.'); return; }
  try {
    const r = await fetch(`${API_BASE}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, email, password }),
    });
    const data = await r.json();
    if (!r.ok) { showAuthError(data.detail || 'Registration failed'); return; }
    setLoggedIn(data.access_token, data.username);
    hide($('auth-modal'));
  } catch (e) { showAuthError('Network error'); }
});

$('btn-logout').addEventListener('click', () => {
  setLoggedOut();
  hide($('history-panel'));
});

// ─── Ollama status ────────────────────────────────────────────────────────────
async function checkOllamaStatus() {
  const pill = $('ollama-pill');
  const text = $('ollama-pill-text');
  // Show "offline" immediately so UI is usable right away
  pill.className = 'ollama-pill offline ml-3';
  text.textContent = 'Checking…';

  try {
    // 4 second timeout max — don't freeze the page
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 4000);
    const r = await fetch(`${API_BASE}/api/health`, { signal: controller.signal });
    clearTimeout(timer);

    const data = await r.json();
    state.ollamaAvailable = data.ollama_available;

    const vs = data.vector_store || {};
    const cvCount = vs.cv_chunks ?? '?';
    const chromaInfo = data.chromadb_ok ? ` · ChromaDB ✓ (${cvCount} chunks)` : ' · ChromaDB ✗';

    if (data.ollama_available) {
      pill.className = 'ollama-pill ok ml-3';
      text.textContent = `Ollama: ${data.ollama_model}`;
      pill.title = data.ollama_message + chromaInfo;
    } else {
      pill.className = 'ollama-pill offline ml-3';
      text.textContent = 'Ollama offline (fallback mode)';
      pill.title = data.ollama_message + chromaInfo;
    }
  } catch (err) {
    pill.className = 'ollama-pill offline ml-3';
    if (err.name === 'AbortError') {
      text.textContent = 'Backend timeout';
      pill.title = `Backend did not respond within 4s — is uvicorn running on ${API_BASE}?`;
    } else {
      text.textContent = 'Backend not reachable';
      pill.title = String(err);
    }
  }
}
// Don't await — let the UI render immediately, check in background
checkOllamaStatus();
setInterval(checkOllamaStatus, 30000);

// ─── History Panel ────────────────────────────────────────────────────────────
$('btn-history').addEventListener('click', () => {
  $('history-panel').classList.add('open');
  loadHistory();
  refreshIcons();
});
$('history-close').addEventListener('click', () => $('history-panel').classList.remove('open'));

async function loadHistory() {
  if (!state.token) return;
  const list = $('history-list');
  list.innerHTML = '<p class="text-sm text-gray-400 text-center p-8">Loading…</p>';
  try {
    const r = await authFetch(`${API_BASE}/api/history/?limit=30`, { headers: authHeaders() });
    if (!r.ok) throw new Error('Failed');
    const items = await r.json();
    if (items.length === 0) {
      list.innerHTML = '<p class="text-sm text-gray-400 text-center p-8">No saved analyses yet.</p>';
      return;
    }
    list.innerHTML = items.map(item => `
      <div class="history-item rounded-xl" data-history-id="${item.id}">
        <div class="flex items-center justify-between mb-1">
          <span class="text-sm font-semibold truncate">${escapeHTML(item.cv_name || 'CV')}</span>
          <span class="text-xs font-bold ${item.overall_score >= 60 ? 'text-success' : 'text-warning'}">${item.overall_score}%</span>
        </div>
        <p class="text-xs text-gray-500 truncate">${escapeHTML(item.job_title || '—')}</p>
        <p class="text-xs text-gray-400 mt-1">${new Date(item.created_at).toLocaleDateString('fr-FR')}</p>
      </div>
    `).join('');
    list.querySelectorAll('[data-history-id]').forEach(el => {
      el.addEventListener('click', () => loadHistoryItem(parseInt(el.getAttribute('data-history-id'))));
    });
  } catch {
    list.innerHTML = '<p class="text-sm text-error text-center p-8">Failed to load history.</p>';
  }
}

async function loadHistoryItem(id) {
  try {
    const r = await authFetch(`${API_BASE}/api/history/${id}`, { headers: authHeaders() });
    const data = await r.json();
    if (data.result) {
      $('history-panel').classList.remove('open');
      state.detailData = { ...data.result, meta: data };
      renderDetailView(state.detailData, false);
    }
  } catch (e) { alert('Failed to load analysis: ' + e.message); }
}

// ─── CV file handling ─────────────────────────────────────────────────────────
function addCVFiles(files) {
  const existing = new Set(state.cvFiles.map(f => f.name));
  for (const f of files) {
    if (!f || existing.has(f.name)) continue;
    if (!f.name.match(/\.(pdf|txt)$/i)) { alert(`Unsupported format: "${f.name}". PDF or TXT only.`); continue; }
    state.cvFiles.push(f);
    existing.add(f.name);
  }
  renderCVList();
  updateRunButton();
}

function renderCVList() {
  const list = $('cv-list');
  const total = state.cvFiles.length;
  if (total === 0) { list.innerHTML = ''; hide($('cv-count-badge')); return; }
  $('cv-count-badge').textContent = `${total} ${total === 1 ? 'file' : 'files'}`;
  show($('cv-count-badge'));
  list.innerHTML = state.cvFiles.map((f, i) => `
    <div class="border border-gray-200 rounded-xl p-3 flex items-center justify-between bg-gray-50/40">
      <div class="flex items-center gap-3">
        <div class="w-9 h-9 rounded-lg bg-white border border-gray-200 flex items-center justify-center">
          <i data-lucide="file-text" class="w-4 h-4 text-brand-sky"></i>
        </div>
        <div>
          <p class="text-sm font-medium">${escapeHTML(f.name)}</p>
          <p class="text-xs text-gray-500">${formatBytes(f.size)}</p>
        </div>
      </div>
      <div class="flex items-center gap-2">
        <span class="px-2.5 py-1 bg-success/10 text-success rounded-full text-xs font-medium">Ready</span>
        <button data-remove="${i}" class="w-7 h-7 rounded-lg hover:bg-white flex items-center justify-center">
          <i data-lucide="x" class="w-3.5 h-3.5 text-gray-500"></i>
        </button>
      </div>
    </div>
  `).join('');
  list.querySelectorAll('[data-remove]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.cvFiles.splice(parseInt(btn.getAttribute('data-remove')), 1);
      renderCVList(); updateRunButton();
    });
  });
  refreshIcons();
}

const cvDropzone = $('cv-dropzone');
['dragenter','dragover'].forEach(e => cvDropzone.addEventListener(e, ev => { ev.preventDefault(); cvDropzone.classList.add('is-dragging'); }));
['dragleave','drop'].forEach(e => cvDropzone.addEventListener(e, ev => { ev.preventDefault(); cvDropzone.classList.remove('is-dragging'); }));
cvDropzone.addEventListener('drop', e => addCVFiles(e.dataTransfer.files));
$('cv-file-input').addEventListener('change', e => { addCVFiles(e.target.files); e.target.value = ''; });

const jdDropzone = $('jd-dropzone');
['dragenter','dragover'].forEach(e => jdDropzone.addEventListener(e, ev => { ev.preventDefault(); jdDropzone.classList.add('is-dragging'); }));
['dragleave','drop'].forEach(e => jdDropzone.addEventListener(e, ev => { ev.preventDefault(); jdDropzone.classList.remove('is-dragging'); }));
jdDropzone.addEventListener('drop', e => { if (e.dataTransfer.files[0]) handleJDFile(e.dataTransfer.files[0]); });
$('jd-file-input').addEventListener('change', e => { if (e.target.files[0]) handleJDFile(e.target.files[0]); });
$('jd-file-remove').addEventListener('click', () => {
  state.jdFile = null;
  $('jd-file-input').value = '';
  hide($('jd-file-preview')); show($('jd-dropzone')); updateRunButton();
});

function handleJDFile(file) {
  if (!file.name.match(/\.(pdf|txt)$/i)) { alert('PDF or TXT only.'); return; }
  state.jdFile = file;
  $('jd-file-name').textContent = file.name;
  $('jd-file-size').textContent = formatBytes(file.size);
  hide($('jd-dropzone')); show($('jd-file-preview'));
  refreshIcons(); updateRunButton();
}

$('jd-mode-text').addEventListener('click', () => switchJDMode('text'));
$('jd-mode-file').addEventListener('click', () => switchJDMode('file'));
function switchJDMode(mode) {
  state.jdMode = mode;
  $('jd-mode-text').classList.toggle('active', mode === 'text');
  $('jd-mode-file').classList.toggle('active', mode === 'file');
  $('jd-text').classList.toggle('hidden', mode !== 'text');
  $('jd-file-section').classList.toggle('hidden', mode !== 'file');
}

function updateRunButton() {
  state.jobTitle = $('job-title').value.trim();
  state.department = $('department').value.trim();
  state.experienceLevel = $('experience-level').value.trim();
  state.jdText = $('jd-text').value.trim();
  const hasCV = state.cvFiles.length > 0;
  const hasJD = state.jdFile || state.jdText;
  const hasMeta = state.jobTitle && state.department && state.experienceLevel;
  const canRun = hasCV && hasJD && hasMeta;
  const btn = $('btn-run-analysis');
  btn.disabled = !canRun;
  btn.classList.toggle('is-enabled', canRun);
  btn.classList.toggle('bg-gray-200', !canRun);
  btn.classList.toggle('text-gray-500', !canRun);
  btn.classList.toggle('cursor-not-allowed', !canRun);
  if (hasJD && hasMeta) show($('jd-complete-badge')); else hide($('jd-complete-badge'));
}
['job-title','department','experience-level','jd-text'].forEach(id => $(id).addEventListener('input', updateRunButton));

// ─── Run Analysis ─────────────────────────────────────────────────────────────
$('btn-run-analysis').addEventListener('click', runAnalysis);

async function runAnalysis() {
  if (state.cvFiles.length === 1) { state.mode = 'single'; await runSingleAnalysis(); }
  else { state.mode = 'multi'; await runMultiAnalysis(); }
}

async function runSingleAnalysis() {
  hide($('empty-state')); hide($('ranking-view')); hide($('detail-view'));
  show($('loading-state'));
  $('loading-title').textContent = 'Analyzing CV…';
  $('loading-detail').textContent = state.ollamaAvailable
    ? 'Running LLM analysis — may take 30-90 seconds…'
    : 'Running fallback analysis (embeddings)…';
  refreshIcons();

  const fd = new FormData();
  if (state.cvFiles[0]) fd.append('cv_file', state.cvFiles[0]);
  if (state.jdFile) fd.append('jd_file', state.jdFile);
  if (state.jdText) fd.append('jd_text', state.jdText);
  fd.append('job_title', state.jobTitle);
  fd.append('department', state.department);
  fd.append('experience_level', state.experienceLevel);
  fd.append('use_llm', 'true');

  // Use auth endpoint if logged in (saves to history)
  const endpoint = state.token ? '/api/analyze-and-save' : '/api/detailed-analyze';
  const headers = state.token ? authHeaders() : {};

  try {
    const r = await (state.token ? authFetch : fetch)(`${API_BASE}${endpoint}`, { method: 'POST', headers, body: fd });
    if (!r.ok) { const err = await r.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${r.status}`); }
    const data = await r.json();
    state.detailData = data;
    state.rankingData = null;
    renderDetailView(data, false);
  } catch (err) {
    hide($('loading-state')); show($('empty-state'));
    alert(`Analysis error: ${err.message}\nMake sure the backend is running on port 8000.`);
  }
}

async function runMultiAnalysis() {
  hide($('empty-state')); hide($('ranking-view')); hide($('detail-view'));
  show($('loading-state'));
  $('loading-title').textContent = `Ranking ${state.cvFiles.length} CVs…`;
  $('loading-detail').textContent = 'Computing cosine similarity scores…';
  refreshIcons();

  const fd = new FormData();
  for (const f of state.cvFiles) fd.append('cv_files', f);
  if (state.jdFile) fd.append('jd_file', state.jdFile);
  if (state.jdText) fd.append('jd_text', state.jdText);
  fd.append('job_title', state.jobTitle);
  fd.append('department', state.department);
  fd.append('experience_level', state.experienceLevel);

  try {
    const r = await fetch(`${API_BASE}/api/rank-cvs`, { method: 'POST', body: fd });
    if (!r.ok) { const err = await r.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${r.status}`); }
    const data = await r.json();
    state.rankingData = data;
    state.selectedIndex = 0;
    renderRankingView(data);
  } catch (err) {
    hide($('loading-state')); show($('empty-state'));
    alert(`Ranking error: ${err.message}`);
  }
}

// ─── Ranking View ─────────────────────────────────────────────────────────────
function renderRankingView(data) {
  hide($('loading-state')); hide($('detail-view')); show($('ranking-view'));
  const stats = data.stats || {};
  const total = stats.total_cvs || 0;
  $('ranking-summary-text').textContent = `${total} CV${total > 1 ? 's' : ''} analyzed for "${data.meta?.job_title || 'this position'}"`;
  $('stat-strong').textContent   = stats.strong_count   || 0;
  $('stat-good').textContent     = stats.good_count     || 0;
  $('stat-moderate').textContent = stats.moderate_count || 0;
  $('stat-weak').textContent     = stats.weak_count     || 0;
  $('ranking-list').innerHTML = (data.results || []).map(cv => renderRankingCard(cv)).join('');
  $$('[data-cv-rank]').forEach(card => {
    card.addEventListener('click', async () => {
      state.selectedIndex = parseInt(card.getAttribute('data-cv-rank')) - 1;
      await loadDetailFromRanking(state.selectedIndex);
    });
  });
  refreshIcons();
  setTimeout(() => $$('.progress-fill-card').forEach(el => el.style.width = el.getAttribute('data-target-width')), 80);
  $('ranking-view').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderRankingCard(cv) {
  const rankClasses = rankBadgeClasses(cv.rank);
  const labelStyle = matchLabelStyle(cv.match_label);
  const qs = cv.quick_stats || {};
  const scores = cv.scores || {};
  const rankIcon = cv.rank === 1 ? '<i data-lucide="trophy" class="w-4 h-4"></i>'
    : cv.rank === 2 ? '<i data-lucide="medal" class="w-4 h-4"></i>'
    : cv.rank === 3 ? '<i data-lucide="award" class="w-4 h-4"></i>' : '';
  return `
    <div data-cv-rank="${cv.rank}" class="ranking-card bg-white border border-gray-200 rounded-2xl p-5 hover:border-brand-sky/50 hover:shadow-lg hover:shadow-brand-sky/5">
      <div class="flex items-center gap-5">
        <div class="flex flex-col items-center gap-1 flex-shrink-0 min-w-[3rem]">
          <div class="w-12 h-12 rounded-full ${rankClasses} flex items-center justify-center font-bold text-base">#${cv.rank}</div>
          ${rankIcon ? `<div class="text-amber-600">${rankIcon}</div>` : ''}
        </div>
        <div class="flex-1 min-w-0">
          <div class="flex items-center justify-between mb-2 flex-wrap gap-2">
            <h4 class="text-base font-semibold truncate">${escapeHTML(cv.name)}</h4>
            <span class="px-2.5 py-1 rounded-full text-xs font-medium border ${labelStyle}">${escapeHTML(cv.match_label)}</span>
          </div>
          <div class="flex items-center gap-3 mb-3">
            <div class="flex-1 h-2 bg-gray-100 rounded-full overflow-hidden">
              <div class="h-full gradient-brand rounded-full progress-fill-card" style="width:0%" data-target-width="${cv.overall_score}%"></div>
            </div>
            <span class="text-lg font-bold gradient-text whitespace-nowrap">${cv.overall_score}%</span>
          </div>
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            ${renderMiniScore('Skills', scores.skills_match)}
            ${renderMiniScore('Experience', scores.experience_match)}
            ${renderMiniScore('Education', scores.education_match)}
            ${renderMiniScore('Keywords', scores.keyword_match)}
          </div>
          <div class="flex items-center gap-3 text-xs text-gray-500 flex-wrap mt-3">
            <span class="inline-flex items-center gap-1">
              <i data-lucide="check-circle-2" class="w-3 h-3 text-success"></i>
              <strong class="text-success">${qs.matched_count || 0}</strong> matched
            </span>
            <span class="inline-flex items-center gap-1">
              <i data-lucide="x-circle" class="w-3 h-3 text-error"></i>
              <strong class="text-error">${qs.missing_count || 0}</strong> missing
            </span>
          </div>
        </div>
        <div class="flex-shrink-0 hidden sm:block view-details-btn">
          <div class="px-4 py-2 gradient-brand text-white rounded-lg text-sm font-medium flex items-center gap-2">
            View Details<i data-lucide="arrow-right" class="w-4 h-4"></i>
          </div>
        </div>
      </div>
    </div>`;
}

function renderMiniScore(label, value) {
  value = value || 0;
  return `<div class="bg-gray-50 rounded-lg px-2.5 py-1.5">
    <div class="text-gray-500 text-[10px] uppercase tracking-wide">${label}</div>
    <div class="font-semibold">${value}%</div>
  </div>`;
}

// ─── Detail from ranking ──────────────────────────────────────────────────────
async function loadDetailFromRanking(index) {
  const ranking = state.rankingData;
  if (!ranking) return;
  const cv = ranking.results[index];
  hide($('ranking-view')); hide($('detail-view')); show($('loading-state'));
  $('loading-title').textContent = `Analyzing ${cv.name}…`;
  $('loading-detail').textContent = state.ollamaAvailable
    ? 'Running LLM analysis — may take 30-90 seconds…'
    : 'Running fallback analysis…';
  refreshIcons();

  const cvData = ranking._cv_texts.find(c => c.name === cv.name);
  const jdText = ranking._jd_text;

  const fd = new FormData();
  fd.append('cv_text', cvData.text);
  fd.append('cv_name', cv.name);
  fd.append('jd_text', jdText);
  fd.append('job_title', ranking.meta?.job_title || '');
  fd.append('department', ranking.meta?.department || '');
  fd.append('experience_level', ranking.meta?.experience_level || '');
  fd.append('use_llm', 'true');

  const endpoint = state.token ? '/api/analyze-and-save' : '/api/detailed-analyze';
  const headers = state.token ? authHeaders() : {};

  try {
    const r = await (state.token ? authFetch : fetch)(`${API_BASE}${endpoint}`, { method: 'POST', headers, body: fd });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const detailData = await r.json();
    detailData.rank = cv.rank;
    detailData.name = cv.name;
    state.detailData = detailData;
    renderDetailView(detailData, true);
  } catch (err) {
    hide($('loading-state')); show($('ranking-view'));
    alert(`Error: ${err.message}`);
  }
}

// ─── Detail View ──────────────────────────────────────────────────────────────
function renderDetailView(data, fromRanking) {
  hide($('loading-state')); hide($('ranking-view')); show($('detail-view'));
  $('detail-view').classList.add('show');

  $('detail-cv-name').textContent = data.name || data.meta?.cv_name || 'CV Analysis';
  $('detail-cv-rank').textContent = data.rank ? `Rank #${data.rank}` : '';
  $('detail-cv-job').textContent  = data.meta?.job_title ? ` • ${data.meta.job_title}` : '';

  if (fromRanking) {
    show($('detail-nav-buttons'));
    $('back-btn-text').textContent = 'Back to Rankings';
    $('back-btn-bottom-text').textContent = 'Back to Rankings';
    const total = state.rankingData.results.length;
    $('btn-prev-cv').disabled = state.selectedIndex === 0;
    $('btn-next-cv').disabled = state.selectedIndex === total - 1;
    $('btn-prev-cv').classList.toggle('opacity-40', state.selectedIndex === 0);
    $('btn-next-cv').classList.toggle('opacity-40', state.selectedIndex === total - 1);
  } else {
    hide($('detail-nav-buttons'));
    $('back-btn-text').textContent = 'New Analysis';
    $('back-btn-bottom-text').textContent = 'New Analysis';
  }

  data._llm_used === false ? show($('llm-fallback-banner')) : hide($('llm-fallback-banner'));

  renderMatchSummary(data);
  renderAIRecommendation(data);
  renderSkillsMatching(data);
  renderSuggestions(data);
  renderComparisons(data);
  renderKeywords(data);

  // Show save button only when logged in and not already saved
  if (state.token && !data.history_id) show($('btn-save-analysis'));
  else hide($('btn-save-analysis'));

  refreshIcons();
  $('detail-view').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderMatchSummary(data) {
  const score = data.overall_score || 0;
  const circumference = 2 * Math.PI * 56;
  const offset = circumference * (1 - score / 100);
  $('gauge-circle').setAttribute('stroke-dashoffset', circumference);
  setTimeout(() => $('gauge-circle').setAttribute('stroke-dashoffset', offset), 80);
  $('overall-score').textContent = `${score}%`;
  $('match-label').textContent = data.match_label || '—';
  const scores = data.scores || {};
  $$('[data-progress]').forEach(el => {
    const val = scores[el.getAttribute('data-progress')] || 0;
    el.querySelector('.progress-value').textContent = `${val}%`;
    const fill = el.querySelector('.progress-fill');
    fill.style.width = '0%';
    setTimeout(() => fill.style.width = `${val}%`, 100);
  });
}

function renderAIRecommendation(data) {
  const colors = {
    strong:   { bg: 'bg-success/10', text: 'text-success',   icon: 'check-circle-2' },
    good:     { bg: 'bg-brand-sky/10', text: 'text-brand-sky', icon: 'check-circle-2' },
    moderate: { bg: 'bg-warning/10',  text: 'text-warning',   icon: 'alert-triangle' },
    weak:     { bg: 'bg-error/10',    text: 'text-error',     icon: 'x-circle' },
  };
  const c = colors[data.recommendation_class] || colors.good;
  const badge = $('recommendation-badge');
  badge.className = `inline-flex items-center gap-2 px-3 py-1.5 ${c.bg} rounded-full mb-4`;
  badge.innerHTML = `<i data-lucide="${c.icon}" class="w-4 h-4 ${c.text}"></i>
    <span class="text-sm font-medium ${c.text}">${escapeHTML(data.recommendation_status)}</span>`;
  $('recommendation-summary').textContent = data.recommendation_summary || '';
  $('recommendation-bullets').innerHTML = (data.recommendation_bullets || []).map(b => `
    <div class="flex items-start gap-2">
      <i data-lucide="check-circle-2" class="w-4 h-4 text-brand-sky flex-shrink-0 mt-0.5"></i>
      <span class="text-sm text-gray-500">${escapeHTML(b)}</span>
    </div>`).join('');
}

function renderSkillsMatching(data) {
  const groups = [
    { key: 'matched', title: 'Matched Skills',           color: 'success', icon: 'check-circle-2' },
    { key: 'partial', title: 'Partially Matched Skills', color: 'warning', icon: 'alert-circle' },
    { key: 'missing', title: 'Missing Skills',           color: 'error',   icon: 'x-circle' },
  ];
  $('skills-matching').innerHTML = groups.map(g => {
    const skills = (data.skills && data.skills[g.key]) || [];
    return `<div>
      <div class="inline-flex items-center gap-2 px-3 py-1.5 rounded-full mb-3 bg-${g.color}/10 text-${g.color}">
        <i data-lucide="${g.icon}" class="w-4 h-4"></i>
        <span class="text-sm font-medium">${g.title}</span>
        <span class="text-xs font-bold">${skills.length}</span>
      </div>
      <div class="flex flex-wrap gap-2">
        ${skills.map(s => `<span class="px-3 py-1.5 rounded-full text-sm font-medium border bg-${g.color}/10 text-${g.color} border-${g.color}/20">${escapeHTML(s)}</span>`).join('')}
      </div>
      ${skills.length === 0 ? '<p class="text-sm text-gray-500 italic mt-2">None identified.</p>' : ''}
    </div>`;
  }).join('');
}

function renderSuggestions(data) {
  const colors = { High: 'bg-error/10 text-error border-error/20', Medium: 'bg-warning/10 text-warning border-warning/20', Low: 'bg-gray-200 text-gray-500 border-gray-200' };
  $('suggestions-list').innerHTML = (data.suggestions || []).map(s => `
    <div class="border border-gray-200 rounded-lg p-3 hover:border-brand-sky/30">
      <div class="flex items-start justify-between mb-2 gap-2">
        <h4 class="text-sm font-semibold">${escapeHTML(s.title)}</h4>
        <span class="px-2 py-0.5 rounded-full text-xs font-medium border whitespace-nowrap ${colors[s.priority] || colors.Medium}">${s.priority}</span>
      </div>
      <p class="text-xs text-gray-500">${escapeHTML(s.description)}</p>
    </div>`).join('');
}

function renderComparisons(data) {
  const cfg = {
    matched: { icon:'check-circle-2', badge:'bg-success/10 text-success', label:'Matched', border:'border-success/20' },
    partial:  { icon:'alert-circle',   badge:'bg-warning/10 text-warning',  label:'Partial', border:'border-warning/20' },
    missing:  { icon:'x-circle',       badge:'bg-error/10 text-error',      label:'Missing', border:'border-error/20' },
  };
  $('comparison-list').innerHTML = (data.comparisons || []).map(c => {
    const s = cfg[c.status] || cfg.partial;
    return `<div class="border rounded-xl p-4 ${s.border}">
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div><p class="text-xs font-medium text-gray-500 mb-1">Job Requirement</p><p class="text-sm">${escapeHTML(c.requirement)}</p></div>
        <div><p class="text-xs font-medium text-gray-500 mb-1">Candidate Evidence</p><p class="text-sm">${escapeHTML(c.evidence)}</p></div>
      </div>
      <div class="mt-3 pt-3 border-t border-gray-200">
        <div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full ${s.badge}">
          <i data-lucide="${s.icon}" class="w-4 h-4"></i>
          <span class="text-xs font-medium">${s.label}</span>
        </div>
      </div>
    </div>`;
  }).join('');
}

function renderKeywords(data) {
  const fc = {
    Yes:     { icon:'check-circle-2', cls:'bg-success/10 text-success', text:'Yes' },
    No:      { icon:'x-circle',       cls:'bg-error/10 text-error',     text:'No' },
    Partial: { icon:'alert-circle',   cls:'bg-warning/10 text-warning', text:'Partial' },
  };
  const rc = { High:'bg-brand-violet/10 text-brand-violet', Medium:'bg-brand-sky/10 text-brand-sky', Low:'bg-gray-200 text-gray-500' };
  $('keyword-table-body').innerHTML = (data.keywords || []).map(k => {
    const f = fc[k.found] || fc.No;
    return `<tr class="border-b border-gray-200 last:border-0">
      <td class="py-3 px-4 text-sm font-medium">${escapeHTML(k.keyword)}</td>
      <td class="py-3 px-4"><div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full ${f.cls}">
        <i data-lucide="${f.icon}" class="w-3.5 h-3.5"></i><span class="text-xs font-medium">${f.text}</span>
      </div></td>
      <td class="py-3 px-4"><span class="inline-flex px-2.5 py-1 rounded-full text-xs font-medium ${rc[k.relevance] || rc.Low}">${escapeHTML(k.relevance)}</span></td>
      <td class="py-3 px-4 text-sm text-gray-500">${escapeHTML(k.notes)}</td>
    </tr>`;
  }).join('');
}

// ─── Save to history ──────────────────────────────────────────────────────────
$('btn-save-analysis').addEventListener('click', async () => {
  if (!state.detailData || !state.token) return;
  const data = state.detailData;
  const jdText = state.rankingData?._jd_text || state.jdText || '';
  const cvText = state.rankingData?._cv_texts?.find(c => c.name === data.name)?.text || '';
  const fd = new FormData();
  fd.append('cv_text', cvText);
  fd.append('cv_name', data.name || data.meta?.cv_name || 'CV');
  fd.append('jd_text', jdText);
  fd.append('job_title', data.meta?.job_title || '');
  fd.append('department', data.meta?.department || '');
  fd.append('experience_level', data.meta?.experience_level || '');
  fd.append('use_llm', 'false');  // Already have result, no need to re-run LLM
  try {
    const r = await fetch(`${API_BASE}/api/analyze-and-save`, {
      method: 'POST', headers: authHeaders(), body: fd,
    });
    if (r.ok) {
      $('btn-save-analysis').textContent = '✓ Saved';
      $('btn-save-analysis').disabled = true;
    }
  } catch (e) { alert('Save failed: ' + e.message); }
});

// ─── Navigation ───────────────────────────────────────────────────────────────
$('btn-back-to-ranking').addEventListener('click', goBack);
$('btn-back-bottom').addEventListener('click', goBack);

function goBack() {
  hide($('detail-view'));
  $('detail-view').classList.remove('show');
  if (state.mode === 'multi' && state.rankingData) {
    show($('ranking-view'));
    setTimeout(() => $$('.progress-fill-card').forEach(el => el.style.width = el.getAttribute('data-target-width')), 50);
    $('ranking-view').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } else {
    state.detailData = null;
    show($('empty-state'));
    $('try-it-now').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

$('btn-prev-cv').addEventListener('click', async () => {
  if (state.selectedIndex > 0) { state.selectedIndex--; await loadDetailFromRanking(state.selectedIndex); }
});
$('btn-next-cv').addEventListener('click', async () => {
  const total = state.rankingData.results.length;
  if (state.selectedIndex < total - 1) { state.selectedIndex++; await loadDetailFromRanking(state.selectedIndex); }
});

$('btn-download-report').addEventListener('click', () => {
  if (!state.detailData) return;
  const blob = new Blob([JSON.stringify(state.detailData, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `xoris-report-${(state.detailData.name || 'cv').replace(/\.[^.]+$/, '')}.json`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 100);
});

$('btn-clear-all').addEventListener('click', () => {
  state.cvFiles = []; state.jdFile = null; state.jdText = '';
  state.rankingData = null; state.detailData = null; state.selectedIndex = 0; state.mode = 'empty';
  $('cv-file-input').value = ''; $('jd-file-input').value = '';
  $('jd-text').value = ''; $('job-title').value = ''; $('department').value = ''; $('experience-level').value = '';
  hide($('jd-file-preview')); show($('jd-dropzone'));
  hide($('jd-complete-badge')); hide($('ranking-view')); hide($('detail-view')); hide($('loading-state'));
  show($('empty-state'));
  switchJDMode('text');
  renderCVList();
  updateRunButton();
});

updateRunButton();
refreshIcons();
console.log('[XORIS] Frontend ready. Backend:', API_BASE);