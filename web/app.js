'use strict';

/* ========================================================================
   ПЕРО — front-end
   ===================================================================== */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const CONFIG_DEFAULTS = {
  page_w: 210, page_h: 297,
  margin_l: 20, margin_r: 20, margin_t: 20, margin_b: 20,
  frame: true, frame_margin: 10, frame_width: 0.35, ruled_lines: false,
  lines: 28, pitch: 8.5, first_baseline: 0, x_height: 4,
  first_page_line: 1,
  char_spacing: 0, word_spacing: 0.8, jitter: 0.1, slant: 0,
  indent: 0, para_gap: 0, heading_scale: 1.0, bold_strength: 0.18,
  heading_bold: true, bold_text: false, h1_before: 0, h1_after: 0, h2_before: 0, h2_after: 0,
  connect: true, connect_capitals: false, variants: true, variant_mode: 'vivid', smart_spacing: true,
  hyphenate: true, language: 'auto', align: 'left', fill_lines: true,
  feed_xy: 5000, feed_z: 8000, pen_down: 5, pen_up: 0,
  y_flip: false, flip_x: false, invert_mode: 'mirror', rotate: 0,
  transform_scope: 'all', transform_pages: '',
  origin_x: 0, origin_y: 0, origin_g92: false, axis_command: '', return_home: true,
  optimize: true, bridge: 0.45, line_width: 0.35, simplify_mm: 0.06,
  skip_title: false, title_marker: '^\\s*1\\.\\s', indent_numbered: false,
  include_tables: true
};

const PRESETS = [
  { id: 'a4', w: 210, h: 297 },
  { id: 'a5', w: 148, h: 210 },
  { id: 'letter', w: 215.9, h: 279.4 },
  { id: 'field', w: 203, h: 282 }
];

const state = {
  doc: null,
  fileDoc: null,
  textDoc: null,
  sourceMode: localStorage.getItem('pero.sourceMode') === 'text' ? 'text' : 'doc',
  textSyncTimer: null,
  textSyncSeq: 0,
  fonts: [],
  fontId: localStorage.getItem('pero.font') || 'czizh',
  config: { ...CONFIG_DEFAULTS },
  formats: { svg: true, gcode: true, pdf: true, zip: true },
  page: 1,
  pagesTotal: 0,
  preview: null,
  previewUrl: null,
  previewSeq: 0,
  previewTimer: null,
  previewAbort: null,
  zoomPct: null,
  fitPct: 1,
  guides: true,
  job: null,
  lastJob: null,
  busy: false,
  uploading: false,
  pollTimer: null
};

/* --------------------------------------------------------------- helpers */

function deepMergeConfig(raw) {
  const out = { ...CONFIG_DEFAULTS };
  if (!raw || typeof raw !== 'object') return out;
  for (const key of Object.keys(CONFIG_DEFAULTS)) {
    if (!(key in raw)) continue;
    const def = CONFIG_DEFAULTS[key];
    let v = raw[key];
    if (typeof def === 'number') {
      v = Number(v);
      if (!Number.isFinite(v)) continue;
    } else if (typeof def === 'boolean') {
      v = Boolean(v);
    } else if (typeof def === 'string') {
      v = String(v);
    }
    out[key] = v;
  }
  return out;
}

function loadConfig() {
  try {
    const raw = localStorage.getItem('pero.config.v1');
    state.config = deepMergeConfig(raw ? JSON.parse(raw) : null);
  } catch (_) {
    state.config = { ...CONFIG_DEFAULTS };
  }
}

function saveConfig() {
  try { localStorage.setItem('pero.config.v1', JSON.stringify(state.config)); } catch (_) {}
  try { localStorage.setItem('pero.font', state.fontId); } catch (_) {}
}

function fmt(n, digits = 0) {
  if (!Number.isFinite(Number(n))) return '—';
  return new Intl.NumberFormat('ru-RU', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  }).format(Number(n));
}

function fmtBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return n + ' Б';
  if (n < 1024 * 1024) return fmt(n / 1024, 1) + ' КБ';
  return fmt(n / (1024 * 1024), 1) + ' МБ';
}

function fmtTime(sec) {
  const s = Math.max(0, Number(sec) || 0);
  if (s < 60) return fmt(s, 0) + ' с';
  const m = s / 60;
  if (m < 60) return fmt(m, m < 10 ? 1 : 0) + ' мин';
  return fmt(m / 60, 1) + ' ч';
}

function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
}

function roundTo(v, step = 0.01) {
  return Math.round(Number(v) / step) * step;
}

function delay(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

async function api(url, options = {}) {
  const opts = { ...options };
  opts.headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  const res = await fetch(url, opts);
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { error: text || res.statusText }; }
  if (!res.ok || data.ok === false) {
    const error = new Error(data.error || `Ошибка ${res.status}`);
    error.status = res.status;
    error.data = data;
    throw error;
  }
  return data;
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || '').split(',').pop() || '');
    reader.onerror = () => reject(new Error('Не удалось прочитать файл.'));
    reader.readAsDataURL(file);
  });
}

let toastTimer = null;
function toast(message, kind = '', action = null) {
  const el = $('#toast');
  el.textContent = '';
  const hasAction = Boolean(action && action.label && typeof action.onClick === 'function');
  if (hasAction) {
    const span = document.createElement('span');
    span.className = 'toast-text';
    span.textContent = message;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'toast-action';
    btn.textContent = action.label;
    btn.addEventListener('click', () => {
      action.onClick();
    });
    el.append(span, btn);
  } else {
    el.textContent = message;
  }
  const cls = ['toast', 'show'];
  if (kind === 'error') cls.push('error');
  if (hasAction) cls.push('has-action');
  el.className = cls.join(' ');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    const hideCls = ['toast'];
    if (kind === 'error') hideCls.push('error');
    el.className = hideCls.join(' ');
  }, hasAction ? 8000 : 3800);
}

/* ------------------------------------------------------------------ boot */

let desktopHooked = false;
document.addEventListener('DOMContentLoaded', init);
document.addEventListener('paste', handleDocumentPaste);
document.addEventListener('click', e => {
  const link = e.target.closest('a[download]');
  if (!link) return;
  if (window.handwrite?.onDownloadDone) return;
  const name = link.getAttribute('download') || fileBaseName(link.getAttribute('href'));
  if (name) toast(`Скачивание начато: ${name}`);
});
window.addEventListener('pywebviewready', initDesktop);
setTimeout(initDesktop, 1200);

function initDesktop() {
  const api = window.pywebview?.api || window.handwrite;
  if (!api) return;
  const data = document.getElementById('btnData');
  if (data) data.hidden = false;
  const dataFoot = document.getElementById('btnDataFoot');
  if (dataFoot) dataFoot.hidden = false;
  const power = document.getElementById('btnShutdown');
  if (power) power.title = 'Закрыть Handwrite-plot';
  if (!desktopHooked && window.handwrite?.onDownloadDone) {
    desktopHooked = true;
    window.handwrite.onDownloadDone(info => {
      if (!info) return;
      if (info.state === 'completed') {
        const name = info.filename || 'файл';
        toast(`Сохранено: ${name}`, '', {
          label: 'Показать в папке',
          onClick: () => {
            window.handwrite?.showInFolder?.(info.path);
          }
        });
      } else if (info.state === 'interrupted') {
        toast(`Не удалось сохранить: ${info.filename || 'файл'}`, 'error');
      }
    });
  }
}

