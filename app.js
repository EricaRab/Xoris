const API_BASE = window.location.origin.startsWith('http')
  ? window.location.origin            // nếu mở qua FastAPI (port 8000)
  : 'http://localhost:8000';          // fallback khi mở qua file://

const state = {
  cvFile: null,         // File object hoặc null
  cvText: '',           // text khi load sample (không có file)
  jdFile: null,
  jdText: '',
  jobTitle: '',
  department: '',
  experienceLevel: '',
  jdMode: 'text',       // 'text' hoặc 'file'
  lastResult: null,     // lưu kết quả lần cuối, dùng cho chat
};

const $ = (id) => document.getElementById(id);
const $$ = (selector) => document.querySelectorAll(selector);

/** Hiển thị/ẩn element bằng class 'hidden' của Tailwind */
const show = (el) => el && el.classList.remove('hidden');
const hide = (el) => el && el.classList.add('hidden');

/** Format size file thành KB/MB */
function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / 1024 / 1024).toFixed(2) + ' MB';
}

/** Re-render lucide icons sau khi inject HTML mới */
function refreshIcons() {
  if (window.lucide) {
    lucide.createIcons();
  }
}

/** Escape HTML để tránh XSS khi inject text từ API */
function escapeHTML(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}


/** Hàm chung: xử lý 1 file vừa được chọn */
function handleFile(file, kind /* 'cv' | 'jd' */) {
  if (!file) return;
  const allowed = ['application/pdf', 'text/plain'];
  if (!allowed.includes(file.type) && !file.name.match(/\.(pdf|txt)$/i)) {
    alert('Format non supporté. Veuillez uploader un PDF ou TXT.');
    return;
  }
  if (kind === 'cv') {
    state.cvFile = file;
    state.cvText = '';   // reset text khi chọn file
    $('cv-file-name').textContent = file.name;
    $('cv-file-size').textContent = formatBytes(file.size);
    hide($('cv-dropzone'));
    show($('cv-file-preview'));
  } else {
    state.jdFile = file;
    state.jdText = '';
    $('jd-file-name').textContent = file.name;
    $('jd-file-size').textContent = formatBytes(file.size);
    hide($('jd-dropzone'));
    show($('jd-file-preview'));
  }
  refreshIcons();
  updateRunButton();
}

/** Setup drag & drop cho 1 dropzone */
function setupDropzone(dropzoneId, kind) {
  const zone = $(dropzoneId);
  if (!zone) return;
  ['dragenter', 'dragover'].forEach(evt => {
    zone.addEventListener(evt, (e) => {
      e.preventDefault(); e.stopPropagation();
      zone.classList.add('is-dragging');
    });
  });
  ['dragleave', 'drop'].forEach(evt => {
    zone.addEventListener(evt, (e) => {
      e.preventDefault(); e.stopPropagation();
      zone.classList.remove('is-dragging');
    });
  });
  zone.addEventListener('drop', (e) => {
    const file = e.dataTransfer.files[0];
    handleFile(file, kind);
  });
}

setupDropzone('cv-dropzone', 'cv');
setupDropzone('jd-dropzone', 'jd');

/** Click "Browse" → input file change */
$('cv-file-input').addEventListener('change', (e) => handleFile(e.target.files[0], 'cv'));
$('jd-file-input').addEventListener('change', (e) => handleFile(e.target.files[0], 'jd'));

/** Remove file buttons */
$('cv-file-remove').addEventListener('click', () => {
  state.cvFile = null;
  $('cv-file-input').value = '';
  hide($('cv-file-preview'));
  show($('cv-dropzone'));
  updateRunButton();
});
$('jd-file-remove').addEventListener('click', () => {
  state.jdFile = null;
  $('jd-file-input').value = '';
  hide($('jd-file-preview'));
  show($('jd-dropzone'));
  updateRunButton();
});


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
  // Đọc state mới nhất
  state.jobTitle = $('job-title').value.trim();
  state.department = $('department').value.trim();
  state.experienceLevel = $('experience-level').value.trim();
  state.jdText = $('jd-text').value.trim();

  const hasCV = state.cvFile || state.cvText;
  const hasJD = state.jdFile || state.jdText;
  const hasMeta = state.jobTitle && state.department && state.experienceLevel;
  const canRun = hasCV && hasJD && hasMeta;

  // Update Run Analysis button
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

  // Update "Required fields completed" badge
  if (hasJD && hasMeta) {
    show($('jd-complete-badge'));
  } else {
    hide($('jd-complete-badge'));
  }
}

