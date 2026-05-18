



const API_BASE = window.location.origin.startsWith('http')
  ? window.location.origin
  : 'http://localhost:8000';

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
};



const $ = (id) => document.getElementById(id);
const $$ = (sel) => document.querySelectorAll(sel);
const show = (el) => el && el.classList.remove('hidden');
const hide = (el) => el && el.classList.add('hidden');

function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / 1024 / 1024).toFixed(2) + ' MB';
}

function refreshIcons() {
  if (window.lucide) lucide.createIcons();
}

function escapeHTML(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#039;');
}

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



async function checkOllamaStatus() {
  try {
    const r = await fetch(`${API_BASE}/api/health`);
    const data = await r.json();
    state.ollamaAvailable = data.ollama_available;
    const pill = $('ollama-pill');
    const text = $('ollama-pill-text');
    if (data.ollama_available) {
      pill.className = 'ollama-pill ok ml-3';
      text.textContent = `Ollama: ${data.ollama_model}`;
      pill.title = data.ollama_message;
    } else {
      pill.className = 'ollama-pill offline ml-3';
      text.textContent = 'Ollama offline (fallback mode)';
      pill.title = data.ollama_message;
    }
  } catch (err) {
    $('ollama-pill').className = 'ollama-pill offline ml-3';
    $('ollama-pill-text').textContent = 'Backend not reachable';
  }
}
// Await the first check so state.ollamaAvailable is populated before the user
// triggers an analysis (avoids sending use_llm=false on a fast first click).
checkOllamaStatus().then(() => {
  setInterval(checkOllamaStatus, 30000);
});





function addCVFiles(files) {
  const existingNames = new Set(state.cvFiles.map(f => f.name));
  for (const f of files) {
    if (!f) continue;
    if (existingNames.has(f.name)) continue;
    if (!f.name.match(/\.(pdf|txt)$/i)) {
      alert(`Format non supporté pour "${f.name}". PDF ou TXT uniquement.`);
      continue;
    }
    state.cvFiles.push(f);
    existingNames.add(f.name);
  }
  renderCVList();
  updateRunButton();
}

function renderCVList() {
  const list = $('cv-list');
  const items = [
    ...state.cvFiles.map((f, i) => ({
      name: f.name, size: formatBytes(f.size), kind: 'file', idx: i,
    })),
  ];

  const total = items.length;
  if (total === 0) {
    list.innerHTML = '';
    hide($('cv-count-badge'));
    return;
  }
  $('cv-count-badge').textContent = `${total} ${total === 1 ? 'file' : 'files'}`;
  show($('cv-count-badge'));

  list.innerHTML = items.map(item => `
    <div class="border border-gray-200 rounded-xl p-3 flex items-center justify-between bg-gray-50/40">
      <div class="flex items-center gap-3">
        <div class="w-9 h-9 rounded-lg bg-white border border-gray-200 flex items-center justify-center">
          <i data-lucide="file-text" class="w-4 h-4 text-brand-sky"></i>
        </div>
        <div>
          <p class="text-sm font-medium">${escapeHTML(item.name)}</p>
          <p class="text-xs text-gray-500">${item.size}</p>
        </div>
      </div>
      <div class="flex items-center gap-2">
        <span class="px-2.5 py-1 bg-success/10 text-success rounded-full text-xs font-medium">Ready</span>
        <button data-remove-cv="${item.kind}:${item.idx}"
                class="w-7 h-7 rounded-lg hover:bg-white flex items-center justify-center transition-colors">
          <i data-lucide="x" class="w-3.5 h-3.5 text-gray-500"></i>
        </button>
      </div>
    </div>
  `).join('');

  list.querySelectorAll('[data-remove-cv]').forEach(btn => {
    btn.addEventListener('click', () => {
      const [kind, idx] = btn.getAttribute('data-remove-cv').split(':');
      if (kind === 'file') state.cvFiles.splice(parseInt(idx), 1);
      renderCVList();
      updateRunButton();
    });
  });
  refreshIcons();
}

