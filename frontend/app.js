/**
 * xMatch (XORIS) — Frontend SPA
 * Authentification (inscription / connexion / déconnexion), historique,
 * classement de plusieurs CV et analyse détaillée (embeddings + Ollama optionnel).
 *
 * Toutes les ressources (Tailwind compilé, Lucide, police Inter) sont servies
 * localement : l'interface fonctionne sans connexion Internet.
 */

const API_BASE = window.location.origin.startsWith('http')
  ? window.location.origin
  : 'http://localhost:8000';

// ─── État de l'application ────────────────────────────────────────────────────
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
  currentCvText: '',
  currentJdText: '',
  // Authentification (token stocké dans localStorage)
  token: localStorage.getItem('xoris_token') || null,
  username: localStorage.getItem('xoris_username') || null,
};

// ─── Utilitaires ──────────────────────────────────────────────────────────────
const $ = (id) => document.getElementById(id);
const $$ = (sel) => document.querySelectorAll(sel);
const show = (el) => el && el.classList.remove('hidden');
const hide = (el) => el && el.classList.add('hidden');
const formatBytes = (b) => b < 1024 ? b + ' B' : b < 1048576 ? (b / 1024).toFixed(1) + ' Ko' : (b / 1048576).toFixed(2) + ' Mo';
const escapeHTML = (s) => s == null ? '' : String(s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#039;');

function refreshIcons() { if (window.lucide) lucide.createIcons(); }

// Traduction des libellés normalisés renvoyés par l'API
const MATCH_LABELS = {
  'Strong Match': 'Correspondance forte',
  'Good Match': 'Correspondance bonne',
  'Moderate Match': 'Correspondance moyenne',
  'Weak Match': 'Correspondance faible',
};
const MATCH_LABELS_SHORT = {
  'Strong Match': 'Fort',
  'Good Match': 'Bon',
  'Moderate Match': 'Moyen',
  'Weak Match': 'Faible',
};
const FOUND_LABELS = { Yes: 'Oui', No: 'Non', Partial: 'Partiel' };
const RELEVANCE_LABELS = { High: 'Élevée', Medium: 'Moyenne', Low: 'Faible' };
const PRIORITY_LABELS = { High: 'Haute', Medium: 'Moyenne', Low: 'Faible' };
const STATUS_LABELS = { matched: 'Validé', partial: 'Partiel', missing: 'Manquant' };
const STATUS_ORDER = ['skills_match', 'experience_match', 'education_match', 'keyword_match'];

function rankBadgeClasses(rank) {
  if (rank === 1) return 'bg-gradient-to-br from-amber-100 to-orange-100 text-amber-700 ring-2 ring-amber-300/30';
  if (rank === 2) return 'bg-gradient-to-br from-slate-100 to-gray-100 text-slate-700 ring-2 ring-slate-300/30';
  if (rank === 3) return 'bg-gradient-to-br from-orange-100 to-amber-50 text-orange-700 ring-2 ring-orange-300/30';
  return 'bg-gray-100 text-gray-500';
}
function matchLabelStyle(label) {
  const map = {
    'Strong Match': 'bg-success/10 text-success border-success/20',
    'Good Match': 'bg-brand-sky/10 text-brand-sky border-brand-sky/20',
    'Moderate Match': 'bg-warning/10 text-warning border-warning/20',
    'Weak Match': 'bg-error/10 text-error border-error/20',
  };
  return map[label] || map['Moderate Match'];
}

// ─── Authentification ─────────────────────────────────────────────────────────
function authHeaders() {
  return state.token ? { 'Authorization': `Bearer ${state.token}` } : {};
}

function resetSaveButton() {
  const btn = $('btn-save-analysis');
  if (!btn) return;
  btn.disabled = false;
  btn.classList.remove('opacity-70');
  btn.innerHTML = '<i data-lucide="save" class="w-4 h-4"></i><span id="save-btn-text">Enregistrer dans l\'historique</span>';
}

function setLoggedIn(token, username) {
  state.token = token;
  state.username = username;
  localStorage.setItem('xoris_token', token);
  localStorage.setItem('xoris_username', username);
  hide($('auth-buttons'));
  show($('user-zone'));
  $('user-name').textContent = username;
  if (state.detailData && !state.detailData.history_id) show($('btn-save-analysis'));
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
    showAuthError('Session expirée — veuillez vous reconnecter.');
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

// Restaure la session depuis localStorage au chargement
if (state.token && state.username) {
  setLoggedIn(state.token, state.username);
}

// ─── Modale d'authentification ────────────────────────────────────────────────
function openAuthModal() {
  show($('auth-modal'));
  refreshIcons();
  const first = $('tab-login').classList.contains('hidden') ? $('reg-username') : $('login-username');
  if (first) first.focus();
}
$('btn-open-auth').addEventListener('click', openAuthModal);
$('auth-modal-close').addEventListener('click', () => hide($('auth-modal')));
$('auth-modal').addEventListener('click', (e) => { if (e.target === $('auth-modal')) hide($('auth-modal')); });
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    hide($('auth-modal'));
    $('history-panel').classList.remove('open');
  }
});