async function init() {
  loadConfig();
  bindUI();
  syncControls();
  try {
    await api('/api/health');
  } catch (e) {
    toast('Сервер не отвечает. Запустите run.ps1.', 'error');
    return;
  }
  await loadFonts();
  refreshJobsHistory();
  checkUpdate();
  const params = new URLSearchParams(location.search);
  let qOrientation = false;
  if (params.has('rotate')) {
    const r = Number(params.get('rotate'));
    if ([-90, 0, 90].includes(r)) { state.config.rotate = r; qOrientation = true; }
  }
  if (params.get('flip_x') === '1') { state.config.flip_x = true; qOrientation = true; }
  if (params.get('y_flip') === '1') { state.config.y_flip = true; qOrientation = true; }
  if (['all', 'odd', 'even', 'custom'].includes(params.get('scope'))) {
    state.config.transform_scope = params.get('scope');
    qOrientation = true;
  }
  if (params.has('pages')) { state.config.transform_pages = params.get('pages'); qOrientation = true; }
  if (qOrientation) { syncControls(); saveConfig(); }
  const tab = params.get('tab');
  if (tab && ['sheet', 'lines', 'hand', 'plot'].includes(tab)) activateTab(tab);
  const jobParam = params.get('job');
  if (jobParam) {
    try {
      const res = await api('/api/jobs/' + jobParam);
      if (res.job?.status === 'done') {
        renderResult(res.job);
        openModal('resultModal');
        return;
      }
    } catch (_) {}
  }
  if (params.get('demo') === '1') {
    await openDemo();
    if (params.get('autogen') === '1') setTimeout(() => $('#btnGenerate').click(), 1400);
    return;
  }
  loadTextDraft();
  if (state.sourceMode === 'text') {
    setSourceMode('text', { sync: false });
    if (($('#textEditor')?.value || '').trim()) {
      await syncTextDoc();
      return;
    }
    showEmpty();
    return;
  }
  const saved = localStorage.getItem('pero.doc');
  if (saved) {
    try {
      const res = await api('/api/docs/' + saved);
      if (res.doc) {
        if (res.doc.source_mode === 'text') {
          state.textDoc = res.doc;
          if (($('#textEditor')?.value || '').trim()) {
            setSourceMode('text', { sync: false });
            setTextDocActive(res.doc);
            return;
          }
        } else {
          setDoc(res.doc);
          return;
        }
      }
    } catch (_) {}
    try { localStorage.removeItem('pero.doc'); } catch (_) {}
  }
  showEmpty();
}

/* ------------------------------------------------------------- static UI */

function bindUI() {
  // tabs
  $$('.tab').forEach(tab => {
    tab.addEventListener('click', () => activateTab(tab.dataset.tab));
  });

  // source mode (document vs direct text)
  $$('[data-source-mode]').forEach(btn => {
    btn.addEventListener('click', () => setSourceMode(btn.dataset.sourceMode, { focus: btn.dataset.sourceMode === 'text' }));
  });
  $('#btnEmptyText')?.addEventListener('click', () => setSourceMode('text', { focus: true }));
  $('#textEditor')?.addEventListener('input', onTextEditorInput);
  $('#textTitleInput')?.addEventListener('input', onTextEditorInput);
  $('#btnClearText')?.addEventListener('click', clearTextDraft);

  // all config fields
  $$('[data-key]').forEach(el => {
    const ev = (el.type === 'range' || el.type === 'text' || el.type === 'number') ? 'input' : 'change';
    el.addEventListener(ev, () => onField(el));
    if (el.type === 'number') {
      el.addEventListener('change', () => {
        if (!el.value.trim() && el.dataset.key in state.config) {
          el.value = state.config[el.dataset.key];
        }
      });
    }
    if (el.type === 'range') updateRangeOut(el);
  });

  // auto baseline
  $('#autoBaseline').addEventListener('change', onAutoBaseline);
  $('#frameToggle').addEventListener('change', () => {
    $('#frameFields').hidden = !state.config.frame;
  });

  // presets + orientation
  $('#presetRow').addEventListener('click', e => {
    const btn = e.target.closest('[data-preset]');
    if (!btn) return;
    if (btn.dataset.preset === 'custom') {
      markPreset('custom');
      document.querySelector('[data-key="page_w"]')?.focus();
      return;
    }
    if (btn.dataset.w) {
      state.config.page_w = Number(btn.dataset.w);
      state.config.page_h = Number(btn.dataset.h);
      syncControls();
      saveConfig();
      schedulePreview();
    }
  });
  $('#btnOrient').addEventListener('click', () => {
    const w = state.config.page_w;
    state.config.page_w = state.config.page_h;
    state.config.page_h = w;
    state.config.frame_margin = Math.min(state.config.frame_margin,
      Math.max(0, Math.min(state.config.page_w, state.config.page_h) / 2 - 1));
    syncControls();
    saveConfig();
    schedulePreview();
  });

  // grid helpers
  $('#btnFitPitch').addEventListener('click', fitPitch);
  $('#btnHalfPitch').addEventListener('click', () => {
    state.config.x_height = roundTo(state.config.pitch / 2, 0.05);
    syncControls();
    saveConfig();
    schedulePreview();
  });
  $('#btnResetGrid').addEventListener('click', () => {
    state.config.lines = 28;
    state.config.pitch = 8.5;
    state.config.x_height = 4;
    state.config.first_baseline = 0;
    state.config.first_page_line = 1;
    syncControls();
    saveConfig();
    schedulePreview();
  });

  // page orientation
  $('#rotateRow').addEventListener('click', e => {
    const btn = e.target.closest('[data-rotate]');
    if (!btn) return;
    state.config.rotate = Number(btn.dataset.rotate) || 0;
    syncRotationButtons();
    saveConfig();
    schedulePreview();
  });

  // source
  $('#fileInput').addEventListener('change', e => {
    const f = e.target.files?.[0];
    if (f) uploadDoc(f);
    e.target.value = '';
  });
  $('#fontInput').addEventListener('change', e => {
    const f = e.target.files?.[0];
    if (f) uploadFont(f);
    e.target.value = '';
  });
  $('#btnDemo').addEventListener('click', e => { e.stopPropagation(); openDemo(); });
  $('#btnEmptyDemo').addEventListener('click', openDemo);
  $('#btnEmptyUpload').addEventListener('click', () => $('#fileInput').click());
  $('#btnReplace').addEventListener('click', () => $('#fileInput').click());

  const dz = $('#dropzone');
  dz.addEventListener('click', e => {
    if (e.target.closest('button')) return;
    $('#fileInput').click();
  });
  dz.addEventListener('keydown', e => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('#fileInput').click(); }
  });
  ['dragenter', 'dragover'].forEach(ev => dz.addEventListener(ev, e => {
    e.preventDefault(); e.stopPropagation(); dz.classList.add('drag');
  }));
  ['dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, e => {
    e.preventDefault(); e.stopPropagation(); dz.classList.remove('drag');
  }));
  dz.addEventListener('drop', e => {
    const f = e.dataTransfer?.files?.[0];
    if (f) uploadDoc(f);
  });

  // preview tools
  $('#btnGuides').addEventListener('click', () => {
    state.guides = !state.guides;
    $('#btnGuides').classList.toggle('active', state.guides);
    requestPreview();
  });
  $('#zoomIn').addEventListener('click', () => {
    const cur = state.zoomPct == null ? state.fitPct : state.zoomPct;
    state.zoomPct = Math.min(3, cur + 0.1);
    fitPreview();
  });
  $('#zoomOut').addEventListener('click', () => {
    const cur = state.zoomPct == null ? state.fitPct : state.zoomPct;
    state.zoomPct = Math.max(0.01, cur - 0.1);
    fitPreview();
  });
  $('#btnFit').addEventListener('click', () => { state.zoomPct = null; fitPreview(); });
  $('#zoomInput').addEventListener('change', applyZoomInput);
  $('#zoomInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); applyZoomInput(); e.target.blur(); }
  });
  $('#prevPage').addEventListener('click', () => goPage(-1));
  $('#nextPage').addEventListener('click', () => goPage(1));

  // output formats
  $$('[data-format]').forEach(el => {
    el.checked = Boolean(state.formats[el.dataset.format]);
    el.addEventListener('change', () => {
      state.formats[el.dataset.format] = el.checked;
      if (!['svg', 'gcode', 'pdf'].some(k => state.formats[k])) {
        el.checked = true;
        state.formats[el.dataset.format] = true;
        toast('Нужен хотя бы один формат.', 'error');
      }
    });
  });
  $('#btnGenerate').addEventListener('click', generate);
  $('#btnExportSettings').addEventListener('click', exportSettings);
  $('#btnImportSettings').addEventListener('click', () => $('#settingsInput').click());
  $('#settingsInput').addEventListener('change', e => {
    const f = e.target.files?.[0];
    if (f) importSettings(f);
    e.target.value = '';
  });
  $('#btnResetAll').addEventListener('click', resetAll);
  $('#btnHelp').addEventListener('click', () => openModal('helpModal'));
  $('#btnShutdown').addEventListener('click', () => {
    $('#shutdownWarning').hidden = !state.busy;
    openModal('shutdownModal');
  });
  $('#btnShutdownConfirm').addEventListener('click', shutdownApp);
  $('#btnData').addEventListener('click', () => {
    if (window.handwrite?.openData) window.handwrite.openData();
    else window.pywebview?.api?.open_data?.();
  });
  $('#btnDataFoot').addEventListener('click', () => {
    if (window.handwrite?.openData) window.handwrite.openData();
    else window.pywebview?.api?.open_data?.();
  });
  $('#btnResult').addEventListener('click', async () => {
    if (!state.lastJob) {
      $('#resultBody').innerHTML = '<div class="jobs-history" id="jobsHistory"></div>';
    }
    openModal('resultModal');
    await refreshJobsHistory();
  });

  // modal close
  $$('[data-close]').forEach(el => el.addEventListener('click', () => closeModal(el.dataset.close)));
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      closeModal('helpModal'); closeModal('resultModal'); closeModal('updateModal'); closeModal('shutdownModal');
    }
    if (!state.preview || ['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
    if (e.key === 'ArrowLeft') goPage(-1);
    if (e.key === 'ArrowRight') goPage(1);
  });
  window.addEventListener('resize', fitPreview);
}

