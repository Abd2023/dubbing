const $ = (selector) => document.querySelector(selector);
const form = $('#dub-form');
const fileInput = $('#video-file');
const fileLabel = $('#file-label');
const startButton = $('#start-button');
const formError = $('#form-error');
const setupCard = $('#setup-card');
const setupButton = $('#setup-button');
const setupProgressWrap = $('#setup-progress-wrap');
const enginePill = $('#engine-pill');
const engineLabel = $('#engine-label');
const jobCard = $('#job-card');
const cancelButton = $('#cancel-button');
const resultCard = $('#result-card');
let currentJobId = null;
let pollTimer = null;
let setupTimer = null;

function setError(message) {
  formError.textContent = message;
  formError.classList.toggle('hidden', !message);
}

function formatBytes(bytes) {
  if (bytes < 1024 ** 2) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
}

fileInput.addEventListener('change', () => {
  const file = fileInput.files?.[0];
  fileLabel.innerHTML = file ? `${escapeHtml(file.name)} <span class="file-size">· ${formatBytes(file.size)}</span>` : 'Drop a video here or <u>browse files</u>';
  startButton.disabled = !file;
  setError('');
});

document.querySelectorAll('input[name="voice_preset"]').forEach((radio) => {
  radio.addEventListener('change', () => {
    document.querySelectorAll('[data-preset-card]').forEach((card) => card.classList.remove('selected'));
    radio.closest('[data-preset-card]')?.classList.add('selected');
  });
});

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
}

const dropzone = $('#dropzone');
for (const eventName of ['dragenter', 'dragover']) {
  dropzone.addEventListener(eventName, (event) => { event.preventDefault(); dropzone.classList.add('dragover'); });
}
for (const eventName of ['dragleave', 'drop']) {
  dropzone.addEventListener(eventName, (event) => { event.preventDefault(); dropzone.classList.remove('dragover'); });
}
dropzone.addEventListener('drop', (event) => {
  const file = event.dataTransfer?.files?.[0];
  if (file) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    fileInput.files = transfer.files;
    fileInput.dispatchEvent(new Event('change', {bubbles: true}));
  }
});

async function fetchJson(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || data.error || `Request failed (${response.status}).`);
  return data;
}

async function refreshHealth() {
  try {
    const health = await fetchJson('/api/health');
    if (health.engine_ready) {
      enginePill.classList.add('ready');
      enginePill.classList.remove('error');
      engineLabel.textContent = `Engine ready · ${health.engine_version}`;
      setupCard.classList.add('hidden');
      startButton.disabled = !fileInput.files?.[0];
    } else {
      enginePill.classList.remove('ready');
      engineLabel.textContent = 'Engine setup needed';
      setupCard.classList.remove('hidden');
      startButton.disabled = true;
      const setup = health.setup || {};
      if (setup.status === 'failed') showSetupFailure(setup.error);
    }
  } catch (error) {
    enginePill.classList.add('error');
    engineLabel.textContent = 'Local server unavailable';
  }
}

setupButton.addEventListener('click', async () => {
  setupButton.disabled = true;
  setupButton.textContent = 'Starting…';
  setupProgressWrap.classList.remove('hidden');
  try {
    await fetchJson('/api/setup', {method: 'POST'});
    setupTimer = window.setInterval(refreshSetup, 1200);
    await refreshSetup();
  } catch (error) {
    showSetupFailure(error.message);
  }
});

async function refreshSetup() {
  try {
    const setup = await fetchJson('/api/setup/status');
    $('#setup-progress').style.width = `${setup.progress || 0}%`;
    $('#setup-progress-label').textContent = setup.message || 'Preparing…';
    if (setup.status === 'ready') {
      window.clearInterval(setupTimer);
      setupButton.classList.add('hidden');
      $('#setup-title').textContent = 'Engine installed';
      $('#setup-message').textContent = 'The local dubbing engine is ready.';
      await refreshHealth();
    } else if (setup.status === 'failed') {
      window.clearInterval(setupTimer);
      showSetupFailure(setup.error || 'Unknown setup error.');
    }
  } catch (error) {
    showSetupFailure(error.message);
  }
}