// Onglets connexion / inscription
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

async function submitAuth(button, url, options, onError) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = 'Veuillez patienter…';
  try {
    const r = await fetch(url, options);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const detail = Array.isArray(data.detail)
        ? data.detail.map(d => d.msg || '').join(', ')
        : (data.detail || '');
      showAuthError(detail || onError);
      return;
    }
    setLoggedIn(data.access_token, data.username);
    hide($('auth-modal'));
    hide($('auth-error'));
  } catch (e) {
    showAuthError('Serveur injoignable — vérifiez que le backend est lancé.');
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

$('btn-login').addEventListener('click', () => {
  const username = $('login-username').value.trim();
  const password = $('login-password').value;
  if (!username || !password) { showAuthError('Veuillez renseigner tous les champs.'); return; }
  const fd = new FormData();
  fd.append('username', username);
  fd.append('password', password);
  submitAuth($('btn-login'), `${API_BASE}/api/auth/login`, { method: 'POST', body: fd }, 'Connexion impossible.');
});

$('btn-register').addEventListener('click', () => {
  const username = $('reg-username').value.trim();
  const email = $('reg-email').value.trim();
  const password = $('reg-password').value;
  if (!username || !email || !password) { showAuthError('Veuillez renseigner tous les champs.'); return; }
  submitAuth($('btn-register'), `${API_BASE}/api/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, email, password }),
  }, 'Inscription impossible.');
});

// Entrée clavier dans les champs de la modale
['login-username', 'login-password'].forEach(id => $(id).addEventListener('keydown', e => { if (e.key === 'Enter') $('btn-login').click(); }));
['reg-username', 'reg-email', 'reg-password'].forEach(id => $(id).addEventListener('keydown', e => { if (e.key === 'Enter') $('btn-register').click(); }));

$('btn-logout').addEventListener('click', () => {
  setLoggedOut();
  hide($('history-panel'));
});

// ─── Statut Ollama ────────────────────────────────────────────────────────────
async function checkOllamaStatus() {
  const pill = $('ollama-pill');
  const text = $('ollama-pill-text');
  pill.className = 'ollama-pill offline hidden sm:inline-flex';
  text.textContent = 'Vérification…';

  try {
    // 4 secondes maximum — ne fige jamais la page
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 4000);
    const r = await fetch(`${API_BASE}/api/health`, { signal: controller.signal });
    clearTimeout(timer);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);

    const data = await r.json();
    state.ollamaAvailable = data.ollama_available;

    const vs = data.vector_store || {};
    const cvCount = vs.cv_chunks ?? '?';
    const chromaInfo = data.chromadb_ok ? ` · ChromaDB ✓ (${cvCount} chunks)` : ' · ChromaDB ✗';

    if (data.ollama_available) {
      pill.className = 'ollama-pill ok hidden sm:inline-flex';
      text.textContent = `Ollama : ${data.ollama_model}`;
      pill.title = data.ollama_message + chromaInfo;
    } else {
      pill.className = 'ollama-pill offline hidden sm:inline-flex';
      text.textContent = 'Ollama hors ligne — mode règles';
      pill.title = data.ollama_message + chromaInfo;
    }
  } catch (err) {
    pill.className = 'ollama-pill offline hidden sm:inline-flex';
    if (err.name === 'AbortError') {
      text.textContent = 'Serveur lent';
      pill.title = `Le backend n'a pas répondu en 4 s — uvicorn est-il lancé sur ${API_BASE} ?`;
    } else {
      text.textContent = 'Serveur injoignable';
      pill.title = String(err);
    }
  }
}
// Ne pas attendre : l'interface s'affiche immédiatement
checkOllamaStatus();
setInterval(checkOllamaStatus, 120000);

// ─── Panneau historique ───────────────────────────────────────────────────────
$('btn-history').addEventListener('click', () => {
  $('history-panel').classList.add('open');
  loadHistory();
  refreshIcons();
});
$('history-close').addEventListener('click', () => $('history-panel').classList.remove('open'));

async function loadHistory() {
  if (!state.token) return;
  const list = $('history-list');
  list.innerHTML = '<p class="text-sm text-gray-400 text-center p-8">Chargement…</p>';
  try {
    const r = await authFetch(`${API_BASE}/api/history/?limit=30`, { headers: authHeaders() });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const items = await r.json();
    if (items.length === 0) {
      list.innerHTML = '<p class="text-sm text-gray-400 text-center p-8">Aucune analyse enregistrée pour l\'instant.</p>';
      return;
    }
    list.innerHTML = items.map(item => `
      <div class="history-item rounded-xl flex items-start justify-between gap-2" data-history-id="${item.id}">
        <div class="min-w-0 flex-1">
          <div class="flex items-center justify-between mb-1 gap-2">
            <span class="text-sm font-semibold truncate">${escapeHTML(item.cv_name || 'CV')}</span>
            <span class="text-xs font-bold ${item.overall_score >= 60 ? 'text-success' : 'text-warning'}">${item.overall_score}%</span>
          </div>
          <p class="text-xs text-gray-500 truncate">${escapeHTML(item.job_title || '—')}</p>
          <p class="text-xs text-gray-400 mt-1">${new Date(item.created_at).toLocaleDateString('fr-FR')} · ${item.llm_used ? 'LLM' : 'règles'}</p>
        </div>
        <button class="history-delete w-8 h-8 rounded-lg hover:bg-error/10 flex items-center justify-center flex-shrink-0" data-delete-id="${item.id}" title="Supprimer cette analyse" aria-label="Supprimer">
          <i data-lucide="trash-2" class="w-4 h-4 text-gray-400"></i>
        </button>
      </div>
    `).join('');
    list.querySelectorAll('[data-history-id]').forEach(el => {
      el.addEventListener('click', () => loadHistoryItem(parseInt(el.getAttribute('data-history-id'), 10)));
    });
    list.querySelectorAll('[data-delete-id]').forEach(btn => {
      btn.addEventListener('click', (ev) => deleteHistoryItem(parseInt(btn.getAttribute('data-delete-id'), 10), ev));
    });
    refreshIcons();
  } catch (e) {
    if (state.token) list.innerHTML = '<p class="text-sm text-error text-center p-8">Impossible de charger l\'historique.</p>';
  }
}

async function deleteHistoryItem(id, ev) {
  ev.stopPropagation();
  if (!confirm('Supprimer définitivement cette analyse de l\'historique ?')) return;
  try {
    const r = await authFetch(`${API_BASE}/api/history/${id}`, { method: 'DELETE', headers: authHeaders() });
    if (!r.ok && r.status !== 204) throw new Error('HTTP ' + r.status);
    loadHistory();
  } catch (e) {
    alert('Suppression impossible : ' + e.message);
  }
}

async function loadHistoryItem(id) {
  try {
    const r = await authFetch(`${API_BASE}/api/history/${id}`, { headers: authHeaders() });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || 'HTTP ' + r.status);
    if (data.result) {
      $('history-panel').classList.remove('open');
      const result = data.result || {};
      state.detailData = {
        ...result,
        history_id: data.id,
        meta: {
          ...(result.meta || {}),
          cv_name: result.meta?.cv_name || data.cv_name,
          job_title: result.meta?.job_title || data.job_title,
          department: result.meta?.department || data.department,
          experience_level: result.meta?.experience_level || data.experience_level,
        },
      };
      state.mode = 'history';
      state.rankingData = null;
      state.currentCvText = '';
      state.currentJdText = '';
      renderDetailView(state.detailData, false);
    }
  } catch (e) {
    alert('Impossible de charger l\'analyse : ' + e.message);
  }
}