['job-title', 'department', 'experience-level', 'jd-text'].forEach(id => {
  $(id).addEventListener('input', updateRunButton);
});

$('btn-run-analysis').addEventListener('click', runAnalysis);

async function runAnalysis() {
  // UI: chuyển sang loading state
  hide($('empty-state'));
  hide($('results-section'));
  show($('loading-state'));
  refreshIcons();

  // Scroll xuống loading
  $('loading-state').scrollIntoView({ behavior: 'smooth', block: 'center' });

  // Chuẩn bị form data
  const formData = new FormData();
  if (state.cvFile) formData.append('cv_file', state.cvFile);
  if (state.cvText) formData.append('cv_text', state.cvText);
  if (state.jdFile) formData.append('jd_file', state.jdFile);
  if (state.jdText) formData.append('jd_text', state.jdText);
  formData.append('job_title', state.jobTitle);
  formData.append('department', state.department);
  formData.append('experience_level', state.experienceLevel);

  try {
    const response = await fetch(`${API_BASE}/api/analyze`, {
      method: 'POST',
      body: formData,
    });
    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${response.status}`);
    }
    const data = await response.json();
    state.lastResult = data;
    renderResults(data);
  } catch (err) {
    hide($('loading-state'));
    show($('empty-state'));
    alert(`Erreur lors de l'analyse: ${err.message}\n\n`
        + `Assurez-vous que le serveur backend tourne sur le port 8000.\n`
        + `Commande: cd backend && uvicorn server:app --reload --port 8000`);
  }
}


