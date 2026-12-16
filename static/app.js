const $ = (selector) => document.querySelector(selector);
const form = $('#dub-form');
const fileInput = $('#video-file');
const fileLabel = $('#file-label');
const startButton = $('#start-button');
const formError = $('#form-error');
const setupCard = $('#setup-card');
let ready = false;
const enginePill = $('#engine-pill');
const engineLabel = $('#engine-label');
const jobCard = $('#job-card');
const cancelButton = $('#cancel-button');
const resultCard = $('#result-card');
let currentJobId = null;
let pollTimer = null;
const review = $('#review-form');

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
  startButton.disabled = !file || !ready;
  setError('');
});

document.querySelectorAll('input[name="voice_preset"]').forEach((radio) => {
  radio.addEventListener('change', () => {
    document.querySelectorAll('[data-preset-card]').forEach((card) => card.classList.remove('selected'));
    $('#review-help').textContent = radio.value === 'natural' ? 'Edit the Turkish script before generating speech.' : 'Assign speaker numbers and edit Turkish. Without review, all lines use one narrator.';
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
    ready = health.engine_ready;
    for (const input of document.querySelectorAll('input[name="voice_preset"]:not([value="natural"])')) {
      input.disabled = !health.cloning_ready;
    }
    if (health.cloning_ready) $('#clone-note').textContent = 'Use only with permission. For multiple speakers, enable review and assign each speaker a number. Each needs 3 seconds of speech.';
    if (ready) {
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
    }
  } catch (error) {
    enginePill.classList.add('error');
    engineLabel.textContent = 'Local server unavailable';
  }
}

async function openReview(id, preset) {
  if (review.dataset.job === id) return;
  review.dataset.job = id;
  try {
    const rows = await fetchJson(`/api/jobs/${id}/review`);
    if (currentJobId !== id || review.dataset.job !== id) return;
    const list = $('#review-lines');
    list.replaceChildren();
    for (const [start, end, original, translation] of rows) {
      const label = document.createElement('label');
      label.textContent = `${start.toFixed(1)}s · ${original}`;
      const input = document.createElement('textarea');
      input.value = translation;
      input.required = true;
      input.maxLength = 2000;
      if (preset !== 'natural') {
        const speaker = document.createElement('input');
        speaker.type = 'number';
        speaker.min = 1;
        speaker.max = 99;
        speaker.value = 1;
        speaker.required = true;
        speaker.setAttribute('aria-label', 'Speaker number');
        label.append(' · Speaker ', speaker);
      }
      label.append(input);
      list.append(label);
    }
    $('#review-error').textContent = '';
    review.classList.remove('hidden');
  } catch (error) {
    delete review.dataset.job;
    $('#job-message').textContent = error.message;
  }
}

review.addEventListener('submit', async event => {
  event.preventDefault();
  const button = review.querySelector('button');
  button.disabled = true;
  try {
    const texts = Array.from(review.querySelectorAll('textarea'), node => node.value);
    const speakers = Array.from(review.querySelectorAll('input'), node => node.value).join(',');
    await fetchJson(`/api/jobs/${currentJobId}/resume?speakers=${speakers}`, {
      method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(texts)
    });
    review.classList.add('hidden');
  } catch (error) {
    $('#review-error').textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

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
    $('#new-job-button').classList.add('hidden');
    pollTimer = window.setInterval(pollJob, 1500);
    await pollJob();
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
  if (job.stage === 'review') openReview(job.id, job.voice_preset);
  else {
    delete review.dataset.job;
    review.classList.add('hidden');
  }
  $('#job-title').textContent = job.status === 'complete' ? 'Your Turkish video is ready' : job.status === 'failed' ? 'The job needs attention' : job.status === 'cancelled' ? 'Job cancelled' : 'Preparing your dub';
  $('#job-message').textContent = job.message || 'Processing locally…';
  $('#job-progress').style.width = `${job.progress || 0}%`;
  document.querySelectorAll('[data-stage]').forEach((element) => {
    element.classList.toggle('active', element.dataset.stage === job.stage);
    const order = ['separating', 'transcribing', 'translating', 'review', 'synthesizing', 'rendering'];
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
  window.clearInterval(pollTimer);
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

// Each page has its own ID so closing one of several tabs leaves the others running.
const tabId = crypto.randomUUID();
function notifyStudio(leaving = false) {
  return fetch(`/api/session/${tabId}?leaving=${leaving}`, {
    method: 'POST', keepalive: true, headers: {'X-Studio-Action': 'session'}
  }).catch(() => {});
}
let heartbeat;
window.addEventListener('pageshow', () => {
  notifyStudio();
  heartbeat = window.setInterval(() => notifyStudio(), 20000);
});
window.addEventListener('pagehide', () => {
  window.clearInterval(heartbeat);
  notifyStudio(true);
});
$('#stop-studio').addEventListener('click', async () => {
  if (!window.confirm('Stop Studio and cancel any running job?')) return;
  try {
    await fetchJson('/api/shutdown', {method:'POST', headers:{'X-Studio-Action':'stop'}});
    window.clearInterval(heartbeat);
    window.clearInterval(pollTimer);
    localStorage.removeItem('turkishDubJobId');
    document.querySelector('main').textContent = 'Studio is shutting down. Close this tab. Run start.bat to open Studio again.';
  } catch (error) {
    window.alert('Could not contact Studio. Run stop.bat to check the server.');
  }
});