const cvDropzone = $('cv-dropzone');
['dragenter', 'dragover'].forEach(evt => {
  cvDropzone.addEventListener(evt, (e) => {
    e.preventDefault(); e.stopPropagation();
    cvDropzone.classList.add('is-dragging');
  });
});
['dragleave', 'drop'].forEach(evt => {
  cvDropzone.addEventListener(evt, (e) => {
    e.preventDefault(); e.stopPropagation();
    cvDropzone.classList.remove('is-dragging');
  });
});
cvDropzone.addEventListener('drop', (e) => addCVFiles(e.dataTransfer.files));
$('cv-file-input').addEventListener('change', (e) => {
  addCVFiles(e.target.files);
  e.target.value = '';
});

const jdDropzone = $('jd-dropzone');
['dragenter', 'dragover'].forEach(evt => {
  jdDropzone.addEventListener(evt, (e) => {
    e.preventDefault(); e.stopPropagation();
    jdDropzone.classList.add('is-dragging');
  });
});
['dragleave', 'drop'].forEach(evt => {
  jdDropzone.addEventListener(evt, (e) => {
    e.preventDefault(); e.stopPropagation();
    jdDropzone.classList.remove('is-dragging');
  });
});
jdDropzone.addEventListener('drop', (e) => {
  if (e.dataTransfer.files[0]) handleJDFile(e.dataTransfer.files[0]);
});
$('jd-file-input').addEventListener('change', (e) => {
  if (e.target.files[0]) handleJDFile(e.target.files[0]);
});
$('jd-file-remove').addEventListener('click', () => {
  state.jdFile = null;
  $('jd-file-input').value = '';
  hide($('jd-file-preview'));
  show($('jd-dropzone'));
  updateRunButton();
});

function handleJDFile(file) {
  if (!file.name.match(/\.(pdf|txt)$/i)) {
    alert('Format non supporté. PDF ou TXT uniquement.');
    return;
  }
  state.jdFile = file;
  $('jd-file-name').textContent = file.name;
  $('jd-file-size').textContent = formatBytes(file.size);
  hide($('jd-dropzone'));
  show($('jd-file-preview'));
  refreshIcons();
  updateRunButton();
}

$('jd-mode-text').addEventListener('click', () => switchJDMode('text'));
$('jd-mode-file').addEventListener('click', () => switchJDMode('file'));

function switchJDMode(mode) {
  state.jdMode = mode;
  if (mode === 'text') {
    $('jd-mode-text').classList.add('active');
    $('jd-mode-file').classList.remove('active');
    show($('jd-text'));
    hide($('jd-file-section'));
  } else {
    $('jd-mode-text').classList.remove('active');
    $('jd-mode-file').classList.add('active');
    hide($('jd-text'));
    show($('jd-file-section'));
  }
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
  if (canRun) {
    btn.disabled = false;
    btn.classList.add('is-enabled');
    btn.classList.remove('bg-gray-200', 'text-gray-500', 'cursor-not-allowed');
  } else {
    btn.disabled = true;
    btn.classList.remove('is-enabled');
    btn.classList.add('bg-gray-200', 'text-gray-500', 'cursor-not-allowed');
  }
  if (hasJD && hasMeta) show($('jd-complete-badge'));
  else hide($('jd-complete-badge'));
}

['job-title', 'department', 'experience-level', 'jd-text'].forEach(id => {
  $(id).addEventListener('input', updateRunButton);
});



$('btn-run-analysis').addEventListener('click', runAnalysis);

async function runAnalysis() {
  const totalCV = state.cvFiles.length;

  if (totalCV === 1) {
    state.mode = 'single';
    await runSingleAnalysis();
  } else {
    state.mode = 'multi';
    await runMultiAnalysis();
  }
}