// ─── Gestion des fichiers CV ──────────────────────────────────────────────────
function addCVFiles(files) {
  const existing = new Set(state.cvFiles.map(f => f.name));
  for (const f of files) {
    if (!f || existing.has(f.name)) continue;
    if (!f.name.match(/\.(pdf|txt)$/i)) { alert(`Format non supporté : « ${f.name} ». Formats acceptés : PDF ou TXT.`); continue; }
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
  $('cv-count-badge').textContent = `${total} fichier${total > 1 ? 's' : ''}`;
  show($('cv-count-badge'));
  list.innerHTML = state.cvFiles.map((f, i) => `
    <div class="border border-gray-200 rounded-xl p-3 flex items-center justify-between bg-gray-50/40">
      <div class="flex items-center gap-3 min-w-0">
        <div class="w-9 h-9 rounded-lg bg-white border border-gray-200 flex items-center justify-center flex-shrink-0">
          <i data-lucide="file-text" class="w-4 h-4 text-brand-sky"></i>
        </div>
        <div class="min-w-0">
          <p class="text-sm font-medium truncate">${escapeHTML(f.name)}</p>
          <p class="text-xs text-gray-500">${formatBytes(f.size)}</p>
        </div>
      </div>
      <div class="flex items-center gap-2 flex-shrink-0">
        <span class="px-2.5 py-1 bg-success/10 text-success rounded-full text-xs font-medium">Prêt</span>
        <button data-remove="${i}" class="w-7 h-7 rounded-lg hover:bg-white flex items-center justify-center" aria-label="Retirer ${escapeHTML(f.name)}">
          <i data-lucide="x" class="w-3.5 h-3.5 text-gray-500"></i>
        </button>
      </div>
    </div>
  `).join('');
  list.querySelectorAll('[data-remove]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.cvFiles.splice(parseInt(btn.getAttribute('data-remove'), 10), 1);
      renderCVList(); updateRunButton();
    });
  });
  refreshIcons();
}