function activateTab(name) {
  $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
  $$('.panel').forEach(p => {
    const on = p.dataset.panel === name;
    p.classList.toggle('active', on);
    p.hidden = !on;
  });
}

function syncControls() {
  $$('[data-key]').forEach(el => {
    const key = el.dataset.key;
    if (!(key in state.config)) return;
    if (el.type === 'checkbox') el.checked = Boolean(state.config[key]);
    else el.value = state.config[key];
    if (el.type === 'range') updateRangeOut(el);
  });
  $('#frameFields').hidden = !state.config.frame;
  const auto = !state.config.first_baseline;
  $('#autoBaseline').checked = auto;
  $('#baselineInput').disabled = auto;
  if (auto && state.preview?.info) {
    $('#baselineInput').value = Number(state.preview.info.first_baseline || 0).toFixed(1);
  }
  refreshPresetActive();
  syncRotationButtons();
  $('#transformPagesField').hidden = state.config.transform_scope !== 'custom';
  const vms = $('#variantModeSelect');
  if (vms) vms.disabled = !state.config.variants;
}

function syncRotationButtons() {
  const r = Number(state.config.rotate) || 0;
  $$('#rotateRow [data-rotate]').forEach(b => {
    b.classList.toggle('active', Number(b.dataset.rotate) === r);
  });
}

function onField(el) {
  const key = el.dataset.key;
  if (!(key in state.config)) return;
  let v;
  if (el.type === 'checkbox') v = el.checked;
  else if (el.type === 'number' || el.type === 'range') {
    const raw = el.value.replace(',', '.').trim();
    if (!raw || raw === '-' || raw === '+' || raw === '.') return;
    v = Number(raw);
    if (!Number.isFinite(v)) return;
  } else v = el.value;
  state.config[key] = v;
  if (el.type === 'range') updateRangeOut(el);
  if (key === 'page_w' || key === 'page_h') refreshPresetActive();
  if (key === 'frame') $('#frameFields').hidden = !v;
  if (key === 'transform_scope') $('#transformPagesField').hidden = v !== 'custom';
  if (key === 'variants') {
    const vms = $('#variantModeSelect');
    if (vms) vms.disabled = !v;
  }
  saveConfig();
  schedulePreview();
}

function updateRangeOut(el) {
  const out = document.querySelector(`[data-out="${el.dataset.key}"]`);
  if (!out) return;
  const v = Number(el.value);
  if (el.dataset.key === 'jitter') out.textContent = fmt(v, 2) + ' мм';
  else if (el.dataset.key === 'slant') out.textContent = fmt(v, 1) + '°';
  else out.textContent = fmt(v, 2);
}

function refreshPresetActive() {
  const w = state.config.page_w, h = state.config.page_h;
  let found = null;
  for (const p of PRESETS) {
    if ((Math.abs(w - p.w) < 0.6 && Math.abs(h - p.h) < 0.6) ||
        (Math.abs(w - p.h) < 0.6 && Math.abs(h - p.w) < 0.6)) {
      found = p.id;
      break;
    }
  }
  markPreset(found || 'custom');
}

function markPreset(id) {
  $$('#presetRow [data-preset]').forEach(b => b.classList.toggle('active', b.dataset.preset === id));
}

function onAutoBaseline() {
  const on = $('#autoBaseline').checked;
  if (on) {
    state.config.first_baseline = 0;
    $('#baselineInput').disabled = true;
    if (state.preview?.info) $('#baselineInput').value = Number(state.preview.info.first_baseline || 0).toFixed(1);
  } else {
    $('#baselineInput').disabled = false;
    const value = Number(state.preview?.info?.first_baseline) || Number($('#baselineInput').value) || 30;
    $('#baselineInput').value = value.toFixed(1);
    state.config.first_baseline = value;
  }
  saveConfig();
  schedulePreview();
}

function fitPitch() {
  const info = state.preview?.info;
  if (!info?.suggested_pitch) { toast('Сначала дождитесь предпросмотра.', 'error'); return; }
  const p = roundTo(info.suggested_pitch, 0.01);
  state.config.pitch = p;
  syncControls();
  saveConfig();
  schedulePreview();
  toast(`Шаг подогнан: ${fmt(p, 2)} мм`);
}

function showEmpty() {
  $('#emptyState').hidden = false;
  $('#sheetWrap').hidden = true;
  $('#previewTitle').textContent = 'Лист 1';
  $('#previewSub').textContent = state.sourceMode === 'text'
    ? 'Введите текст слева, чтобы увидеть раскладку'
    : 'Загрузите документ, чтобы увидеть раскладку';
  $('#pageCounter').textContent = '— / —';
  $('#btnGenerate').disabled = true;
  $('#docStatus').textContent = state.sourceMode === 'text' ? 'введите текст' : 'документ не загружен';
  $('#statsStrip').querySelectorAll('b').forEach(b => b.textContent = '—');
  $('#previewBadge').hidden = true;
}

function resetAll() {
  state.config = { ...CONFIG_DEFAULTS };
  state.formats = { svg: true, gcode: true, pdf: true, zip: true };
  state.fontId = 'czizh';
  state.page = 1;
  state.zoomPct = null;
  $$('[data-format]').forEach(el => { el.checked = true; });
  $('#pagesSpec').value = '';
  try {
    localStorage.removeItem('pero.config.v1');
    localStorage.setItem('pero.font', state.fontId);
  } catch (_) {}
  syncControls();
  $$('.font-card').forEach(c => c.classList.toggle('active', c.dataset.font === state.fontId));
  schedulePreview(30);
  toast('Настройки сброшены');
}