function showSetupFailure(message) {
  setupButton.disabled = false;
  setupButton.textContent = 'Retry setup';
  $('#setup-title').textContent = 'Engine setup failed';
  $('#setup-message').textContent = message || 'Retry the setup or see README.md for the manual engine path.';
  setupProgressWrap.classList.add('hidden');
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const file = fileInput.files?.[0];
  if (!file) return setError('Choose a video first.');
  if (file.size > 8 * 1024 ** 3) return setError('This video is larger than the 8 GB limit.');
  setError('');
  startButton.disabled = true;
  startButton.querySelector('span').textContent = 'Uploading video…';
  const data = new FormData(form);
  data.set('file', file);
  data.set('include_subtitles', $('#include-subtitles').checked ? 'true' : 'false');
  try {
    const job = await fetchJson('/api/jobs', {method: 'POST', body: data});
    currentJobId = job.id;
    localStorage.setItem('turkishDubJobId', currentJobId);
    form.classList.add('hidden');
    jobCard.classList.remove('hidden');
    resultCard.classList.add('hidden');
    $('#job-error').classList.add('hidden');
    cancelButton.classList.remove('hidden');
    await pollJob();
    pollTimer = window.setInterval(pollJob, 1500);
  } catch (error) {
    setError(error.message);
    startButton.disabled = false;
  } finally {
    startButton.querySelector('span').textContent = 'Make my Turkish video';
  }
});

async function pollJob() {
  if (!currentJobId) return;
  try {
    const job = await fetchJson(`/api/jobs/${currentJobId}`);
    renderJob(job);
    if (['complete', 'failed', 'cancelled'].includes(job.status)) {
      window.clearInterval(pollTimer);
      cancelButton.classList.add('hidden');
      $('#new-job-button').classList.remove('hidden');
    }
  } catch (error) {
    $('#job-message').textContent = error.message;
  }
}

function renderJob(job) {
  $('#job-title').textContent = job.status === 'complete' ? 'Your Turkish video is ready' : job.status === 'failed' ? 'The job needs attention' : job.status === 'cancelled' ? 'Job cancelled' : 'Preparing your dub';
  $('#job-message').textContent = job.message || 'Processing locally…';
  $('#job-progress').style.width = `${job.progress || 0}%`;
  document.querySelectorAll('[data-stage]').forEach((element) => {
    element.classList.toggle('active', element.dataset.stage === job.stage);
    const order = ['transcribing', 'translating', 'synthesizing', 'rendering'];
    element.classList.toggle('done', order.indexOf(element.dataset.stage) < order.indexOf(job.stage) || job.status === 'complete');
  });
  const warnings = $('#warning-list');
  warnings.innerHTML = '';
  if (job.warnings?.length) {
    warnings.classList.remove('hidden');
    for (const warning of job.warnings) {
      const item = document.createElement('div');
      item.textContent = warning;
      warnings.appendChild(item);
    }
  } else warnings.classList.add('hidden');
  if (job.status === 'failed') {
    $('#job-error').textContent = job.error || 'Processing failed.';
    $('#job-error').classList.remove('hidden');
  }
  if (['failed', 'cancelled', 'complete'].includes(job.status)) $('#new-job-button').classList.remove('hidden');
  if (job.status === 'complete' && job.result_ready) {
    resultCard.classList.remove('hidden');
    const videoUrl = `/api/jobs/${job.id}/result?kind=video`;
    $('#result-video').src = videoUrl;
    $('#download-video').href = videoUrl;
    const subtitleLink = $('#download-subtitles');
    if (job.subtitle_ready) {
      subtitleLink.href = `/api/jobs/${job.id}/result?kind=subtitle`;
      subtitleLink.classList.remove('hidden');
    } else subtitleLink.classList.add('hidden');
  }
}

cancelButton.addEventListener('click', async () => {
  if (!currentJobId) return;
  cancelButton.disabled = true;
  try { await fetchJson(`/api/jobs/${currentJobId}/cancel`, {method: 'POST'}); }
  catch (error) { $('#job-message').textContent = error.message; }
  finally { cancelButton.disabled = false; }
});

$('#new-job-button').addEventListener('click', () => {
  currentJobId = null;
  localStorage.removeItem('turkishDubJobId');
  fileInput.value = '';
  fileLabel.innerHTML = 'Drop a video here or <u>browse files</u>';
  startButton.disabled = true;
  form.classList.remove('hidden');
  jobCard.classList.add('hidden');
  resultCard.classList.add('hidden');
});

async function restoreJob() {
  const saved = localStorage.getItem('turkishDubJobId');
  if (!saved) return;
  try {
    const job = await fetchJson(`/api/jobs/${saved}`);
    currentJobId = saved;
    form.classList.add('hidden');
    jobCard.classList.remove('hidden');
    renderJob(job);
    if (['queued', 'processing'].includes(job.status)) {
      cancelButton.classList.remove('hidden');
      pollTimer = window.setInterval(pollJob, 1500);
    } else $('#new-job-button').classList.remove('hidden');
  } catch { localStorage.removeItem('turkishDubJobId'); }
}

refreshHealth();
restoreJob();