const cvDropzone = $('cv-dropzone');
['dragenter', 'dragover'].forEach(ev => cvDropzone.addEventListener(ev, e => { e.preventDefault(); cvDropzone.classList.add('is-dragging'); }));
['dragleave', 'drop'].forEach(ev => cvDropzone.addEventListener(ev, e => { e.preventDefault(); cvDropzone.classList.remove('is-dragging'); }));
cvDropzone.addEventListener('drop', e => addCVFiles(e.dataTransfer.files));
$('cv-file-input').addEventListener('change', e => { addCVFiles(e.target.files); e.target.value = ''; });

const jdDropzone = $('jd-dropzone');
['dragenter', 'dragover'].forEach(ev => jdDropzone.addEventListener(ev, e => { e.preventDefault(); jdDropzone.classList.add('is-dragging'); }));
['dragleave', 'drop'].forEach(ev => jdDropzone.addEventListener(ev, e => { e.preventDefault(); jdDropzone.classList.remove('is-dragging'); }));
jdDropzone.addEventListener('drop', e => { if (e.dataTransfer.files[0]) handleJDFile(e.dataTransfer.files[0]); });
$('jd-file-input').addEventListener('change', e => { if (e.target.files[0]) handleJDFile(e.target.files[0]); e.target.value = ''; });
$('jd-file-remove').addEventListener('click', () => {
  state.jdFile = null;
  $('jd-file-input').value = '';
  hide($('jd-file-preview')); show($('jd-dropzone')); updateRunButton();
});

function handleJDFile(file) {
  if (!file.name.match(/\.(pdf|txt)$/i)) { alert('Format non supporté : PDF ou TXT uniquement.'); return; }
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
  updateRunButton();
}