function renderResults(data) {
  hide($('loading-state'));
  show($('results-section'));
  $('results-section').classList.add('show');

  renderMatchSummary(data);
  renderAIRecommendation(data);
  renderDetailedAnalysis(data);
  renderSkillsMatching(data);
  renderSuggestions(data);
  renderComparisons(data);
  renderKeywords(data);
  renderChatGreeting();

  refreshIcons();

  // Scroll xuống kết quả
  setTimeout(() => {
    $('results-section').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, 100);
}

/* ----- Match Summary: gauge + 4 progress bars ----- */
function renderMatchSummary(data) {
  const score = data.overall_score || 0;

  // Gauge: tính stroke-dashoffset
  // chu vi = 2 * π * r = 2 * π * 56 ≈ 351.86
  const circumference = 2 * Math.PI * 56;
  const offset = circumference * (1 - score / 100);
  // Animate sau 1 tick để có transition
  setTimeout(() => {
    $('gauge-circle').setAttribute('stroke-dashoffset', offset);
  }, 50);

  $('overall-score').textContent = `${score}%`;
  $('match-label').textContent = data.match_label || 'Match';

  // Progress bars
  const scores = data.scores || {};
  $$('[data-progress]').forEach(el => {
    const key = el.getAttribute('data-progress');
    const value = scores[key] || 0;
    const fill = el.querySelector('.progress-fill');
    const valueEl = el.querySelector('.progress-value');
    valueEl.textContent = `${value}%`;
    setTimeout(() => fill.style.width = `${value}%`, 80);
  });
}

/* ----- AI Recommendation ----- */
function renderAIRecommendation(data) {
  const badgeColors = {
    strong:   { bg: 'bg-success/10', text: 'text-success',  icon: 'check-circle-2' },
    good:     { bg: 'bg-brand-sky/10', text: 'text-brand-sky', icon: 'check-circle-2' },
    moderate: { bg: 'bg-warning/10', text: 'text-warning',  icon: 'alert-triangle' },
    weak:     { bg: 'bg-error/10',   text: 'text-error',    icon: 'x-circle' },
  };
  const cls = data.recommendation_class || 'good';
  const c = badgeColors[cls] || badgeColors.good;

  const badge = $('recommendation-badge');
  badge.className = `inline-flex items-center gap-2 px-3 py-1.5 ${c.bg} rounded-full mb-4`;
  badge.innerHTML = `
    <i data-lucide="${c.icon}" class="w-4 h-4 ${c.text}"></i>
    <span class="text-sm font-medium ${c.text}">${escapeHTML(data.recommendation_status)}</span>
  `;

  $('recommendation-summary').textContent = data.recommendation_summary || '';

  const bullets = data.recommendation_bullets || [];
  $('recommendation-bullets').innerHTML = bullets.map(b => `
    <div class="flex items-start gap-2">
      <i data-lucide="check-circle-2" class="w-4 h-4 text-brand-sky flex-shrink-0 mt-0.5"></i>
      <span class="text-sm text-gray-500">${escapeHTML(b)}</span>
    </div>
  `).join('');
}

/* ----- Detailed Compatibility Analysis -----
   Section này tổng hợp các comparisons thành 3 nhóm:
   Technical Skills, Experience, Domain Knowledge.
   Vì backend đã trả `comparisons` (5 items), ta nhóm chúng heuristically. */
function renderDetailedAnalysis(data) {
  // Nhóm comparisons thành 3 sections theo heuristic
  const sections = [
    {
      title: 'Technical Skills Alignment',
      score: data.scores.skills_match,
      summary: 'How well the technical skills in the CV align with the JD.',
      details: data.comparisons.filter((_, i) => i < 2),
    },
    {
      title: 'Experience & Seniority',
      score: data.scores.experience_match,
      summary: 'Match between candidate experience and job requirements.',
      details: data.comparisons.filter((_, i) => i >= 2 && i < 4),
    },
    {
      title: 'Domain Knowledge',
      score: data.scores.education_match,
      summary: 'Relevant domain and educational background.',
      details: data.comparisons.filter((_, i) => i >= 4),
    },
  ];

  const matchConfig = {
    matched: { badge: 'bg-success/10 text-success border-success/20', label: 'Strong Match' },
    partial: { badge: 'bg-warning/10 text-warning border-warning/20', label: 'Partial Match' },
    missing: { badge: 'bg-error/10 text-error border-error/20',       label: 'Gap Identified' },
  };
  const statusConfig = (score) => {
    if (score >= 80) return { color: 'text-success', bg: 'bg-success/10', icon: 'check-circle-2' };
    if (score >= 60) return { color: 'text-brand-sky', bg: 'bg-brand-sky/10', icon: 'trending-up' };
    return { color: 'text-warning', bg: 'bg-warning/10', icon: 'alert-triangle' };
  };

  $('detailed-analysis').innerHTML = sections.map(sec => {
    const s = statusConfig(sec.score);
    const detailsHTML = (sec.details || []).map(d => {
      const m = matchConfig[d.status] || matchConfig.partial;
      return `
        <div class="bg-gray-50 rounded-lg p-4">
          <div class="flex items-start justify-between mb-2 flex-wrap gap-2">
            <div class="flex items-center gap-2">
              <i data-lucide="file-text" class="w-4 h-4 text-gray-500"></i>
              <h5 class="text-sm font-semibold">${escapeHTML(d.requirement.slice(0, 80))}${d.requirement.length > 80 ? '...' : ''}</h5>
            </div>
            <span class="px-2.5 py-1 rounded-full text-xs font-medium border ${m.badge}">
              ${m.label}
            </span>
          </div>
          <p class="text-sm text-gray-500 leading-relaxed">${escapeHTML(d.evidence)}</p>
        </div>
      `;
    }).join('') || '<p class="text-sm text-gray-500 italic">No specific details available for this section.</p>';

    return `
      <div class="border border-gray-200 rounded-xl p-5">
        <div class="flex items-start justify-between mb-4 flex-wrap gap-2">
          <div class="flex items-center gap-3">
            <div class="w-10 h-10 rounded-lg ${s.bg} flex items-center justify-center">
              <i data-lucide="${s.icon}" class="w-5 h-5 ${s.color}"></i>
            </div>
            <div>
              <h4 class="font-semibold">${escapeHTML(sec.title)}</h4>
              <p class="text-sm text-gray-500 mt-0.5">${escapeHTML(sec.summary)}</p>
            </div>
          </div>
          <div class="text-right">
            <div class="text-2xl font-bold gradient-text">${sec.score}%</div>
            <div class="text-xs text-gray-500">Match Score</div>
          </div>
        </div>
        <div class="space-y-3 mt-4">${detailsHTML}</div>
      </div>
    `;
  }).join('');
}

/* ----- Skills Matching ----- */
function renderSkillsMatching(data) {
  const groups = [
    { key: 'matched', title: 'Matched Skills',           color: 'success', icon: 'check-circle-2' },
    { key: 'partial', title: 'Partially Matched Skills', color: 'warning', icon: 'alert-circle' },
    { key: 'missing', title: 'Missing Skills',            color: 'error',   icon: 'x-circle' },
  ];

  $('skills-matching').innerHTML = groups.map(g => {
    const skills = data.skills[g.key] || [];
    if (skills.length === 0) {
      return `
        <div>
          <div class="inline-flex items-center gap-2 px-3 py-1.5 rounded-full mb-3 bg-${g.color}/10 text-${g.color}">
            <i data-lucide="${g.icon}" class="w-4 h-4"></i>
            <span class="text-sm font-medium">${g.title}</span>
          </div>
          <p class="text-sm text-gray-500 italic">None</p>
        </div>
      `;
    }
    return `
      <div>
        <div class="inline-flex items-center gap-2 px-3 py-1.5 rounded-full mb-3 bg-${g.color}/10 text-${g.color}">
          <i data-lucide="${g.icon}" class="w-4 h-4"></i>
          <span class="text-sm font-medium">${g.title}</span>
        </div>
        <div class="flex flex-wrap gap-2">
          ${skills.map(skill => `
            <span class="px-3 py-1.5 rounded-full text-sm font-medium border bg-${g.color}/10 text-${g.color} border-${g.color}/20">
              ${escapeHTML(skill)}
            </span>
          `).join('')}
        </div>
      </div>
    `;
  }).join('');
}

/* ----- Quick Wins / Suggestions ----- */
function renderSuggestions(data) {
  const priorityColors = {
    High:   'bg-error/10 text-error border-error/20',
    Medium: 'bg-warning/10 text-warning border-warning/20',
    Low:    'bg-gray-200 text-gray-500 border-gray-200',
  };

  const suggestions = data.suggestions || [];
  $('suggestions-list').innerHTML = suggestions.map(s => `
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

/* ----- CV vs JD Comparison ----- */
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

/* ----- Keyword Coverage table ----- */
function renderKeywords(data) {
  const foundConfig = {
    Yes:     { icon: 'check-circle-2', cls: 'bg-success/10 text-success', text: 'Yes' },
    No:      { icon: 'x-circle',       cls: 'bg-error/10 text-error',     text: 'No'  },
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

function renderChatGreeting() {
  $('chat-messages').innerHTML = `
    ${chatBubbleHTML('assistant',
      `Hi! I'm your AI assistant. Ask me anything about improving your CV to better match the job description. ` +
      `For example: "What skills should I highlight?" or "How can I improve my experience section?"`)}
  `;
  refreshIcons();
}

function chatBubbleHTML(role, content) {
  const isUser = role === 'user';
  return `
    <div class="flex gap-3 ${isUser ? 'flex-row-reverse' : 'flex-row'}">
      <div class="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 ${
        isUser ? 'bg-brand-sky/10' : 'gradient-brand'
      }">
        <i data-lucide="${isUser ? 'user' : 'bot'}" class="w-4 h-4 ${isUser ? 'text-brand-sky' : 'text-white'}"></i>
      </div>
      <div class="flex-1 rounded-xl p-3 ${
        isUser ? 'bg-brand-sky/10' : 'bg-gray-50'
      }">
        <p class="text-sm whitespace-pre-line">${escapeHTML(content)}</p>
      </div>
    </div>
  `;
}

async function sendChat() {
  const input = $('chat-input');
  const question = input.value.trim();
  if (!question) return;

  // Thêm bubble của user
  $('chat-messages').insertAdjacentHTML('beforeend', chatBubbleHTML('user', question));
  input.value = '';
  refreshIcons();

  // Scroll xuống cuối
  $('chat-messages').scrollTop = $('chat-messages').scrollHeight;

  // Gọi API
  try {
    const response = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        question,
        cv_text: '',
        jd_text: state.jdText,
      }),
    });
    const data = await response.json();
    $('chat-messages').insertAdjacentHTML('beforeend', chatBubbleHTML('assistant', data.answer));
    refreshIcons();
    $('chat-messages').scrollTop = $('chat-messages').scrollHeight;
  } catch (err) {
    $('chat-messages').insertAdjacentHTML('beforeend',
      chatBubbleHTML('assistant', `Sorry, I couldn't connect to the server. ${err.message}`));
    refreshIcons();
  }
}