function exportSettings() {
  const font = state.fonts.find(f => f.id === state.fontId);
  const payload = {
    app: 'Handwrite-plot',
    version: 1,
    exported: new Date().toISOString(),
    font_id: state.fontId,
    font_name: font ? font.name : '',
    config: { ...state.config },
    formats: { ...state.formats },
    pages: ($('#pagesSpec').value || '').trim(),
    guides: Boolean(state.guides)
  };
  const base = state.doc?.filename
    ? state.doc.filename.replace(/\.[^.]+$/, '').replace(/[^\w\-.()\[\]А-Яа-яЁё ]+/g, '_').trim()
    : 'handwrite-plot';
  const filename = `${base || 'handwrite-plot'}-settings.json`;
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast('Настройки сохранены в файл');
}

async function importSettings(file) {
  if (!file.name.toLowerCase().endsWith('.json')) {
    toast('Нужен JSON-файл настроек.', 'error');
    return;
  }
  if (file.size > 2 * 1024 * 1024) {
    toast('Файл настроек слишком большой.', 'error');
    return;
  }
  let raw;
  try {
    raw = JSON.parse(await file.text());
  } catch (_) {
    toast('Не удалось прочитать JSON настроек.', 'error');
    return;
  }
  const cfgSource = raw && typeof raw === 'object'
    ? (raw.config && typeof raw.config === 'object' ? raw.config : raw)
    : null;
  if (!cfgSource || typeof cfgSource !== 'object' ||
      !Object.keys(CONFIG_DEFAULTS).some(k => k in cfgSource)) {
    toast('В файле нет настроек Handwrite-plot.', 'error');
    return;
  }

  state.config = deepMergeConfig(cfgSource);

  if (raw.formats && typeof raw.formats === 'object') {
    const nextFormats = {
      svg: Boolean(raw.formats.svg ?? true),
      gcode: Boolean(raw.formats.gcode ?? true),
      pdf: Boolean(raw.formats.pdf ?? true),
      zip: Boolean(raw.formats.zip ?? true)
    };
    if (!['svg', 'gcode', 'pdf'].some(k => nextFormats[k])) {
      nextFormats.svg = true;
    }
    state.formats = nextFormats;
    $$('[data-format]').forEach(el => { el.checked = Boolean(state.formats[el.dataset.format]); });
  }

  if (typeof raw.pages === 'string') {
    $('#pagesSpec').value = raw.pages;
  }

  if (typeof raw.guides === 'boolean') {
    state.guides = raw.guides;
    $('#btnGuides').classList.toggle('active', state.guides);
  }

  const wantedId = raw.font_id || raw.font?.id || '';
  const wantedName = String(raw.font_name || raw.font?.name || '').trim().toLowerCase();
  let matchedFont = state.fonts.find(f => f.id === wantedId);
  if (!matchedFont && wantedName) {
    matchedFont = state.fonts.find(f => (f.name || '').trim().toLowerCase() === wantedName);
  }
  let missingFont = '';
  if (matchedFont) {
    state.fontId = matchedFont.id;
  } else if (wantedName || wantedId) {
    missingFont = raw.font_name || raw.font?.name || wantedId;
  }

  syncControls();
  $$('.font-card').forEach(c => c.classList.toggle('active', c.dataset.font === state.fontId));
  saveConfig();
  schedulePreview(30);
  if (missingFont) {
    toast(`Настройки загружены, но шрифт «${missingFont}» не найден.`, 'error');
  } else {
    toast('Настройки загружены');
  }
}

/* ------------------------------------------------------------------ fonts */

async function loadFonts() {
  try {
    const data = await api('/api/fonts');
    state.fonts = data.fonts || [];
    if (!state.fonts.some(f => f.id === state.fontId)) {
      state.fontId = state.fonts.some(f => f.id === data.default) ? data.default : (state.fonts[0]?.id || 'czizh');
    }
    renderFonts();
    return true;
  } catch (e) {
    toast('Не удалось загрузить шрифты: ' + e.message, 'error');
    return false;
  }
}

function renderFonts() {
  const grid = $('#fontGrid');
  grid.innerHTML = '';
  for (const font of state.fonts) {
    const card = document.createElement('div');
    card.className = 'font-card' + (font.id === state.fontId ? ' active' : '');
    card.dataset.font = font.id;
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.title = font.desc || '';
    const preview = document.createElement('div');
    preview.className = 'font-preview';
    const img = document.createElement('img');
    img.src = font.specimen;
    img.alt = 'Образец ' + font.name;
    img.loading = 'lazy';
    img.onerror = () => { preview.style.display = 'none'; };
    preview.appendChild(img);
    const info = document.createElement('div');
    info.className = 'font-info';
    const name = document.createElement('div');
    name.className = 'font-name';
    name.textContent = font.name;
    if (font.tag) {
      const tag = document.createElement('span');
      tag.className = 'font-tag';
      tag.textContent = font.tag;
      name.appendChild(tag);
    }
    const meta = document.createElement('div');
    meta.className = 'font-meta';
    meta.textContent = `${fmt(font.glyphs)} глифов · ${font.variants ? font.variants + ' вариантов' : 'без вариантов'}`;
    info.append(name, meta);
    const check = document.createElement('span');
    check.className = 'font-check';
    check.textContent = '✓';
    card.append(preview, info, check);

    if (!font.builtin) {
      card.classList.add('has-actions');
      const actions = document.createElement('div');
      actions.className = 'font-actions';
      const variants = document.createElement('button');
      variants.type = 'button';
      variants.className = 'font-action';
      variants.textContent = 'V';
      variants.title = 'Добавить варианты';
      variants.setAttribute('aria-label', 'Добавить варианты');
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'font-action danger';
      del.textContent = '×';
      del.title = 'Удалить шрифт';
      del.setAttribute('aria-label', 'Удалить шрифт');
      const vinput = document.createElement('input');
      vinput.type = 'file';
      vinput.accept = '.json,application/json';
      vinput.hidden = true;
      variants.addEventListener('click', e => {
        e.stopPropagation();
        vinput.click();
      });
      vinput.addEventListener('change', e => {
        const f = e.target.files?.[0];
        if (f) uploadVariants(font, f);
        e.target.value = '';
      });
      del.addEventListener('click', e => {
        e.stopPropagation();
        deleteFont(font);
      });
      actions.append(variants, del);
      card.append(actions, vinput);
    }

    card.addEventListener('click', () => selectFont(font.id));
    card.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        selectFont(font.id);
      }
    });
    grid.appendChild(card);
  }
  const upload = document.createElement('label');
  upload.className = 'font-upload';
  upload.innerHTML = '<span>+</span> загрузить свой SVG-шрифт';
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = '.svg';
  input.hidden = true;
  input.addEventListener('change', e => {
    const f = e.target.files?.[0];
    if (f) uploadFont(f);
    e.target.value = '';
  });
  upload.appendChild(input);
  grid.appendChild(upload);
}