function updateRunButton() {
  state.jobTitle = $('job-title').value.trim();
  state.department = $('department').value.trim();
  state.experienceLevel = $('experience-level').value.trim();
  state.jdText = $('jd-text').value.trim();
  const hasCV = state.cvFiles.length > 0;
  // En mode fichier, seul le fichier importé compte (le texte collé est ignoré).
  const hasJD = state.jdMode === 'file' ? !!state.jdFile : !!state.jdText;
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
['job-title', 'department', 'experience-level', 'jd-text'].forEach(id => $(id).addEventListener('input', updateRunButton));

// ─── Lancement de l'analyse ───────────────────────────────────────────────────
$('btn-run-analysis').addEventListener('click', runAnalysis);

async function runAnalysis() {
  if (state.cvFiles.length === 1) { state.mode = 'single'; await runSingleAnalysis(); }
  else { state.mode = 'multi'; await runMultiAnalysis(); }
}

function showLoading(title, detail) {
  hide($('empty-state')); hide($('ranking-view')); hide($('detail-view'));
  show($('loading-state'));
  $('loading-title').textContent = title;
  $('loading-detail').textContent = detail;
  refreshIcons();
}

function extractErrorDetail(err) {
  if (!err || typeof err !== 'object') return '';
  if (Array.isArray(err.detail)) return err.detail.map(d => d.msg || '').join(', ');
  return err.detail || '';
}

async function runSingleAnalysis() {
  showLoading(
    'Analyse du CV en cours…',
    state.ollamaAvailable
      ? 'Analyse LLM en cours — cela peut prendre 30 à 90 secondes…'
      : 'Analyse en mode règles (embeddings + compétences)…'
  );

  const fd = new FormData();
  fd.append('cv_file', state.cvFiles[0]);
  if (state.jdMode === 'file' && state.jdFile) fd.append('jd_file', state.jdFile);
  else fd.append('jd_text', state.jdText);
  fd.append('job_title', state.jobTitle);
  fd.append('department', state.department);
  fd.append('experience_level', state.experienceLevel);
  fd.append('use_llm', 'true');

  // Connecté : l'analyse est directement enregistrée dans l'historique
  const endpoint = state.token ? '/api/analyze-and-save' : '/api/detailed-analyze';
  const headers = state.token ? authHeaders() : {};

  try {
    const r = await (state.token ? authFetch : fetch)(`${API_BASE}${endpoint}`, { method: 'POST', headers, body: fd });
    if (!r.ok) { const err = await r.json().catch(() => ({})); throw new Error(extractErrorDetail(err) || `HTTP ${r.status}`); }
    const data = await r.json();
    state.detailData = data;
    state.rankingData = null;
    state.currentCvText = data._cv_text || '';
    state.currentJdText = data._jd_text || state.jdText || '';
    renderDetailView(data, false);
  } catch (err) {
    hide($('loading-state')); show($('empty-state'));
    alert(`Erreur d'analyse : ${err.message}\nVérifiez que le backend est lancé sur le port 8000.`);
  }
}

async function runMultiAnalysis() {
  showLoading(
    `Classement de ${state.cvFiles.length} CV…`,
    'Calcul des scores de similarité cosinus…'
  );

  const fd = new FormData();
  for (const f of state.cvFiles) fd.append('cv_files', f);
  if (state.jdMode === 'file' && state.jdFile) fd.append('jd_file', state.jdFile);
  else fd.append('jd_text', state.jdText);
  fd.append('job_title', state.jobTitle);
  fd.append('department', state.department);
  fd.append('experience_level', state.experienceLevel);

  try {
    const r = await fetch(`${API_BASE}/api/rank-cvs`, { method: 'POST', body: fd });
    if (!r.ok) { const err = await r.json().catch(() => ({})); throw new Error(extractErrorDetail(err) || `HTTP ${r.status}`); }
    const data = await r.json();
    state.rankingData = data;
    state.selectedIndex = 0;
    state.currentJdText = data._jd_text || state.jdText || '';
    renderRankingView(data);
  } catch (err) {
    hide($('loading-state')); show($('empty-state'));
    alert(`Erreur de classement : ${err.message}`);
  }
}

// ─── Vue classement ───────────────────────────────────────────────────────────
function renderRankingView(data) {
  hide($('loading-state')); hide($('detail-view')); show($('ranking-view'));
  const stats = data.stats || {};
  const total = stats.total_cvs || 0;
  const title = data.meta?.job_title || 'ce poste';
  $('ranking-summary-text').textContent = `${total} CV analysé${total > 1 ? 's' : ''} pour « ${title} »`;
  $('stat-strong').textContent = stats.strong_count || 0;
  $('stat-good').textContent = stats.good_count || 0;
  $('stat-moderate').textContent = stats.moderate_count || 0;
  $('stat-weak').textContent = stats.weak_count || 0;
  $('ranking-list').innerHTML = (data.results || []).map(cv => renderRankingCard(cv)).join('');
  $$('[data-cv-rank]').forEach(card => {
    card.addEventListener('click', async () => {
      state.selectedIndex = parseInt(card.getAttribute('data-cv-rank'), 10) - 1;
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
      <div class="flex items-center gap-4 sm:gap-5">
        <div class="flex flex-col items-center gap-1 flex-shrink-0 min-w-[3rem]">
          <div class="w-12 h-12 rounded-full ${rankClasses} flex items-center justify-center font-bold text-base">#${cv.rank}</div>
          ${rankIcon ? `<div class="text-amber-600">${rankIcon}</div>` : ''}
        </div>
        <div class="flex-1 min-w-0">
          <div class="flex items-center justify-between mb-2 flex-wrap gap-2">
            <h4 class="text-base font-semibold truncate">${escapeHTML(cv.name)}</h4>
            <span class="px-2.5 py-1 rounded-full text-xs font-medium border ${labelStyle}">${escapeHTML(MATCH_LABELS_SHORT[cv.match_label] || cv.match_label)}</span>
          </div>
          <div class="flex items-center gap-3 mb-3">
            <div class="flex-1 h-2 bg-gray-100 rounded-full overflow-hidden">
              <div class="h-full gradient-brand rounded-full progress-fill-card" style="width:0%" data-target-width="${cv.overall_score}%"></div>
            </div>
            <span class="text-lg font-bold gradient-text whitespace-nowrap">${cv.overall_score}%</span>
          </div>
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            ${renderMiniScore('Compétences', scores.skills_match)}
            ${renderMiniScore('Expérience', scores.experience_match)}
            ${renderMiniScore('Formation', scores.education_match)}
            ${renderMiniScore('Mots-clés', scores.keyword_match)}
          </div>
          <div class="flex items-center gap-3 text-xs text-gray-500 flex-wrap mt-3">
            <span class="inline-flex items-center gap-1">
              <i data-lucide="check-circle-2" class="w-3 h-3 text-success"></i>
              <strong class="text-success">${qs.matched_count || 0}</strong> compétence${(qs.matched_count || 0) > 1 ? 's' : ''} validée${(qs.matched_count || 0) > 1 ? 's' : ''}
            </span>
            <span class="inline-flex items-center gap-1">
              <i data-lucide="x-circle" class="w-3 h-3 text-error"></i>
              <strong class="text-error">${qs.missing_count || 0}</strong> manquante${(qs.missing_count || 0) > 1 ? 's' : ''}
            </span>
          </div>
        </div>
        <div class="flex-shrink-0 hidden sm:block view-details-btn">
          <div class="px-4 py-2 gradient-brand text-white rounded-lg text-sm font-medium flex items-center gap-2">
            Voir le détail<i data-lucide="arrow-right" class="w-4 h-4"></i>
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

// ─── Détail depuis le classement ──────────────────────────────────────────────
async function loadDetailFromRanking(index) {
  const ranking = state.rankingData;
  if (!ranking) return;
  const cv = ranking.results[index];
  if (!cv) return;
  showLoading(
    `Analyse de ${cv.name}…`,
    state.ollamaAvailable
      ? 'Analyse LLM en cours — cela peut prendre 30 à 90 secondes…'
      : 'Analyse en mode règles (embeddings + compétences)…'
  );

  const cvData = (ranking._cv_texts || []).find(c => c.name === cv.name);
  if (!cvData) { alert('Texte du CV introuvable, relancez le classement.'); hide($('loading-state')); show($('ranking-view')); return; }
  const jdText = ranking._jd_text || '';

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
    if (!r.ok) { const err = await r.json().catch(() => ({})); throw new Error(extractErrorDetail(err) || `HTTP ${r.status}`); }
    const detailData = await r.json();
    detailData.rank = cv.rank;
    detailData.name = cv.name;
    state.detailData = detailData;
    state.currentCvText = detailData._cv_text || cvData.text || '';
    state.currentJdText = detailData._jd_text || jdText || '';
    renderDetailView(detailData, true);
  } catch (err) {
    hide($('loading-state')); show($('ranking-view'));
    alert(`Erreur : ${err.message}`);
  }
}

// ─── Vue détaillée ────────────────────────────────────────────────────────────
function renderDetailView(data, fromRanking) {
  hide($('loading-state')); hide($('ranking-view')); show($('detail-view'));
  $('detail-view').classList.add('show');

  $('detail-cv-name').textContent = data.name || data.meta?.cv_name || 'Analyse du CV';
  $('detail-cv-rank').textContent = data.rank ? `Rang n°${data.rank}` : '';
  $('detail-cv-job').textContent = data.meta?.job_title ? ` • ${data.meta.job_title}` : '';

  if (fromRanking) {
    show($('detail-nav-buttons'));
    $('back-btn-text').textContent = 'Retour au classement';
    $('back-btn-bottom-text').textContent = 'Retour au classement';
    const total = state.rankingData.results.length;
    $('btn-prev-cv').disabled = state.selectedIndex === 0;
    $('btn-next-cv').disabled = state.selectedIndex === total - 1;
    $('btn-prev-cv').classList.toggle('opacity-40', state.selectedIndex === 0);
    $('btn-next-cv').classList.toggle('opacity-40', state.selectedIndex === total - 1);
  } else {
    hide($('detail-nav-buttons'));
    $('back-btn-text').textContent = 'Nouvelle analyse';
    $('back-btn-bottom-text').textContent = 'Nouvelle analyse';
  }

  // Bandeau mode règles si le LLM n'a pas été utilisé
  if (data._llm_used === false) {
    show($('llm-fallback-banner'));
  } else {
    hide($('llm-fallback-banner'));
  }

  renderMatchSummary(data);
  renderAIRecommendation(data);
  renderSkillsMatching(data);
  renderSuggestions(data);
  renderComparisons(data);
  renderKeywords(data);

  // Bouton d'enregistrement : uniquement si connecté et analyse non déjà enregistrée
  if (state.token && !data.history_id) {
    resetSaveButton();
    show($('btn-save-analysis'));
  } else {
    hide($('btn-save-analysis'));
  }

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
  $('match-label').textContent = MATCH_LABELS[data.match_label] || data.match_label || '—';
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
    strong: { bg: 'bg-success/10', text: 'text-success', icon: 'check-circle-2' },
    good: { bg: 'bg-brand-sky/10', text: 'text-brand-sky', icon: 'check-circle-2' },
    moderate: { bg: 'bg-warning/10', text: 'text-warning', icon: 'alert-triangle' },
    weak: { bg: 'bg-error/10', text: 'text-error', icon: 'x-circle' },
  };
  const c = colors[data.recommendation_class] || colors.good;
  const badge = $('recommendation-badge');
  badge.className = `inline-flex items-center gap-2 px-3 py-1.5 ${c.bg} rounded-full mb-4`;
  badge.innerHTML = `<i data-lucide="${c.icon}" class="w-4 h-4 ${c.text}"></i>
    <span class="text-sm font-medium ${c.text}">${escapeHTML(data.recommendation_status || '—')}</span>`;
  $('recommendation-summary').textContent = data.recommendation_summary || '';
  $('recommendation-bullets').innerHTML = (data.recommendation_bullets || []).map(b => `
    <div class="flex items-start gap-2">
      <i data-lucide="check-circle-2" class="w-4 h-4 text-brand-sky flex-shrink-0 mt-0.5"></i>
      <span class="text-sm text-gray-500">${escapeHTML(b)}</span>
    </div>`).join('');
}

function renderSkillsMatching(data) {
  const groups = [
    { key: 'matched', title: 'Compétences validées', color: 'success', icon: 'check-circle-2' },
    { key: 'partial', title: 'Partiellement validées', color: 'warning', icon: 'alert-circle' },
    { key: 'missing', title: 'Compétences manquantes', color: 'error', icon: 'x-circle' },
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
      ${skills.length === 0 ? '<p class="text-sm text-gray-500 italic mt-2">Aucune compétence identifiée.</p>' : ''}
    </div>`;
  }).join('');
}

function renderSuggestions(data) {
  const colors = {
    High: 'bg-error/10 text-error border-error/20',
    Medium: 'bg-warning/10 text-warning border-warning/20',
    Low: 'bg-gray-200 text-gray-500 border-gray-200',
  };
  const suggestions = data.suggestions || [];
  $('suggestions-list').innerHTML = suggestions.length
    ? suggestions.map(s => `
      <div class="border border-gray-200 rounded-lg p-3 hover:border-brand-sky/30">
        <div class="flex items-start justify-between mb-2 gap-2">
          <h4 class="text-sm font-semibold">${escapeHTML(s.title)}</h4>
          <span class="px-2 py-0.5 rounded-full text-xs font-medium border whitespace-nowrap ${colors[s.priority] || colors.Medium}">${PRIORITY_LABELS[s.priority] || s.priority || 'Moyenne'}</span>
        </div>
        <p class="text-xs text-gray-500">${escapeHTML(s.description)}</p>
      </div>`).join('')
    : '<p class="text-sm text-gray-500 italic">Aucune suggestion particulière.</p>';
}

function renderComparisons(data) {
  const cfg = {
    matched: { icon: 'check-circle-2', badge: 'bg-success/10 text-success', border: 'border-success/20' },
    partial: { icon: 'alert-circle', badge: 'bg-warning/10 text-warning', border: 'border-warning/20' },
    missing: { icon: 'x-circle', badge: 'bg-error/10 text-error', border: 'border-error/20' },
  };
  const comparisons = data.comparisons || [];
  if (!comparisons.length) {
    $('comparison-list').innerHTML = '<p class="text-sm text-gray-500 italic">Aucune exigence identifiée dans l\'offre.</p>';
    return;
  }
  $('comparison-list').innerHTML = comparisons.map(c => {
    const s = cfg[c.status] || cfg.partial;
    return `<div class="border rounded-xl p-4 ${s.border}">
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div><p class="text-xs font-medium text-gray-500 mb-1">Exigence de l'offre</p><p class="text-sm">${escapeHTML(c.requirement)}</p></div>
        <div><p class="text-xs font-medium text-gray-500 mb-1">Élément du CV</p><p class="text-sm">${escapeHTML(c.evidence)}</p></div>
      </div>
      <div class="mt-3 pt-3 border-t border-gray-200">
        <div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full ${s.badge}">
          <i data-lucide="${s.icon}" class="w-4 h-4"></i>
          <span class="text-xs font-medium">${STATUS_LABELS[c.status] || 'Partiel'}</span>
        </div>
      </div>
    </div>`;
  }).join('');
}

function renderKeywords(data) {
  const fc = {
    Yes: { icon: 'check-circle-2', cls: 'bg-success/10 text-success' },
    No: { icon: 'x-circle', cls: 'bg-error/10 text-error' },
    Partial: { icon: 'alert-circle', cls: 'bg-warning/10 text-warning' },
  };
  const rc = {
    High: 'bg-brand-violet/10 text-brand-violet',
    Medium: 'bg-brand-sky/10 text-brand-sky',
    Low: 'bg-gray-200 text-gray-500',
  };
  const keywords = data.keywords || [];
  if (!keywords.length) {
    $('keyword-table-body').innerHTML = '<tr><td colspan="4" class="py-4 px-4 text-sm text-gray-500 italic">Aucun mot-clé à afficher.</td></tr>';
    return;
  }
  $('keyword-table-body').innerHTML = keywords.map(k => {
    const f = fc[k.found] || fc.No;
    return `<tr class="border-b border-gray-200 last:border-0">
      <td class="py-3 px-4 text-sm font-medium">${escapeHTML(k.keyword)}</td>
      <td class="py-3 px-4"><div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full ${f.cls}">
        <i data-lucide="${f.icon}" class="w-3.5 h-3.5"></i><span class="text-xs font-medium">${FOUND_LABELS[k.found] || 'Non'}</span>
      </div></td>
      <td class="py-3 px-4"><span class="inline-flex px-2.5 py-1 rounded-full text-xs font-medium ${rc[k.relevance] || rc.Low}">${RELEVANCE_LABELS[k.relevance] || 'Faible'}</span></td>
      <td class="py-3 px-4 text-sm text-gray-500">${escapeHTML(k.notes)}</td>
    </tr>`;
  }).join('');
}

// ─── Enregistrement dans l'historique (sans recalcul) ─────────────────────────
$('btn-save-analysis').addEventListener('click', async () => {
  if (!state.detailData || !state.token) return;
  const data = state.detailData;
  const meta = data.meta || {};
  const btn = $('btn-save-analysis');

  // On transmet le résultat déjà calculé : aucun appel embeddings/LLM supplémentaire.
  const payload = {
    cv_name: data.name || meta.cv_name || 'CV',
    job_title: meta.job_title || '',
    department: meta.department || '',
    experience_level: meta.experience_level || '',
    jd_text: state.currentJdText || '',
    cv_text: state.currentCvText || '',
    result: {
      ...data,
      meta: {
        cv_name: data.name || meta.cv_name || 'CV',
        job_title: meta.job_title || '',
        department: meta.department || '',
        experience_level: meta.experience_level || '',
      },
    },
  };

  btn.disabled = true;
  try {
    const r = await authFetch(`${API_BASE}/api/history/save`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(payload),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      throw new Error(extractErrorDetail(err) || `HTTP ${r.status}`);
    }
    const saved = await r.json();
    state.detailData.history_id = saved.id;
    btn.classList.add('opacity-70');
    btn.innerHTML = '<i data-lucide="check-circle-2" class="w-4 h-4"></i><span>Enregistré</span>';
    refreshIcons();
  } catch (e) {
    btn.disabled = false;
    alert('Échec de l\'enregistrement : ' + e.message);
  }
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
    state.currentCvText = '';
    state.currentJdText = '';
    show($('empty-state'));
    $('try-it-now').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

$('btn-prev-cv').addEventListener('click', async () => {
  if (state.mode === 'multi' && state.selectedIndex > 0) { state.selectedIndex--; await loadDetailFromRanking(state.selectedIndex); }
});
$('btn-next-cv').addEventListener('click', async () => {
  if (state.mode !== 'multi' || !state.rankingData) return;
  const total = state.rankingData.results.length;
  if (state.selectedIndex < total - 1) { state.selectedIndex++; await loadDetailFromRanking(state.selectedIndex); }
});

$('btn-download-report').addEventListener('click', () => {
  if (!state.detailData) return;
  const blob = new Blob([JSON.stringify(state.detailData, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  const base = (state.detailData.name || state.detailData.meta?.cv_name || 'cv').replace(/\.[^.]+$/, '');
  a.download = `xmatch-rapport-${base}.json`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 100);
});

$('btn-clear-all').addEventListener('click', () => {
  state.cvFiles = []; state.jdFile = null; state.jdText = '';
  state.rankingData = null; state.detailData = null; state.selectedIndex = 0; state.mode = 'empty';
  state.currentCvText = ''; state.currentJdText = '';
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
console.log('[xMatch] Frontend prêt. Backend :', API_BASE);