async function runSingleAnalysis() {
  hide($('empty-state'));
  hide($('ranking-view'));
  hide($('detail-view'));
  show($('loading-state'));
  $('loading-title').textContent = 'Analyzing CV...';
  $('loading-detail').textContent = state.ollamaAvailable
    ? 'Running LLM analysis — this may take 30-60 seconds...'
    : 'Running fallback analysis...';
  refreshIcons();
  $('loading-state').scrollIntoView({ behavior: 'smooth', block: 'center' });

  const fd = new FormData();
  if (state.cvFiles[0]) {
    fd.append('cv_file', state.cvFiles[0]);
  }
  if (state.jdFile) fd.append('jd_file', state.jdFile);
  if (state.jdText) fd.append('jd_text', state.jdText);
  fd.append('job_title', state.jobTitle);
  fd.append('department', state.department);
  fd.append('experience_level', state.experienceLevel);
  fd.append('use_llm', 'true');

  try {
    const r = await fetch(`${API_BASE}/api/detailed-analyze`, {
      method: 'POST', body: fd,
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${r.status}`);
    }
    const data = await r.json();
    state.detailData = data;
    state.rankingData = null;
    renderDetailView(data, false);
  } catch (err) {
    hide($('loading-state'));
    show($('empty-state'));
    alert(`Erreur lors de l'analyse: ${err.message}\nAssurez-vous que le backend tourne sur le port 8000.`);
  }
}


async function runMultiAnalysis() {
  hide($('empty-state'));
  hide($('ranking-view'));
  hide($('detail-view'));
  show($('loading-state'));
  const totalCV = state.cvFiles.length;
  $('loading-title').textContent = `Ranking ${totalCV} CVs...`;
  $('loading-detail').textContent = 'Computing cosine similarity scores...';
  refreshIcons();
  $('loading-state').scrollIntoView({ behavior: 'smooth', block: 'center' });

  const fd = new FormData();
  for (const f of state.cvFiles) fd.append('cv_files', f);
  if (state.jdFile) fd.append('jd_file', state.jdFile);
  if (state.jdText) fd.append('jd_text', state.jdText);
  fd.append('job_title', state.jobTitle);
  fd.append('department', state.department);
  fd.append('experience_level', state.experienceLevel);

  try {
    const r = await fetch(`${API_BASE}/api/rank-cvs`, {
      method: 'POST', body: fd,
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${r.status}`);
    }
    const data = await r.json();
    state.rankingData = data;
    state.selectedIndex = 0;
    renderRankingView(data);
  } catch (err) {
    hide($('loading-state'));
    show($('empty-state'));
    alert(`Erreur lors du ranking: ${err.message}`);
  }
}



function renderRankingView(data) {
  hide($('loading-state'));
  hide($('detail-view'));
  show($('ranking-view'));

  const stats = data.stats || {};
  const total = stats.total_cvs || 0;
  $('ranking-summary-text').textContent =
    `${total} CV${total > 1 ? 's' : ''} analyzed for "${data.meta?.job_title || 'this position'}"`;
  $('stat-strong').textContent = stats.strong_count || 0;
  $('stat-good').textContent = stats.good_count || 0;
  $('stat-moderate').textContent = stats.moderate_count || 0;
  $('stat-weak').textContent = stats.weak_count || 0;

  const results = data.results || [];
  $('ranking-list').innerHTML = results.map(cv => renderRankingCard(cv)).join('');

  $$('[data-cv-rank]').forEach(card => {
    card.addEventListener('click', async () => {
      const rank = parseInt(card.getAttribute('data-cv-rank'));
      state.selectedIndex = rank - 1;
      await loadDetailFromRanking(state.selectedIndex);
    });
  });

  refreshIcons();

  setTimeout(() => {
    $$('.progress-fill-card').forEach(el => {
      el.style.width = el.getAttribute('data-target-width');
    });
  }, 80);

  $('ranking-view').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderRankingCard(cv) {
  const rankClasses = rankBadgeClasses(cv.rank);
  const labelStyle = matchLabelStyle(cv.match_label);
  const qs = cv.quick_stats || {};
  const scores = cv.scores || {};

  let rankIcon = '';
  if (cv.rank === 1) rankIcon = '<i data-lucide="trophy" class="w-4 h-4"></i>';
  else if (cv.rank === 2) rankIcon = '<i data-lucide="medal" class="w-4 h-4"></i>';
  else if (cv.rank === 3) rankIcon = '<i data-lucide="award" class="w-4 h-4"></i>';

  return `
    <div data-cv-rank="${cv.rank}"
         class="ranking-card bg-white border border-gray-200 rounded-2xl p-5 hover:border-brand-sky/50 hover:shadow-lg hover:shadow-brand-sky/5">
      <div class="flex items-center gap-5">
        <div class="flex flex-col items-center gap-1 flex-shrink-0 min-w-[3rem]">
          <div class="w-12 h-12 rounded-full ${rankClasses} flex items-center justify-center font-bold text-base">
            #${cv.rank}
          </div>
          ${rankIcon ? `<div class="text-amber-600">${rankIcon}</div>` : ''}
        </div>

        <div class="flex-1 min-w-0">
          <div class="flex items-center justify-between mb-2 flex-wrap gap-2">
            <h4 class="text-base font-semibold truncate">${escapeHTML(cv.name)}</h4>
            <span class="px-2.5 py-1 rounded-full text-xs font-medium border ${labelStyle}">
              ${escapeHTML(cv.match_label)}
            </span>
          </div>
          <div class="flex items-center gap-3 mb-3">
            <div class="flex-1 h-2 bg-gray-100 rounded-full overflow-hidden">
              <div class="h-full gradient-brand rounded-full progress-fill-card" style="width: 0%" data-target-width="${cv.overall_score}%"></div>
            </div>
            <span class="text-lg font-bold gradient-text whitespace-nowrap">${cv.overall_score}%</span>
          </div>

          <!-- 4 sub-scores compact -->
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            ${renderMiniScore('Skills',    scores.skills_match)}
            ${renderMiniScore('Experience', scores.experience_match)}
            ${renderMiniScore('Education', scores.education_match)}
            ${renderMiniScore('Keywords',  scores.keyword_match)}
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
    </div>
  `;
}

function renderMiniScore(label, value) {
  value = value || 0;
  return `
    <div class="bg-gray-50 rounded-lg px-2.5 py-1.5">
      <div class="text-gray-500 text-[10px] uppercase tracking-wide">${label}</div>
      <div class="font-semibold">${value}%</div>
    </div>
  `;
}





async function loadDetailFromRanking(index) {
  const ranking = state.rankingData;
  if (!ranking) return;
  const cv = ranking.results[index];

  hide($('ranking-view'));
  hide($('detail-view'));
  show($('loading-state'));
  $('loading-title').textContent = `Analyzing ${cv.name}...`;
  $('loading-detail').textContent = state.ollamaAvailable
    ? 'Running LLM analysis — this may take 30-60 seconds...'
    : 'Running fallback analysis...';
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

  try {
    const r = await fetch(`${API_BASE}/api/detailed-analyze`, {
      method: 'POST', body: fd,
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const detailData = await r.json();
    detailData.rank = cv.rank;
    detailData.name = cv.name;
    state.detailData = detailData;
    renderDetailView(detailData, true);
  } catch (err) {
    hide($('loading-state'));
    show($('ranking-view'));
    alert(`Erreur: ${err.message}`);
  }
}

function renderDetailView(data, fromRanking) {
  hide($('loading-state'));
  hide($('ranking-view'));
  show($('detail-view'));
  $('detail-view').classList.add('show');

  $('detail-cv-name').textContent = data.name || data.meta?.cv_name || 'CV Analysis';
  $('detail-cv-rank').textContent = data.rank ? `Rank #${data.rank}` : '';
  $('detail-cv-job').textContent = data.meta?.job_title ? ` • ${data.meta.job_title}` : '';

  if (fromRanking) {
    show($('detail-nav-buttons'));
    $('back-btn-text').textContent = 'Back to Rankings';
    $('back-btn-bottom-text').textContent = 'Back to Rankings';
    const total = state.rankingData.results.length;
    $('btn-prev-cv').disabled = state.selectedIndex === 0;
    $('btn-next-cv').disabled = state.selectedIndex === total - 1;
    $('btn-prev-cv').classList.toggle('opacity-40', state.selectedIndex === 0);
    $('btn-prev-cv').classList.toggle('cursor-not-allowed', state.selectedIndex === 0);
    $('btn-next-cv').classList.toggle('opacity-40', state.selectedIndex === total - 1);
    $('btn-next-cv').classList.toggle('cursor-not-allowed', state.selectedIndex === total - 1);
  } else {
    hide($('detail-nav-buttons'));
    $('back-btn-text').textContent = 'New Analysis';
    $('back-btn-bottom-text').textContent = 'New Analysis';
  }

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
    const key = el.getAttribute('data-progress');
    const value = scores[key] || 0;
    el.querySelector('.progress-value').textContent = `${value}%`;
    const fill = el.querySelector('.progress-fill');
    fill.style.width = '0%';
    setTimeout(() => fill.style.width = `${value}%`, 100);
  });
}

function renderAIRecommendation(data) {
  const badgeColors = {
    strong:   { bg: 'bg-success/10',    text: 'text-success',    icon: 'check-circle-2' },
    good:     { bg: 'bg-brand-sky/10',  text: 'text-brand-sky',  icon: 'check-circle-2' },
    moderate: { bg: 'bg-warning/10',    text: 'text-warning',    icon: 'alert-triangle' },
    weak:     { bg: 'bg-error/10',      text: 'text-error',      icon: 'x-circle' },
  };
  const c = badgeColors[data.recommendation_class] || badgeColors.good;
  const badge = $('recommendation-badge');
  badge.className = `inline-flex items-center gap-2 px-3 py-1.5 ${c.bg} rounded-full mb-4`;
  badge.innerHTML = `
    <i data-lucide="${c.icon}" class="w-4 h-4 ${c.text}"></i>
    <span class="text-sm font-medium ${c.text}">${escapeHTML(data.recommendation_status)}</span>
  `;

  $('recommendation-summary').textContent = data.recommendation_summary || '';
  $('recommendation-bullets').innerHTML = (data.recommendation_bullets || []).map(b => `
    <div class="flex items-start gap-2">
      <i data-lucide="check-circle-2" class="w-4 h-4 text-brand-sky flex-shrink-0 mt-0.5"></i>
      <span class="text-sm text-gray-500">${escapeHTML(b)}</span>
    </div>
  `).join('');
}

function renderSkillsMatching(data) {
  const groups = [
    { key: 'matched', title: 'Matched Skills',           color: 'success', icon: 'check-circle-2' },
    { key: 'partial', title: 'Partially Matched Skills', color: 'warning', icon: 'alert-circle' },
    { key: 'missing', title: 'Missing Skills',           color: 'error',   icon: 'x-circle' },
  ];

  $('skills-matching').innerHTML = groups.map(g => {
    const skills = (data.skills && data.skills[g.key]) || [];
    const emptyMsg = skills.length === 0
      ? '<p class="text-sm text-gray-500 italic mt-2">None identified.</p>'
      : '';
    return `
      <div>
        <div class="inline-flex items-center gap-2 px-3 py-1.5 rounded-full mb-3 bg-${g.color}/10 text-${g.color}">
          <i data-lucide="${g.icon}" class="w-4 h-4"></i>
          <span class="text-sm font-medium">${g.title}</span>
          <span class="text-xs font-bold">${skills.length}</span>
        </div>
        <div class="flex flex-wrap gap-2">
          ${skills.map(skill => `
            <span class="px-3 py-1.5 rounded-full text-sm font-medium border bg-${g.color}/10 text-${g.color} border-${g.color}/20">
              ${escapeHTML(skill)}
            </span>
          `).join('')}
        </div>
        ${emptyMsg}
      </div>
    `;
  }).join('');
}

function renderSuggestions(data) {
  const priorityColors = {
    High:   'bg-error/10 text-error border-error/20',
    Medium: 'bg-warning/10 text-warning border-warning/20',
    Low:    'bg-gray-200 text-gray-500 border-gray-200',
  };
  $('suggestions-list').innerHTML = (data.suggestions || []).map(s => `
    <div class="border border-gray-200 rounded-lg p-3 hover:border-brand-sky/30 transition-colors">
      <div class="flex items-start justify-between mb-2 gap-2">
        <h4 class="text-sm font-semibold">${escapeHTML(s.title)}</h4>
        <span class="px-2 py-0.5 rounded-full text-xs font-medium border whitespace-nowrap ${priorityColors[s.priority] || priorityColors.Medium}">
          ${escapeHTML(s.priority)}
        </span>
      </div>
      <p class="text-xs text-gray-500">${escapeHTML(s.description)}</p>
    </div>
  `).join('');
}

function renderComparisons(data) {
  const statusConfig = {
    matched: { icon: 'check-circle-2', badge: 'bg-success/10 text-success', label: 'Matched', border: 'border-success/20' },
    partial: { icon: 'alert-circle',   badge: 'bg-warning/10 text-warning', label: 'Partial', border: 'border-warning/20' },
    missing: { icon: 'x-circle',       badge: 'bg-error/10 text-error',     label: 'Missing', border: 'border-error/20' },
  };
  $('comparison-list').innerHTML = (data.comparisons || []).map(c => {
    const cfg = statusConfig[c.status] || statusConfig.partial;
    return `
      <div class="border rounded-xl p-4 ${cfg.border}">
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <p class="text-xs font-medium text-gray-500 mb-1">Job Requirement</p>
            <p class="text-sm">${escapeHTML(c.requirement)}</p>
          </div>
          <div>
            <p class="text-xs font-medium text-gray-500 mb-1">Candidate Evidence</p>
            <p class="text-sm">${escapeHTML(c.evidence)}</p>
          </div>
        </div>
        <div class="mt-3 pt-3 border-t border-gray-200">
          <div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full ${cfg.badge}">
            <i data-lucide="${cfg.icon}" class="w-4 h-4"></i>
            <span class="text-xs font-medium">${cfg.label}</span>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

function renderKeywords(data) {
  const foundConfig = {
    Yes:     { icon: 'check-circle-2', cls: 'bg-success/10 text-success', text: 'Yes' },
    No:      { icon: 'x-circle',       cls: 'bg-error/10 text-error',     text: 'No' },
    Partial: { icon: 'alert-circle',   cls: 'bg-warning/10 text-warning', text: 'Partial' },
  };
  const relevanceConfig = {
    High:   'bg-brand-violet/10 text-brand-violet',
    Medium: 'bg-brand-sky/10 text-brand-sky',
    Low:    'bg-gray-200 text-gray-500',
  };
  $('keyword-table-body').innerHTML = (data.keywords || []).map(k => {
    const f = foundConfig[k.found] || foundConfig.No;
    return `
      <tr class="border-b border-gray-200 last:border-0">
        <td class="py-3 px-4 text-sm font-medium">${escapeHTML(k.keyword)}</td>
        <td class="py-3 px-4">
          <div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full ${f.cls}">
            <i data-lucide="${f.icon}" class="w-3.5 h-3.5"></i>
            <span class="text-xs font-medium">${f.text}</span>
          </div>
        </td>
        <td class="py-3 px-4">
          <span class="inline-flex px-2.5 py-1 rounded-full text-xs font-medium ${relevanceConfig[k.relevance] || relevanceConfig.Low}">
            ${escapeHTML(k.relevance)}
          </span>
        </td>
        <td class="py-3 px-4 text-sm text-gray-500">${escapeHTML(k.notes)}</td>
      </tr>
    `;
  }).join('');
}



$('btn-back-to-ranking').addEventListener('click', goBack);
$('btn-back-bottom').addEventListener('click', goBack);

function goBack() {
  hide($('detail-view'));
  $('detail-view').classList.remove('show');

  if (state.mode === 'multi' && state.rankingData) {
    show($('ranking-view'));
    setTimeout(() => {
      $$('.progress-fill-card').forEach(el => {
        el.style.width = el.getAttribute('data-target-width');
      });
    }, 50);
    $('ranking-view').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } else {
    state.detailData = null;
    show($('empty-state'));
    $('try-it-now').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

$('btn-prev-cv').addEventListener('click', async () => {
  if (state.selectedIndex > 0) {
    state.selectedIndex--;
    await loadDetailFromRanking(state.selectedIndex);
  }
});
$('btn-next-cv').addEventListener('click', async () => {
  const total = state.rankingData.results.length;
  if (state.selectedIndex < total - 1) {
    state.selectedIndex++;
    await loadDetailFromRanking(state.selectedIndex);
  }
});

$('btn-download-report').addEventListener('click', () => {
  if (!state.detailData) return;
  const blob = new Blob([JSON.stringify(state.detailData, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `hirematch-report-${(state.detailData.name || 'cv').replace(/\.[^.]+$/, '')}.json`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 100);
});



$('btn-clear-all').addEventListener('click', () => {
  state.cvFiles = [];
  state.jdFile = null;
  state.jdText = '';
  state.rankingData = null;
  state.detailData = null;
  state.selectedIndex = 0;
  state.mode = 'empty';

  $('cv-file-input').value = '';
  $('jd-file-input').value = '';
  $('jd-text').value = '';
  $('job-title').value = '';
  $('department').value = '';
  $('experience-level').value = '';
  hide($('jd-file-preview'));
  show($('jd-dropzone'));
  hide($('jd-complete-badge'));
  hide($('ranking-view'));
  hide($('detail-view'));
  hide($('loading-state'));
  show($('empty-state'));
  switchJDMode('text');
  renderCVList();
  updateRunButton();
});



updateRunButton();
refreshIcons();
console.log('[HireMatch AI] Frontend ready. Backend:', API_BASE);