$('chat-send').addEventListener('click', sendChat);
$('chat-input').addEventListener('keypress', (e) => {
  if (e.key === 'Enter') sendChat();
});

// Click suggestion → fill input
$$('.chat-suggestion').forEach(btn => {
  btn.addEventListener('click', () => {
    $('chat-input').value = btn.textContent;
    $('chat-input').focus();
  });
});


$('btn-load-sample').addEventListener('click', async () => {
  try {
    const response = await fetch(`${API_BASE}/api/sample-data`);
    const data = await response.json();

    // Reset file state, fill text state
    state.cvFile = null;
    state.cvText = data.cv_text;
    state.jdFile = null;
    state.jdText = data.jd_text;

    // Update UI
    $('jd-text').value = data.jd_text;
    $('job-title').value = data.job_title;
    $('department').value = data.department;
    $('experience-level').value = data.experience_level;

    // Tạo "fake file" preview cho CV
    $('cv-file-name').textContent = 'Sample_CV_NLP_Engineer.txt';
    $('cv-file-size').textContent = formatBytes(data.cv_text.length);
    hide($('cv-dropzone'));
    show($('cv-file-preview'));

    // Switch JD mode về text
    switchJDMode('text');

    refreshIcons();
    updateRunButton();

    // Scroll to upload area
    $('try-it-now').scrollIntoView({ behavior: 'smooth' });
  } catch (err) {
    alert(`Impossible de charger l'exemple: ${err.message}\n\nVérifiez que le backend tourne.`);
  }
});

$('btn-clear-all').addEventListener('click', () => {
  // Reset state
  state.cvFile = null;
  state.cvText = '';
  state.jdFile = null;
  state.jdText = '';
  state.lastResult = null;

  // Reset UI
  $('cv-file-input').value = '';
  $('jd-file-input').value = '';
  $('jd-text').value = '';
  $('job-title').value = '';
  $('department').value = '';
  $('experience-level').value = '';
  $('candidate-notes').value = '';
  hide($('cv-file-preview'));
  show($('cv-dropzone'));
  hide($('jd-file-preview'));
  show($('jd-dropzone'));
  hide($('jd-complete-badge'));
  hide($('results-section'));
  hide($('loading-state'));
  show($('empty-state'));
  switchJDMode('text');
  updateRunButton();
});

/* Compare Another CV button → quay về form */
$('btn-compare-another').addEventListener('click', () => {
  hide($('results-section'));
  show($('empty-state'));
  $('try-it-now').scrollIntoView({ behavior: 'smooth' });
});

updateRunButton();
refreshIcons();
console.log('[HireMatch AI] Frontend ready. Backend at:', API_BASE);