async function uploadVariants(font, file) {
  if (!file.name.toLowerCase().endsWith('.json')) {
    toast('Нужен JSON-файл вариантов.', 'error');
    return;
  }
  if (file.size > 4 * 1024 * 1024) {
    toast('Файл вариантов больше 4 МБ.', 'error');
    return;
  }
  toast('Загружаю варианты…');
  try {
    const data = await fileToBase64(file);
    await api(`/api/fonts/${font.id}/variants`, {
      method: 'POST',
      body: JSON.stringify({ filename: file.name, data })
    });
    await loadFonts();
  refreshJobsHistory();
  checkUpdate();
    selectFont(font.id);
    toast(`Варианты для «${font.name}» добавлены`);
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function deleteFont(font) {
  const en = document.documentElement.lang === 'en';
  const question = en ? `Delete font “${font.name}”?` : `Удалить шрифт «${font.name}»?`;
  if (!window.confirm(question)) return;
  try {
    await api(`/api/fonts/${font.id}`, { method: 'DELETE' });
    await loadFonts();
  refreshJobsHistory();
  checkUpdate();
    saveConfig();
    schedulePreview(30);
    toast(`Шрифт «${font.name}» удалён`);
  } catch (e) {
    toast(e.message, 'error');
  }
}

function selectFont(id) {
  state.fontId = id;
  saveConfig();
  $$('.font-card').forEach(c => c.classList.toggle('active', c.dataset.font === id));
  schedulePreview();
}

async function uploadFont(file) {
  if (!file.name.toLowerCase().endsWith('.svg')) { toast('Нужен SVG-шрифт.', 'error'); return; }
  if (file.size > 8 * 1024 * 1024) { toast('Шрифт больше 8 МБ.', 'error'); return; }
  toast('Загружаю шрифт…');
  try {
    const data = await fileToBase64(file);
    const res = await api('/api/fonts', {
      method: 'POST', body: JSON.stringify({ filename: file.name, data })
    });
    await loadFonts();
    selectFont(res.font.id);
    toast(`Шрифт «${res.font.name}» добавлен`);
  } catch (e) {
    toast(e.message, 'error');
  }
}

/* --------------------------------------------------------------- document */

async function uploadDoc(file) {
  if (state.uploading) return;
  const ext = (file.name.split('.').pop() || '').toLowerCase();
  if (!['docx', 'pdf', 'odt', 'md', 'txt'].includes(ext)) { toast('Нужен файл DOCX, PDF, ODT, MD или TXT.', 'error'); return; }
  if (file.size > 32 * 1024 * 1024) { toast('Файл больше 32 МБ.', 'error'); return; }
  state.uploading = true;
  $('#dropzone').classList.add('busy');
  try {
    const data = await fileToBase64(file);
    const res = await api('/api/upload', {
      method: 'POST',
      body: JSON.stringify({ filename: file.name, data })
    });
    setDoc(res.doc);
    toast(`Документ «${res.doc.filename}» загружен`);
  } catch (e) {
    toast(e.message, 'error');
  } finally {
    state.uploading = false;
    $('#dropzone').classList.remove('busy');
  }
}

const DOC_MIME_EXT = {
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
  'application/vnd.oasis.opendocument.text': 'odt',
  'application/pdf': 'pdf',
  'application/x-pdf': 'pdf',
  'text/markdown': 'md',
  'text/x-markdown': 'md',
  'text/plain': 'txt'
};

function documentExtension(file) {
  const name = (file?.name || '').toLowerCase();
  if (name.endsWith('.docx')) return 'docx';
  if (name.endsWith('.odt')) return 'odt';
  if (name.endsWith('.pdf')) return 'pdf';
  if (name.endsWith('.md')) return 'md';
  if (name.endsWith('.txt')) return 'txt';
  return DOC_MIME_EXT[(file?.type || '').toLowerCase()] || '';
}

function clipboardDocument(file) {
  if (!file || state.uploading) return null;
  const ext = documentExtension(file);
  if (!ext) return null;
  const name = (file.name || '').toLowerCase();
  if (name.endsWith(`.${ext}`)) return file;
  const base = (file.name || 'clipboard').replace(/\.[^.]+$/, '') || 'clipboard';
  try {
    return new File([file], `${base}.${ext}`, {
      type: file.type || (ext === 'pdf' ? 'application/pdf'
        : 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
      lastModified: file.lastModified || Date.now()
    });
  } catch (_) {
    return null;
  }
}

function handleDocumentPaste(event) {
  if (state.uploading) return;
  const dt = event.clipboardData;
  if (!dt) return;
  const candidates = [];
  for (const item of Array.from(dt.items || [])) {
    if (item.kind !== 'file') continue;
    const file = item.getAsFile();
    if (file) candidates.push(file);
  }
  for (const file of Array.from(dt.files || [])) candidates.push(file);
  for (const file of candidates) {
    const doc = clipboardDocument(file);
    if (!doc) continue;
    event.preventDefault();
    uploadDoc(doc);
    return;
  }
}

async function openDemo() {
  if (state.uploading) return;
  state.uploading = true;
  try {
    const res = await api('/api/demo', { method: 'POST', body: '{}' });
    setDoc(res.doc);
    toast('Открыт демонстрационный документ');
  } catch (e) {
    toast(e.message, 'error');
  } finally {
    state.uploading = false;
  }
}

function loadTextDraft() {
  const ed = $('#textEditor');
  const titleEl = $('#textTitleInput');
  if (ed) {
    try { ed.value = localStorage.getItem('pero.text.draft') || ''; } catch (_) {}
  }
  if (titleEl) {
    try { titleEl.value = localStorage.getItem('pero.text.title') || ''; } catch (_) {}
  }
  updateTextStats();
}

function updateTextStats() {
  const el = $('#textStats');
  const text = $('#textEditor')?.value || '';
  if (!el) return;
  const chars = text.replace(/\s+/g, '').length;
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  el.textContent = `${fmt(chars)} знаков · ${fmt(words)} ${plural(words, 'слово', 'слова', 'слов')}`;
}

function setSourceMode(mode, { focus = false, sync = true } = {}) {
  const next = mode === 'text' ? 'text' : 'doc';
  state.sourceMode = next;
  try { localStorage.setItem('pero.sourceMode', next); } catch (_) {}
  $$('[data-source-mode]').forEach(b => b.classList.toggle('active', b.dataset.sourceMode === next));
  const docBox = $('#docModeBox');
  const textBox = $('#textModeBox');
  if (docBox) docBox.hidden = next !== 'doc';
  if (textBox) textBox.hidden = next !== 'text';
  if (next === 'text') {
    if (focus) setTimeout(() => $('#textEditor')?.focus(), 20);
    if (sync) {
      const val = ($('#textEditor')?.value || '').trim();
      if (val) syncTextDoc();
      else {
        state.doc = null;
        showEmpty();
      }
    }
  } else {
    if (sync) {
      if (state.fileDoc) setDoc(state.fileDoc, { switchMode: false });
      else {
        state.doc = null;
        $('#dropzone').hidden = false;
        $('#docCard').hidden = true;
        showEmpty();
      }
    }
  }
}

function onTextEditorInput() {
  updateTextStats();
  const text = $('#textEditor')?.value || '';
  const title = $('#textTitleInput')?.value || '';
  try {
    localStorage.setItem('pero.text.draft', text);
    localStorage.setItem('pero.text.title', title);
  } catch (_) {}
  clearTimeout(state.textSyncTimer);
  if (!text.trim()) {
    state.textDoc = null;
    if (state.sourceMode === 'text') {
      state.doc = null;
      showEmpty();
    }
    return;
  }
  state.textSyncTimer = setTimeout(() => { syncTextDoc(); }, 450);
}

function clearTextDraft() {
  const ed = $('#textEditor');
  const titleEl = $('#textTitleInput');
  if (ed) ed.value = '';
  if (titleEl) titleEl.value = '';
  try {
    localStorage.removeItem('pero.text.draft');
    localStorage.removeItem('pero.text.title');
  } catch (_) {}
  updateTextStats();
  clearTimeout(state.textSyncTimer);
  state.textDoc = null;
  if (state.sourceMode === 'text') {
    state.doc = null;
    showEmpty();
  }
  ed?.focus();
}

function setTextDocActive(doc) {
  state.textDoc = doc;
  state.doc = doc;
  state.preview = null;
  $('#docStatus').textContent = doc.filename;
  $('#emptyState').hidden = true;
  $('#resultInline').hidden = true;
  $('#jobProgress').hidden = true;
  $('#previewSub').textContent = doc.filename;
  schedulePreview(40);
}

async function syncTextDoc() {
  const text = $('#textEditor')?.value || '';
  const title = ($('#textTitleInput')?.value || '').trim();
  if (!text.trim()) {
    state.textDoc = null;
    if (state.sourceMode === 'text') {
      state.doc = null;
      showEmpty();
    }
    return;
  }
  const seq = ++state.textSyncSeq;
  try {
    const res = await api('/api/text', {
      method: 'POST',
      body: JSON.stringify({
        text,
        title,
        doc_id: state.textDoc?.id || ''
      })
    });
    if (seq !== state.textSyncSeq || state.sourceMode !== 'text') return;
    setTextDocActive(res.doc);
  } catch (e) {
    if (seq === state.textSyncSeq) toast(e.message, 'error');
  }
}

function setDoc(doc, { switchMode = true } = {}) {
  state.fileDoc = doc;
  state.doc = doc;
  state.page = 1;
  state.zoomPct = null;
  state.preview = null;
  state.pagesTotal = 0;
  if (switchMode && state.sourceMode !== 'doc') {
    setSourceMode('doc', { sync: false });
  }
  try { localStorage.setItem('pero.doc', doc.id); } catch (_) {}
  $('#dropzone').hidden = true;
  $('#docCard').hidden = false;
  $('#docCard').querySelector('.doc-icon').textContent = ({
    PDF: 'P', ODT: 'O', MD: 'M', TXT: 'T'
  }[doc.kind] || 'W');
  $('#docName').textContent = doc.filename;
  const bits = [doc.kind, fmtBytes(doc.size), fmt(doc.chars) + ' зн.'];
  if (doc.kind === 'PDF' && doc.pages) bits.push(doc.pages + ' стр.');
  $('#docMeta').textContent = bits.join(' · ');
  $('#docStatus').textContent = doc.filename;
  $('#btnGenerate').disabled = true;
  $('#resultInline').hidden = true;
  $('#jobProgress').hidden = true;
  $('#emptyState').hidden = true;
  $('#previewSub').textContent = doc.filename;
  $('#previewTitle').textContent = 'Лист 1';
  schedulePreview(50);
  if (window.innerWidth < 980) {
    setTimeout(() => $('.stage')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 250);
  }
}

/* --------------------------------------------------------------- preview */

function schedulePreview(ms = 420) {
  if (!state.doc) return;
  clearTimeout(state.previewTimer);
  state.previewTimer = setTimeout(requestPreview, ms);
}

async function requestPreview() {
  if (!state.doc) return;
  const seq = ++state.previewSeq;
  if (state.previewAbort) state.previewAbort.abort();
  const controller = new AbortController();
  state.previewAbort = controller;
  setLoading(true);
  try {
    const data = await api('/api/preview', {
      method: 'POST',
      signal: controller.signal,
      body: JSON.stringify({
        doc_id: state.doc.id,
        font_id: state.fontId,
        config: state.config,
        page: state.page,
        guides: state.guides
      })
    });
    if (seq !== state.previewSeq) return;
    applyPreview(data);
  } catch (e) {
    if (e.name === 'AbortError') return;
    if (seq === state.previewSeq) {
      setLoading(false);
      toast(e.message, 'error');
    }
  }
}

function setLoading(on) {
  $('#previewLoading').hidden = !on;
}

function applyPreview(data) {
  state.preview = data;
  state.pagesTotal = Number(data.pages_total) || 1;
  state.page = Number(data.page) || 1;
  const svg = data.svg || '';
  const blob = new Blob([svg], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const old = state.previewUrl;
  const img = $('#previewImg');
  img.onload = () => {
    if (old) URL.revokeObjectURL(old);
    fitPreview();
  };
  state.previewUrl = url;
  img.src = url;

  $('#emptyState').hidden = true;
  $('#sheetWrap').hidden = false;
  $('#previewTitle').textContent = 'Лист ' + state.page;
  $('#previewSub').textContent = state.doc
    ? `${state.doc.filename} · ${state.pagesTotal} ${plural(state.pagesTotal, 'страница', 'страницы', 'страниц')}`
    : '';
  const tf = data.transform || {};
  const badge = $('#previewBadge');
  const hasTransform = Boolean(state.config.rotate || state.config.flip_x || state.config.y_flip);
  badge.hidden = !(tf.active || (hasTransform && tf.in_scope === false));
  badge.textContent = tf.active ? (tf.label || '') : 'страница без преобразования';
  badge.classList.toggle('gcode-only', Boolean(tf.active && !tf.rotate && (tf.flip_x || tf.flip_y)));
  badge.classList.toggle('muted', Boolean(!tf.active));
  $('#pageCounter').textContent = `${state.page} / ${state.pagesTotal}`;
  $('#prevPage').disabled = state.page <= 1;
  $('#nextPage').disabled = state.page >= state.pagesTotal;
  $('#btnGenerate').disabled = false;
  renderStats(data.page_stats);
  renderWarnings(data.warnings || []);
  renderFit(data.info || {});
  if (!state.config.first_baseline && data.info) {
    $('#baselineInput').value = Number(data.info.first_baseline || 0).toFixed(1);
  }
  setLoading(false);
}

function plural(n, one, few, many) {
  const a = Math.abs(n) % 100;
  const b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b === 1) return one;
  if (b >= 2 && b <= 4) return few;
  return many;
}

function renderStats(s) {
  if (!s) return;
  $('#statChars').textContent = fmt(s.chars);
  $('#statStrokes').textContent = fmt(s.strokes_raw || s.strokes);
  $('#statLifts').textContent = fmt(s.lifts);
  $('#statInk').textContent = fmt((s.ink_mm || 0) / 1000, 1);
  $('#statTime').textContent = fmt(Math.max(1, Math.ceil((s.est_sec || 0) / 60)));
}

function renderWarnings(list) {
  const box = $('#warnings');
  if (!list || !list.length) {
    box.innerHTML = '<span class="ok-note"><i></i>Всё помещается в лист</span>';
    return;
  }
  box.innerHTML = list.map(w => {
    const cls = w.level === 'error' ? 'error-note' : w.level === 'info' ? 'info-note' : 'warn-note';
    const mark = w.level === 'error' ? '!' : w.level === 'info' ? 'i' : '!';
    return `<span class="${cls}" title="${escapeHtml(w.text)}"><b>${mark}</b>${escapeHtml(w.text)}</span>`;
  }).join('');
}

function renderFit(info) {
  const pct = Math.max(0, Number(info.fill_pct) || 0);
  const bar = $('#fitBar');
  const card = $('#fitCard');
  $('#fitPct').textContent = fmt(pct, 0) + '%';
  bar.style.width = Math.min(100, pct) + '%';
  card.classList.toggle('bad', pct > 100.5 || (info.bottom_ink || 0) > (state.config.page_h || 297));
  const parts = [];
  if (info.max_lines) parts.push(`до ${info.max_lines} строк`);
  if (info.suggested_pitch) parts.push(`рекоменд. шаг ${fmt(info.suggested_pitch, 2)} мм`);
  const low = info.bottom_ink ? `низ ${fmt(info.bottom_ink, 1)} мм` : '';
  $('#fitText').textContent = [parts.join(' · '), low].filter(Boolean).join(' · ') || 'Сетка рассчитана';
}

function fitPreview() {
  if (!state.preview) return;
  const canvas = $('#canvas');
  const img = $('#previewImg');
  if (!canvas || !img) return;
  const cs = getComputedStyle(canvas);
  const padX = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
  const padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
  const availW = Math.max(160, canvas.clientWidth - padX - 2);
  const availH = Math.max(160, canvas.clientHeight - padY - 2);
  const pw = Number(state.preview?.page_w) || Number(state.config.page_w) || 210;
  const ph = Number(state.preview?.page_h) || Number(state.config.page_h) || 297;
  // 100% = physical CSS size at 96 dpi: 210 mm -> 793.7 px, 297 mm -> 1122.5 px.
  // This avoids depending on the browser's SVG naturalWidth, which can vary.
  const baseW = pw * (96 / 25.4);
  const baseH = ph * (96 / 25.4);
  const fit = Math.min(availW / baseW, availH / baseH, 3.0);
  state.fitPct = fit;
  const total = state.zoomPct == null ? fit : Math.max(0.01, state.zoomPct);
  img.style.width = (baseW * total) + 'px';
  img.style.height = 'auto';
  $('#zoomInput').value = String(Math.round(total * 100));
}

function applyZoomInput() {
  const input = $('#zoomInput');
  const raw = String(input.value || '').replace(',', '.').replace('%', '').trim();
  let pct = Number(raw);
  if (!Number.isFinite(pct) || pct <= 0) {
    input.value = String(Math.round((state.zoomPct == null ? state.fitPct : state.zoomPct) * 100));
    return;
  }
  pct = Math.max(1, Math.min(300, pct));
  state.zoomPct = pct / 100;
  fitPreview();
}

function goPage(delta) {
  if (!state.preview) return;
  const next = Math.max(1, Math.min(state.pagesTotal, state.page + delta));
  if (next === state.page) return;
  state.page = next;
  clearTimeout(state.previewTimer);
  requestPreview();
}

/* -------------------------------------------------------------- generate */

async function generate() {
  if (!state.doc || state.busy) return;
  const formats = { ...state.formats };
  if (!['svg', 'gcode', 'pdf'].some(k => formats[k])) {
    toast('Выберите хотя бы один формат.', 'error');
    return;
  }
  state.busy = true;
  $('#btnGenerate').disabled = true;
  $('#resultInline').hidden = true;
  $('#jobProgress').hidden = false;
  setJobProgress(0, 'Готовлю задание…');
  try {
    const res = await api('/api/generate', {
      method: 'POST',
      body: JSON.stringify({
        doc_id: state.doc.id,
        font_id: state.fontId,
        config: state.config,
        pages: $('#pagesSpec').value.trim(),
        formats
      })
    });
    state.job = res.job;
    await pollJob(res.job.id);
  } catch (e) {
    toast(e.message, 'error');
    setJobProgress(0, 'Ошибка');
    state.busy = false;
    $('#btnGenerate').disabled = false;
  }
}

function setJobProgress(p, message) {
  const pct = Math.max(0, Math.min(100, p * 100));
  $('#jobBar').style.width = pct + '%';
  $('#jobPct').textContent = Math.round(pct) + '%';
  if (message) $('#jobMessage').textContent = message;
}

async function pollJob(id) {
  let failures = 0;
  let rounds = 0;
  while (true) {
    rounds++;
    if (rounds > 2400) {
      toast('Генерация идёт слишком долго. Проверьте папку data/jobs.', 'error');
      state.busy = false;
      $('#btnGenerate').disabled = false;
      return;
    }
    await delay(650);
    let data;
    try {
      data = await api('/api/jobs/' + id);
      failures = 0;
    } catch (e) {
      failures++;
      if (failures >= 5) {
        toast('Потеряна связь с заданием: ' + e.message, 'error');
        state.busy = false;
        $('#btnGenerate').disabled = false;
        return;
      }
      continue;
    }
    const job = data.job;
    state.job = job;
    setJobProgress(job.progress || 0, job.message || 'Готовлю…');
    if (job.status === 'done') {
      state.lastJob = job;
      state.busy = false;
      $('#btnGenerate').disabled = false;
      setJobProgress(1, 'Готово');
      renderResult(job);
      toast(`Готово: ${job.pages.length} ${plural(job.pages.length, 'лист', 'листа', 'листов')}`);
      setTimeout(() => { $('#jobProgress').hidden = true; }, 1200);
      return;
    }
    if (job.status === 'error') {
      state.busy = false;
      $('#btnGenerate').disabled = false;
      setJobProgress(0, 'Ошибка');
      toast(job.error || 'Не удалось сгенерировать листы.', 'error');
      return;
    }
  }
}

function fileBaseName(url) {
  const clean = String(url || '').split('?')[0];
  return clean.slice(clean.lastIndexOf('/') + 1);
}

function renderResult(job) {
  $('#btnResult').hidden = false;
  $('#resultInline').hidden = false;
  const pages = job.pages || [];
  const stats = job.stats || {};
  const zip = job.archive;
  const zipName = job.archive_name || '';
  const allPdf = job.all_pdf;
  const allPdfName = job.all_pdf_name || '';
  $('#resultInline').innerHTML = `
    <span class="check-badge">✓</span>
    <div class="result-copy">
      <h4>Готово: ${pages.length} ${plural(pages.length, 'лист', 'листа', 'листов')}</h4>
      <p>${fmt(stats.chars)} знаков · ${fmt(stats.lifts)} подъёмов · ${fmt((stats.ink_mm || 0) / 1000, 1)} м линии</p>
    </div>
    ${zip ? `<a class="primary-btn" href="${zip}" download="${escapeHtml(zipName)}">Скачать ZIP</a>` : ''}
    <button class="ghost-btn" id="btnOpenResult">Все файлы</button>
  `;
  $('#btnOpenResult').addEventListener('click', () => {
    openModal('resultModal');
    refreshJobsHistory();
  });

  const statCards = [
    ['Листов', fmt(stats.pages || pages.length)],
    ['Знаков', fmt(stats.chars)],
    ['Подъёмов', fmt(stats.lifts)],
    ['Время', fmtTime(stats.est_sec)]
  ];
  const rows = pages.map(p => {
    const st = p.stats || {};
    const orient = p.orientation?.active ? ' · ' + p.orientation.label : '';
    const links = [];
    if (p.files?.svg) links.push(`<a class="file-link" href="${p.files.svg}" download="${escapeHtml(fileBaseName(p.files.svg))}">SVG</a>`);
    if (p.files?.gcode) links.push(`<a class="file-link" href="${p.files.gcode}" download="${escapeHtml(fileBaseName(p.files.gcode))}">G-code</a>`);
    if (p.files?.pdf) links.push(`<a class="file-link" href="${p.files.pdf}" download="${escapeHtml(fileBaseName(p.files.pdf))}">PDF</a>`);
    return `
      <div class="page-row">
        <span class="page-num">${String(p.n).padStart(2, '0')}</span>
        <div class="page-row-main">
          <b>Лист ${p.n}${escapeHtml(orient)}</b>
          <span>${fmt(st.chars)} зн. · ${fmt(st.lifts)} подъёмов · ${fmt((st.ink_mm || 0) / 1000, 1)} м</span>
        </div>
        <div class="file-links">${links.join('') || '—'}</div>
      </div>`;
  }).join('');

  $('#resultBody').innerHTML = `
    <div class="result-hero">
      <div class="big-check">✓</div>
      <div>
        <h3>${pages.length} ${plural(pages.length, 'лист', 'листа', 'листов')} готовы</h3>
        <p>${escapeHtml(job.doc?.filename || '')} · ${escapeHtml(job.font?.name || '')}</p>
      </div>
    </div>
    <div class="result-actions">
      ${zip ? `<a class="primary-btn" href="${zip}" download="${escapeHtml(zipName)}">Скачать архив</a>` : ''}
      ${allPdf ? `<a class="ghost-btn" href="${allPdf}" download="${escapeHtml(allPdfName)}">Общий PDF</a>` : ''}
      <button class="ghost-btn danger" id="btnDeleteCurrentJob" type="button">Удалить работу</button>
    </div>
    <div class="result-stats">
      ${statCards.map(([label, value]) => `<div class="result-stat"><b>${value}</b><span>${label}</span></div>`).join('')}
    </div>
    <div class="page-list">${rows || '<p class="muted">Нет файлов.</p>'}</div>
    <div class="jobs-history" id="jobsHistory"></div>
  `;
  $('#btnDeleteCurrentJob')?.addEventListener('click', () => deleteJobItem(job.id));
  refreshJobsHistory();
  if (new URLSearchParams(location.search).get('result') === '1') {
    setTimeout(() => openModal('resultModal'), 300);
  }
}

async function refreshJobsHistory() {
  try {
    const res = await api('/api/jobs');
    state.jobs = res.jobs || [];
    state.maxJobs = res.max_jobs ?? 5;
    if (state.jobs.length > 0) $('#btnResult').hidden = false;
    else if (!state.lastJob) $('#btnResult').hidden = true;
    renderJobsHistory();
  } catch (_) {}
}

function renderJobsHistory() {
  const host = $('#jobsHistory');
  if (!host) return;
  const jobs = state.jobs || [];
  const limitNote = state.maxJobs ? `автоочистка: до ${state.maxJobs}` : 'без лимита';
  const rows = jobs.map(j => {
    const title = j.doc_name || j.archive_name || j.id.slice(0, 8);
    const meta = `${j.pages_count || 0} ${plural(j.pages_count || 0, 'лист', 'листа', 'листов')} · ${fmtBytes(j.size_bytes || 0)}`;
    const zipBtn = j.archive
      ? `<a class="file-link" href="${j.archive}" download="${escapeHtml(j.archive_name || '')}">ZIP</a>`
      : '';
    const delBtn = (j.status === 'running' || j.status === 'queued')
      ? ''
      : `<button class="file-link danger" type="button" data-del-job="${escapeHtml(j.id)}">Удалить</button>`;
    return `
      <div class="page-row job-item">
        <div class="page-row-main">
          <b>${escapeHtml(title)}</b>
          <span>${escapeHtml(meta)}${j.font_name ? ' · ' + escapeHtml(j.font_name) : ''}</span>
        </div>
        <div class="file-links">${zipBtn}${delBtn}</div>
      </div>`;
  }).join('');

  host.innerHTML = `
    <div class="jobs-history-head">
      <div>
        <span class="section-label">Сохранённые работы (data/jobs)</span>
        <span class="jobs-limit">${escapeHtml(limitNote)}</span>
      </div>
      ${jobs.length ? '<button class="ghost-btn danger" id="btnClearJobs" type="button">Очистить все</button>' : ''}
    </div>
    <div class="page-list">${rows || '<p class="muted">Папка jobs пуста.</p>'}</div>
  `;
  host.querySelectorAll('[data-del-job]').forEach(btn => {
    btn.addEventListener('click', () => deleteJobItem(btn.dataset.delJob));
  });
  host.querySelector('#btnClearJobs')?.addEventListener('click', clearAllJobs);
}

async function deleteJobItem(id) {
  if (!id) return;
  try {
    const res = await api('/api/jobs/' + id, { method: 'DELETE' });
    state.jobs = res.jobs || [];
    if (state.lastJob && state.lastJob.id === id) {
      state.lastJob = null;
      $('#resultInline').hidden = true;
      $('#resultBody').innerHTML = '<div class="jobs-history" id="jobsHistory"></div>';
    }
    if (!state.jobs.length && !state.lastJob) {
      $('#btnResult').hidden = true;
      closeModal('resultModal');
    } else {
      renderJobsHistory();
    }
    toast('Работа удалена');
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function clearAllJobs() {
  try {
    const res = await api('/api/jobs', { method: 'DELETE' });
    state.jobs = res.jobs || [];
    state.lastJob = null;
    $('#resultInline').hidden = true;
    if (!state.jobs.length) {
      $('#btnResult').hidden = true;
      closeModal('resultModal');
    } else {
      $('#resultBody').innerHTML = '<div class="jobs-history" id="jobsHistory"></div>';
      renderJobsHistory();
    }
    toast(`Удалено работ: ${res.removed || 0}`);
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function checkUpdate() {
  const pill = $('#updatePill');
  if (!pill) return;
  try {
    const res = await api('/api/update');
    if (!res || !res.update_available) {
      pill.hidden = true;
      return;
    }
    const latest = String(res.latest || '').replace(/^v/i, '');
    const current = String(res.current || '').replace(/^v/i, '');
    const isPersonal = res.edition === 'personal';
    pill.hidden = false;
    pill.classList.toggle('is-personal', isPersonal);
    if (isPersonal) {
      pill.textContent = 'Версия устарела';
      pill.title = latest ? `Доступна версия v${latest} (текущая v${current})` : 'Версия устарела';
      pill.disabled = true;
      pill.onclick = null;
    } else {
      pill.textContent = latest ? `Доступна v${latest}` : 'Доступно обновление';
      pill.title = 'Открыть страницу обновления на GitHub';
      pill.disabled = false;
      const titleEl = $('#updateModalTitle');
      const copyEl = $('#updateModalCopy');
      const linkEl = $('#btnUpdateGithub');
      if (titleEl) titleEl.textContent = latest ? `Доступна версия v${latest}` : 'Доступна новая версия';
      if (copyEl) copyEl.textContent = latest
        ? `На GitHub вышла версия Handwrite-plot v${latest} (сейчас установлена v${current}).`
        : 'На GitHub вышла новая версия Handwrite-plot.';
      if (linkEl && res.url) linkEl.href = res.url;
      pill.onclick = () => openModal('updateModal');
    }
  } catch (_) {
    pill.hidden = true;
  }
}

/* ---------------------------------------------------------------- modals */

function openModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.hidden = false;
  document.body.style.overflow = 'hidden';
  const first = modal.querySelector('button, a');
  setTimeout(() => first?.focus(), 50);
}

function closeModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.hidden = true;
  if (!document.querySelector('.modal:not([hidden])')) document.body.style.overflow = '';
}

async function shutdownApp() {
  if (window.handwrite?.quit) {
    try {
      await window.handwrite.quit();
      return;
    } catch (e) {
      // fall through
    }
  }
  if (window.pywebview?.api?.quit_app) {
    try {
      const done = await window.pywebview.api.quit_app();
      if (done !== false) return;
    } catch (e) {
      // fall through to the browser/server path
    }
  }
  const btn = $('#btnShutdownConfirm');
  if (btn.disabled) return;
  btn.disabled = true;
  btn.classList.add('is-loading');
  let stopped = false;
  try {
    await api('/api/shutdown', { method: 'POST', body: '{}' });
    stopped = true;
  } catch (e) {
    // The server can close the socket before the browser reads the JSON reply;
    // that still means the shutdown request arrived.
    stopped = /fetch|network|aborted/i.test(String(e.message || e));
  }
  $('#shutdownModal').hidden = true;
  $('#shutdownScreen').hidden = false;
  document.body.style.overflow = 'hidden';
  if (!stopped) {
    // Keep the screen honest if the request never reached the server.
    $('#shutdownScreen').hidden = true;
    document.body.style.overflow = '';
    btn.disabled = false;
    btn.classList.remove('is-loading');
    toast('Не удалось остановить сервер. Проверьте консоль.', 'error');
  }
}
