{
// ---------------------------------------------------------------- helpers
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fmt = (n, d = 1) => n == null || isNaN(n) ? '–' : Number(n).toLocaleString('en', {maximumFractionDigits: d, minimumFractionDigits: 0});
const api = async (url, opt = {}) => {
  try {
    const r = await fetch(url, opt);
    if (r.status === 401) { location.href = '/login'; return {ok: false, status: 401}; }
    const j = await r.json().catch(() => ({}));
    return {...j, ok: r.ok, status: r.status};
  } catch (e) { return {ok: false, error: 'السيرفر مش بيرد – اتأكد إن الـ Synology شغال'}; }
};
const json = (method, body) => ({method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
function toast(text, kind = '') {
  const d = document.createElement('div'); d.className = 'toast ' + kind; d.textContent = text;
  $('#toasts').append(d); setTimeout(() => d.remove(), 3800);
}
function confirmBox(text, yes = 'أيوه') {
  return new Promise(res => {
    const m = document.createElement('div'); m.className = 'modal';
    m.innerHTML = `<div class="card"><p style="margin-top:0">${text}</p><div class="toolbar"><div class="sp"></div><button class="ghost" data-a="0">لأ</button><button class="pri" data-a="1">${yes}</button></div></div>`;
    m.onclick = e => { const a = e.target.dataset.a; if (a !== undefined || e.target === m) { m.remove(); res(a === '1'); } };
    document.body.append(m); $('[data-a="1"]', m).focus();
  });
}

// ---------------------------------------------------------------- constants
const STAGES = {new: ['جديدة', 'st-new'], claude: ['مستنية Claude', 'st-claude'], review: ['مراجعة', 'st-review'], done: ['BOM جاهز', 'st-done']};
const HDR = [['client', 'العميل', 1], ['drawing_no', 'رقم الرسم', 1], ['revision', 'المراجعة (Rev)', 1], ['date', 'التاريخ', 1],
  ['location', 'الموقع', 0], ['rfq_no', 'رقم الطلب (RFQ)', 0], ['item_no', 'رقم البند / الجزء', 0], ['qty', 'الكمية (وحدات)', 0],
  ['code', 'الكود / المواصفة', 0], ['description', 'الوصف', 0]];
const PROF_AR = {PLATE: 'لوح', SECTION: 'قطاع', PIPE: 'ماسورة', CAP: 'كاب', ROUND_BAR: 'سيخ مصمت', FLAT_BAR: 'فلات', BOUGHT: 'مشتريات', PROCESS: 'عملية', WELD: 'لحام', CONSUMABLE: 'مسامير/لحام'};
const PROF_COLOR = {PLATE: '#1F4E78', SECTION: '#E31E24', PIPE: '#2a9d8f', CAP: '#8a5a00', ROUND_BAR: '#6b4fa0', FLAT_BAR: '#d17a00', BOUGHT: '#7a8a96', PROCESS: '#b0bcc5', WELD: '#c2185b', CONSUMABLE: '#c9a400'};
// which columns each type needs (others are dimmed)
const NEED = {PLATE: 't_mm width_mm length_mm qty', SECTION: 'section length_mm qty', PIPE: 'nps schedule length_mm qty', CAP: 'nps schedule qty',
  ROUND_BAR: 'd_mm length_mm qty', FLAT_BAR: 'b_mm t_mm length_mm qty', BOUGHT: 'description qty unit unit_kg', PROCESS: 'description qty unit', WELD: 'description t_mm length_mm qty', CONSUMABLE: 'description qty unit'};
const COLS = [['id', 'رقم', 46], ['profile', 'النوع', 110], ['description', 'الوصف', 180], ['material', 'الخامة', 92], ['qty', 'العدد', 54],
  ['t_mm', 't مم', 54], ['width_mm', 'العرض W', 70], ['length_mm', 'الطول L', 74], ['section', 'القطاع', 128], ['nps', 'NPS', 52],
  ['schedule', 'Sch', 62], ['d_mm', 'Ø', 50], ['b_mm', 'b', 50], ['unit_kg', 'كجم/وحدة', 66], ['unit', 'الوحدة', 58],
  ['cut_method', 'القص', 82], ['source', 'المصدر في الرسمة', 130], ['status', 'الحالة', 86], ['sheet', 'لوح محدد WxL', 90]];
const ALWAYS = new Set(['id', 'profile', 'description', 'material', 'qty', 'source', 'status', 'cut_method', 'unit_kg', 'sheet']);

let cadSel = 0, ME = {};
let REF = null, LIST = [], T = null, step = 0, filter = 'all', saving = Promise.resolve(), dirty = false, PREV = [];

// ---------------------------------------------------------------- save state
function saveState(kind, text) {
  const s = $('#save'); s.hidden = !T; s.className = 'save ' + kind; $('span', s).textContent = text;
}
const autosave = debounce(() => save(), 1200);
function changed() { dirty = true; saveState('busy', 'بيحفظ…'); autosave(); refreshSteps(); }
async function save() {
  if (!T || !dirty) return true;
  collect(); dirty = false;
  const body = {name: T.name, tender: T.tender, settings: T.settings, open_questions: T.open_questions, items: T.items, stage: T.stage, drawings: T.drawings || []};
  saving = api('/api/tenders/' + T.id, json('PUT', body));
  const r = await saving;
  if (r.ok) { saveState('ok', 'اتحفظ ✓'); loadList(); } else { dirty = true; saveState('err', 'ماتحفظش – ' + (r.error || 'خطأ')); }
  return r.ok;
}

// ---------------------------------------------------------------- list
async function loadList() {
  const l = await api('/api/tenders');
  LIST = Object.values(l).filter(x => x && x.id);
  drawList();
}
function drawList() {
  const counts = {all: LIST.length}; LIST.forEach(t => counts[t.stage] = (counts[t.stage] || 0) + 1);
  $('#chips').innerHTML = [['all', 'الكل'], ...Object.entries(STAGES).map(([k, v]) => [k, v[0]])]
    .map(([k, v]) => `<button class="chip ${filter === k ? 'on' : ''}" data-f="${k}">${v} ${counts[k] || 0}</button>`).join('');
  const q = $('#q').value.trim().toLowerCase();
  const arr = LIST.filter(t => (filter === 'all' || t.stage === filter) && (!q || (t.name + ' ' + t.client).toLowerCase().includes(q)));
  $('#tl').innerHTML = arr.map(t => {
    const [lab, cls] = STAGES[t.stage] || STAGES.new;
    return `<li data-id="${esc(t.id)}" class="${T && T.id === t.id ? 'on' : ''}">
      <div class="nm"><span>${esc(t.name)}</span><span class="badge ${cls}">${lab}</span></div>
      <small>${esc(t.client || '—')}</small>
      <small>${t.files} ملف · ${t.items} بند${t.open_q ? ` · <span class="badge red">${t.open_q} سؤال</span>` : ''}</small></li>`;
  }).join('') || `<li class="empty" style="padding:20px">${LIST.length ? 'مفيش نتايج' : 'لسه مفيش مناقصات'}</li>`;
}
$('#chips').onclick = e => { const f = e.target.dataset.f; if (f) { filter = f; drawList(); } };
$('#q').oninput = drawList;
$('#tl').onclick = e => { const li = e.target.closest('li[data-id]'); if (li) openTender(li.dataset.id); };

// ---------------------------------------------------------------- open / home
async function openTender(id, goStep) {
  if (dirty) await save();
  const t = await api('/api/tenders/' + encodeURIComponent(id));
  if (!t.ok) return toast(t.error || 'مقدرتش أفتح المناقصة', 'err');
  T = t; T.items = T.items || []; T.open_questions = T.open_questions || []; T.settings = T.settings || {}; T.stage = T.stage || (T.outputs.includes('BOM_TARRADCO_Form.xlsx') ? 'done' : 'new');
  dirty = false; PREV = [];
  step = goStep ?? autoStep();
  history.replaceState(null, '', '#' + encodeURIComponent(id));
  saveState('ok', 'اتحفظ ✓');
  drawList(); render();
}
function autoStep() {
  const s = status();
  if (!s.info) return 0; if (!s.files) return 1; if (!s.items) return 2; if (s.openQ) return 3; return 4;
}
function home() {
  T = null; saveState('', ''); history.replaceState(null, '', location.pathname);
  const c = k => LIST.filter(t => t.stage === k).length;
  $('#main').innerHTML = `<div class="card">
    <h2>أهلاً 👋</h2><p class="hint">اختار مناقصة من القائمة، أو اعمل مناقصة جديدة.</p>
    <div class="home">
      <div class="kpi"><small>كل المناقصات</small><b>${LIST.length}</b></div>
      <div class="kpi"><small>مستنية Claude</small><b>${c('claude')}</b></div>
      <div class="kpi"><small>في المراجعة</small><b>${c('review')}</b></div>
      <div class="kpi ok"><small>BOM جاهز</small><b>${c('done')}</b></div>
    </div>
    <h3>الخطوات</h3>
    <div class="how">
      <div><b>١. البيانات</b>العميل ورقم الرسم والمراجعة والتاريخ.</div>
      <div><b>٢. الملفات</b>اسحب الرسومات (PDF, DWG, RAR, ZIP) وارميها.</div>
      <div><b>٣. البنود</b>اكتبها بنفسك، أو استورد ملف Claude. الوزن بيتحسب وإنت بتكتب.</div>
      <div><b>٤. الأسئلة</b>كل سؤال لازم له إجابة.</div>
      <div><b>٥. الـ BOM</b>دوسة واحدة ← فورم طرادكو Excel.</div>
    </div>
    <div class="next"><span></span><button class="pri big" onclick="document.getElementById('newBtn').click()">+ مناقصة جديدة</button></div></div>`;
}

// ---------------------------------------------------------------- new tender
$('#newBtn').onclick = () => {
  const m = document.createElement('div'); m.className = 'modal';
  m.innerHTML = `<div class="card"><h3>مناقصة جديدة</h3>
    <div class="grid" style="grid-template-columns:1fr">
      <label class="f">اسم المناقصة <em>*</em><input id="nName" placeholder="مثلاً: عز السادات PR 104995"></label>
      <label class="f">العميل<input id="nClient"></label>
      <label class="f">رقم الرسم<input id="nDwg" class="ltr"></label></div>
    <div id="nErr"></div>
    <div class="toolbar" style="margin-top:12px"><div class="sp"></div><button class="ghost" id="nX">إلغاء</button><button class="pri" id="nOk">إنشاء ←</button></div></div>`;
  document.body.append(m); $('#nName').focus();
  const close = () => m.remove();
  $('#nX').onclick = close; m.onclick = e => { if (e.target === m) close(); };
  const go = async () => {
    const r = await api('/api/tenders', json('POST', {name: $('#nName').value, client: $('#nClient').value, drawing_no: $('#nDwg').value}));
    if (!r.ok) { $('#nErr').innerHTML = `<div class="msg err">${esc(r.error || 'حصل خطأ')}</div>`; return; }
    close(); await loadList(); openTender(r.id, 0); toast('اتعملت المناقصة ✓', 'ok');
  };
  $('#nOk').onclick = go; m.addEventListener('keydown', e => { if (e.key === 'Enter') go(); if (e.key === 'Escape') close(); });
};

// ---------------------------------------------------------------- collect DOM -> T
function collect() {
  if (!T) return;
  $$('[data-h]').forEach(i => T.tender[i.dataset.h] = i.value);
  $$('[data-s]').forEach(i => T.settings[i.dataset.s] = i.type === 'checkbox' ? i.checked : (i.value === '' ? undefined : Number(i.value)));
  if ($('#items')) T.items = $$('#items tbody tr').map(tr => {
    const base = Object.assign({}, T.items[+tr.dataset.i] || {});
    $$('[data-f]', tr).forEach(i => { if (i.value === '') delete base[i.dataset.f]; else base[i.dataset.f] = i.value; });
    return base;
  });
  if ($('#items')) $$('#items tbody tr').forEach((tr, i) => tr.dataset.i = i);   // keep indexes = DOM order
  if ($('#qs')) T.open_questions = $$('.q', $('#qs')).map(q => {
    const base = Object.assign({}, T.open_questions[+q.dataset.qi] || {});
    $$('[data-q]', q).forEach(i => base[i.dataset.q] = i.value);
    return base;
  });
  if ($('#qs')) $$('.q', $('#qs')).forEach((q, i) => q.dataset.qi = i);
  if ($('#cadForm')) collectCad();
}

// ---------------------------------------------------------------- status of each step
function status() {
  const h = T.tender || {};
  const info = ['client', 'drawing_no', 'revision', 'date'].every(k => String(h[k] || '').trim());
  const items = T.items.filter(i => i.profile).length;
  const bad = PREV.filter(p => p && (p.missing.length || p.error)).length + T.items.filter(i => i.status && i.status !== 'clear').length;
  const openQ = T.open_questions.filter(q => !String(q.answer || '').trim()).length;
  return {info, files: T.files.length, items, bad, openQ, built: T.outputs.includes('BOM_TARRADCO_Form.xlsx')};
}
function refreshSteps() {
  if (!T || !$('.steps')) return;
  collect();
  const s = status();
  const st = [
    [s.info, s.info ? 'كامل' : 'ناقص بيانات مطلوبة', !s.info],
    [s.files > 0, s.files ? s.files + ' ملف' : 'لسه مفيش ملفات', false],
    [s.items > 0 && !s.bad, s.items ? `${s.items} بند${s.bad ? ` · ${s.bad} محتاج مراجعة` : ''}` : 'لسه مفيش بنود', s.bad > 0],
    [s.openQ === 0, T.open_questions.length ? (s.openQ ? s.openQ + ' من غير إجابة' : 'كلها متجاوبة') : 'مفيش أسئلة', s.openQ > 0],
    [s.built, s.built ? 'اتعمل ✓' : 'لسه', false],
    [(T.drawings || []).length > 0, (T.drawings || []).length ? T.drawings.length + ' رسمة' : 'اختياري', false]];
  $$('.step').forEach((el, i) => {
    el.classList.toggle('done', st[i][0]); el.classList.toggle('warn', !st[i][0] && st[i][2]);
    el.classList.toggle('on', i === step); $('small', el).textContent = st[i][1];
  });
}

// ---------------------------------------------------------------- render shell
function render() {
  const [lab] = STAGES[T.stage] || STAGES.new;
  $('#main').innerHTML = `<div class="card">
    <div class="top"><input class="nm" id="tName" value="${esc(T.name)}" title="اضغط لتغيير الاسم">
      <div class="toolbar" style="margin:0">
        <label class="f" style="flex-direction:row;align-items:center;gap:6px">الحالة
          <select id="stage">${Object.entries(STAGES).map(([k, v]) => `<option value="${k}" ${k === T.stage ? 'selected' : ''}>${v[0]}</option>`).join('')}</select></label>
        <button id="histBtn" title="مين عمل إيه">🕘 السجل</button>
        ${ME.role === 'admin' ? '<button class="danger" id="delBtn" title="حذف المناقصة">🗑 حذف</button>' : ''}</div></div>
    ${T.updated_by ? `<p class="hint" style="margin:-6px 0 10px">آخر تعديل: ${esc(T.updated_by)} · ${esc(T.updated_at || '')}${T.created_by ? ` — أنشأها: ${esc(T.created_by)}` : ''}</p>` : ''}
    <div class="steps">${['البيانات', 'الملفات', 'البنود', 'الأسئلة', 'الـ BOM', 'ارسم في أوتوكاد'].map((n, i) => `<button class="step" data-step="${i}"><b>${n}</b><small></small></button>`).join('')}</div>
    <div id="pane"></div></div>`;
  $('#tName').oninput = e => { T.name = e.target.value; changed(); };
  $('#stage').onchange = e => { T.stage = e.target.value; changed(); toast('الحالة: ' + STAGES[T.stage][0]); };
  $('#histBtn').onclick = showHistory;
  if ($('#delBtn')) $('#delBtn').onclick = async () => {
    if (!await confirmBox(`هتتمسح مناقصة «${esc(T.name)}» وكل ملفاتها نهائياً. متأكد؟`, 'امسح نهائياً')) return;
    await api('/api/tenders/' + T.id, {method: 'DELETE'}); toast('اتمسحت'); dirty = false; await loadList(); home();
  };
  $$('.step').forEach(b => b.onclick = () => go(+b.dataset.step));
  [paneInfo, paneFiles, paneItems, paneQs, paneBom, paneCad][step]();
  $('#pane').addEventListener('input', e => { if (!e.target.closest('[data-nosave]')) changed(); });
  $('#pane').addEventListener('change', e => { if (e.target.matches('select,[type=checkbox]') && !e.target.closest('[data-nosave]')) changed(); });
  refreshSteps();
}
function go(i) { collect(); step = i; render(); window.scrollTo({top: 0, behavior: 'smooth'}); }
const nextBar = (prevTxt, nextTxt, extra = '') => `<div class="next">
  ${step > 0 ? `<button onclick="window.__go(${step - 1})">→ ${prevTxt}</button>` : '<span></span>'}
  <span class="hint">${extra}</span>
  ${nextTxt ? `<button class="pri big" onclick="window.__go(${step + 1})">${nextTxt} ←</button>` : '<span></span>'}</div>`;
window.__go = go;

// ---------------------------------------------------------------- 1. info
function paneInfo() {
  $('#pane').innerHTML = `<div class="grid">${HDR.map(([k, v, req]) =>
    `<label class="f">${v}${req ? ' <em>*</em>' : ''}<input data-h="${k}" value="${esc(T.tender[k])}" ${req ? 'data-req' : ''} class="${['drawing_no', 'revision', 'rfq_no', 'item_no', 'date', 'qty'].includes(k) ? 'ltr' : ''}"></label>`).join('')}</div>
    <p class="hint">الخانات اللي عليها <em style="color:var(--err)">*</em> لازم تتكتب، وإلا الـ BOM مش هيتعمل.</p>
    ${nextBar('', 'الملفات')}`;
  const mark = () => $$('[data-req]').forEach(i => i.classList.toggle('bad', !i.value.trim()));
  mark(); $('#pane').addEventListener('input', mark);
}

// ---------------------------------------------------------------- 2. files
const extOf = f => (f.split('.').pop() || '').toLowerCase();
function paneFiles() {
  const top = T.files.filter(f => !T.files.some(o => o !== f && f.startsWith(o.replace(/\.(zip|rar|7z)$/i, '') + '/')) || !/\//.test(f));
  $('#pane').innerHTML = `
    <div class="drop" id="drop" data-nosave><div class="ic">📂</div><b>اسحب ملفات المناقصة هنا</b><br>أو دوس عشان تختار · PDF, DWG, DXF, Excel, صور, ZIP, RAR
      <input type="file" id="fi" multiple hidden><div class="bar" id="bar" hidden><i></i></div></div>
    <div class="toolbar" style="margin-top:12px"><h3 style="margin:0">الملفات (${T.files.length})</h3><div class="sp"></div>
      <button id="exBtn" ${T.files.some(f => extOf(f) === 'pdf') ? '' : 'disabled title="مفيش PDF"'}>📊 اقرا جداول القطع من الـ PDF</button>
      ${T.outputs.includes('tables.xlsx') ? `<a class="btn" href="/api/tenders/${T.id}/out/tables.xlsx">⬇ tables.xlsx</a>` : ''}</div>
    <div class="files">${T.files.map(f => {
      const e = extOf(f), parts = f.split('/'), nm = parts.pop();
      return `<div class="file"><div class="ext ${e}">${esc(e.toUpperCase().slice(0, 4))}</div>
        <a href="/api/tenders/${T.id}/files/${f.split('/').map(encodeURIComponent).join('/')}" target="_blank" title="${esc(f)}"><span class="ltr">${esc(nm)}</span><small class="ltr">${esc(parts.join(' / '))}</small></a>
        <button class="icon ghost danger" data-del="${esc(f)}" title="حذف">✕</button></div>`;
    }).join('') || '<p class="hint">لسه مفيش ملفات.</p>'}</div>
    <div id="tables"></div>
    ${nextBar('البيانات', 'البنود', 'الملفات المضغوطة بتتفك لوحدها')}`;
  const drop = $('#drop'), fi = $('#fi');
  drop.onclick = e => { if (e.target !== fi) fi.click(); };
  ['dragover', 'dragenter'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(ev => drop.addEventListener(ev, () => drop.classList.remove('over')));
  drop.addEventListener('drop', e => { e.preventDefault(); upload(e.dataTransfer.files); });
  fi.onchange = () => upload(fi.files);
  $('#exBtn').onclick = extract;
  $$('[data-del]').forEach(b => b.onclick = async () => {
    if (!await confirmBox(`أمسح الملف «${esc(b.dataset.del)}»؟`, 'امسح')) return;
    await api(`/api/tenders/${T.id}/files/${b.dataset.del.split('/').map(encodeURIComponent).join('/')}`, {method: 'DELETE'});
    toast('اتمسح'); openTender(T.id, 1);
  });
}
function upload(files) {
  if (!files.length) return;
  const fd = new FormData(); [...files].forEach(f => fd.append('files', f));
  const bar = $('#bar'); bar.hidden = false;
  const x = new XMLHttpRequest();
  x.open('POST', `/api/tenders/${T.id}/files`);
  x.upload.onprogress = e => { if (e.lengthComputable) $('i', bar).style.width = (e.loaded / e.total * 100) + '%'; };
  x.upload.onload = () => { $('i', bar).style.width = '100%'; $('.drop b').textContent = 'اترفع – بيفك الملفات المضغوطة…'; };
  x.onload = async () => {
    let r = {}; try { r = JSON.parse(x.responseText); } catch (e) {}
    if (x.status >= 400) return toast('الرفع فشل', 'err');
    if (dirty) await save();
    await openTender(T.id, 1); loadList();
    if (r.problems && r.problems.length) $('#pane').insertAdjacentHTML('afterbegin', `<div class="msg err"><b>ملف مضغوط ما اتفكش:</b><ul>${r.problems.map(p => `<li class="ltr">${esc(p)}</li>`).join('')}</ul>فكّه على جهازك وارفع الملفات نفسها.</div>`);
    else toast(`اترفع ${r.saved.length} ملف ✓`, 'ok');
  };
  x.onerror = () => toast('الرفع فشل – السيرفر مش بيرد', 'err');
  x.send(fd);
}
async function extract() {
  const b = $('#exBtn'); b.disabled = true; b.textContent = '⏳ بيقرا… (الرسومات المتصوّرة ممكن تاخد دقيقتين)';
  const r = await api(`/api/tenders/${T.id}/extract`, {method: 'POST'});
  b.disabled = false; b.textContent = '📊 اقرا جداول القطع من الـ PDF';
  if (!r.ok) return toast('القراية فشلت', 'err');
  if (!T.outputs.includes('tables.xlsx')) T.outputs.push('tables.xlsx');
  const ok = r.tables.filter(t => !t.error);
  $('#tables').innerHTML = !ok.length ? `<div class="msg info">مفيش جداول اتلقت. لو الرسومات DWG أو متصوّرة، كمّل بالبنود يدوي أو ابعتها لـ Claude.</div>` :
    `<div class="msg ok">اتلقى ${ok.length} جدول – <a href="/api/tenders/${T.id}/out/tables.xlsx">نزّلهم Excel</a>. راجعهم مع الرسمة، واللي مكتوب عليه «OCR» ممكن يغلط في الأرقام.</div>` +
    r.tables.map(t => t.error ? `<div class="msg err ltr">${esc(t.file)}: ${esc(t.error)}</div>` :
      `<details><summary><span class="ltr">${esc(t.file.split('/').pop())}</span> – صفحة ${t.page} – ${t.rows.length} سطر ${/OCR/.test(t.source) ? '<span class="badge st-claude">OCR – راجع</span>' : ''}</summary>
      <div class="scroll" style="max-height:40vh"><table>${t.rows.map(r => `<tr>${r.map(c => `<td class="ltr">${esc(c)}</td>`).join('')}</tr>`).join('')}</table></div></details>`).join('');
}

// ---------------------------------------------------------------- 3. items
function cellHtml(it, [k, , w]) {
  const v = esc(Array.isArray(it[k]) ? it[k].join('x') : it[k]);
  const need = NEED[it.profile];
  const dim = it.profile && need && !ALWAYS.has(k) && !need.split(' ').includes(k) ? 'dim' : '';
  if (k === 'profile') return `<td><select data-f="profile">${['', ...REF.profiles].map(p => `<option value="${p}" ${p === it[k] ? 'selected' : ''}>${p ? PROF_AR[p] + ' · ' + p : '— اختار —'}</option>`).join('')}</select></td>`;
  if (k === 'status') return `<td><select data-f="status">${[['clear', 'مؤكد'], ['unclear', 'مش واضح'], ['estimate', 'تقدير']].map(([p, l]) => `<option value="${p}" ${p === (it[k] || 'clear') ? 'selected' : ''}>${l}</option>`).join('')}</select></td>`;
  if (k === 'cut_method') return `<td><select data-f="cut_method">${[['', 'بلازما (عادي)'], ['LASER', 'ليزر'], ['OXY', 'أكسجين']].map(([p, l]) => `<option value="${p}" ${p === (it[k] || '') ? 'selected' : ''}>${l}</option>`).join('')}</select></td>`;
  const list = k === 'section' ? 'list="secList"' : k === 'nps' ? 'list="npsList"' : k === 'schedule' ? 'list="schList"' : k === 't_mm' ? 'list="tList"' : '';
  return `<td class="${dim}"><input data-f="${k}" value="${v}" ${list} style="min-width:${w}px" class="${['description', 'source', 'material'].includes(k) ? '' : 'ltr'}"></td>`;
}
function rowHtml(it, idx, n) {
  return `<tr data-i="${idx}"><td class="act"><b style="color:var(--mute)">${n}</b></td>${COLS.map(c => cellHtml(it, c)).join('')}
    <td class="kg"><span>–</span><small></small></td>
    <td class="act"><button class="icon ghost" data-dup title="تكرار السطر">⧉</button><button class="icon ghost danger" data-rm title="حذف">✕</button></td></tr>`;
}
function paneItems() {
  const nps = [...new Set(REF.caps.map(c => c.nps))], sch = [...new Set(REF.caps.map(c => c.schedule))];
  $('#pane').innerHTML = `
    <div class="toolbar">
      <button class="pri" id="addRow">+ بند</button>
      <label class="btn" data-nosave>⬆ استيراد ملف Claude / Excel<input type="file" id="imp" accept=".json,.xlsx" hidden></label>
      <label class="hint" data-nosave style="display:flex;align-items:center;gap:4px;margin:0"><input type="checkbox" id="impAppend"> إضافة على الموجود</label>
      <a class="btn ghost" href="/api/parts_template.xlsx">⬇ نموذج Excel</a>
      <div class="sp"></div>
      <input id="fItems" data-nosave placeholder="🔍 فلترة البنود" style="width:170px">
      <label class="hint" data-nosave style="display:flex;align-items:center;gap:4px;margin:0"><input type="checkbox" id="onlyBad"> اللي فيها مشاكل بس</label>
    </div>
    <div class="sum" id="isum"></div>
    <datalist id="secList">${REF.sections.map(s => `<option value="${esc(s)}">`).join('')}</datalist>
    <datalist id="npsList">${nps.map(s => `<option value="${esc(s)}">`).join('')}</datalist>
    <datalist id="schList">${sch.map(s => `<option value="${esc(s)}">`).join('')}</datalist>
    <datalist id="tList">${(REF.plate_t || []).map(s => `<option value="${s}">`).join('')}</datalist>
    <div class="scroll"><table id="items"><thead><tr><th>#</th>${COLS.map(([, h]) => `<th>${h}</th>`).join('')}<th>الوزن الصافي كجم</th><th></th></tr></thead>
      <tbody>${T.items.map((it, i) => rowHtml(it, i, i + 1)).join('')}</tbody></table>
      ${T.items.length ? '' : '<div class="empty"><div class="ic">📋</div>لسه مفيش بنود. دوس «+ بند» أو استورد ملف Claude.</div>'}</div>
    <p class="hint">اختار النوع الأول: الخانات اللي مش محتاجها النوع ده بتبهت. الوزن بيتحسب وإنت بتكتب. <kbd>Enter</kbd> في آخر خانة بيضيف سطر جديد.
      الكابات بتتحسب ألواح تلقائي من ملفات الكابات.</p>
    ${nextBar('الملفات', 'الأسئلة')}`;
  const tb = $('#items tbody');
  const add = (it = {status: 'clear'}) => {
    $('.empty', $('#pane'))?.remove();
    const n = tb.rows.length; if (!it.id) it.id = String(n + 1);
    tb.insertAdjacentHTML('beforeend', rowHtml(it, -1, n + 1));
    changed(); preview(); return tb.lastElementChild;
  };
  $('#addRow').onclick = () => { const r = add(); $('[data-f=profile]', r).focus(); };
  tb.addEventListener('click', e => {
    const tr = e.target.closest('tr'); if (!tr) return;
    if (e.target.matches('[data-rm]')) { tr.remove(); renumber(); changed(); preview(); }
    if (e.target.matches('[data-dup]')) {
      collect(); const it = Object.assign({}, T.items[$$('tr', tb).indexOf(tr)]); delete it.id;
      const r = add(it); tr.after(r); renumber();
    }
  });
  tb.addEventListener('change', e => {
    if (e.target.dataset.f === 'profile') { collect(); const tr = e.target.closest('tr'); const it = T.items[$$('tr', tb).indexOf(tr)];
      const fresh = document.createElement('tbody'); fresh.innerHTML = rowHtml(it, tr.dataset.i, 0); const nr = fresh.firstElementChild; tr.replaceWith(nr);
      collect(); renumber(); preview(); $('[data-f=description]', nr).focus(); }
  });
  tb.addEventListener('input', debounce(preview, 450));
  tb.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.target.tagName !== 'INPUT') return;
    const tr = e.target.closest('tr'); e.preventDefault();
    if (tr === tb.lastElementChild) { const r = add({status: 'clear', profile: $('[data-f=profile]', tr).value, material: $('[data-f=material]', tr).value}); $(`[data-f=${e.target.dataset.f}]`, r)?.focus(); }
    else $(`[data-f=${e.target.dataset.f}]`, tr.nextElementSibling)?.focus();
  });
  $('#fItems').oninput = applyFilter; $('#onlyBad').onchange = applyFilter;
  $('#imp').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    if (!$('#impAppend').checked && T.items.length && !await confirmBox(`الاستيراد هيبدّل الـ ${T.items.length} بند الموجودين. أكمل؟ (علّم «إضافة على الموجود» لو عايز تضيف)`, 'بدّل')) { e.target.value = ''; return; }
    if (dirty) await save();
    const fd = new FormData(); fd.append('file', f); fd.append('mode', $('#impAppend').checked ? 'append' : 'replace');
    const r = await api(`/api/tenders/${T.id}/import`, {method: 'POST', body: fd});
    if (!r.ok) return toast(r.error || 'الاستيراد فشل', 'err');
    await openTender(T.id, 2); toast(`اتستورد ${r.imported} بند ✓`, 'ok');
    if (T.open_questions.some(q => !String(q.answer || '').trim())) toast('فيه أسئلة من Claude مستنية إجابة – تبويب «الأسئلة»');
  };
  preview();
}
function renumber() { $$('#items tbody tr').forEach((tr, i) => $('td b', tr).textContent = i + 1); }
async function preview() {
  if (!$('#items')) return;
  collect();
  const r = await api('/api/preview', json('POST', {items: T.items}));
  if (!r.ok || !$('#items')) return;
  PREV = r.items;
  const rows = $$('#items tbody tr');
  const NAMES = Object.fromEntries(COLS.map(([k, h]) => [k, h]));
  let total = 0, bad = 0; const by = {};
  rows.forEach((tr, i) => {
    const p = PREV[i] || {missing: []}, it = T.items[i] || {};
    const kgc = $('td.kg', tr);
    $$('[data-f]', tr).forEach(inp => inp.classList.toggle('bad', p.missing.includes(inp.dataset.f) || (!it.profile && inp.dataset.f === 'profile')));
    const problem = !it.profile ? 'اختار النوع' : p.error ? p.error.replace(/^"|"$/g, '').replace(/ -> ASK$/, '') :
      p.missing.length ? 'ناقص: ' + p.missing.map(k => NAMES[k] || k).join('، ') : (it.status && it.status !== 'clear') ? 'الحالة مش «مؤكد»' : '';
    $('span', kgc).textContent = p.kg != null ? fmt(p.kg) : (it.profile === 'CAP' ? 'ألواح' : '–');
    $('small', kgc).textContent = problem;
    tr.classList.toggle('err', !!problem); tr.classList.toggle('ok', !problem && !!it.profile);
    if (problem) bad++;
    if (p.kg) { total += p.kg; by[it.profile] = (by[it.profile] || 0) + p.kg; }
  });
  const mix = Object.entries(by).sort((a, b) => b[1] - a[1]);
  $('#isum').innerHTML = `
    <div class="kpi"><small>البنود</small><b>${rows.length}</b></div>
    <div class="kpi"><small>الوزن الصافي التقريبي</small><b class="ltr">${fmt(total, 0)}</b> <small style="display:inline">كجم</small></div>
    <div class="kpi ${bad ? 'err' : rows.length ? 'ok' : ''}"><small>محتاج مراجعة</small><b>${bad}</b></div>
    ${mix.length ? `<div class="kpi" style="flex:2;min-width:260px"><small>التوزيع</small><div class="mix">${mix.map(([k, v]) => `<i style="width:${v / total * 100}%;background:${PROF_COLOR[k]}" title="${PROF_AR[k]} ${fmt(v, 0)} كجم"></i>`).join('')}</div>
      <div class="legend">${mix.map(([k, v]) => `<span style="--c:${PROF_COLOR[k]}">${PROF_AR[k]} ${fmt(v / total * 100, 0)}%</span>`).join('')}</div></div>` : ''}`;
  applyFilter(); refreshSteps();
}
function applyFilter() {
  const q = ($('#fItems')?.value || '').trim().toLowerCase(), only = $('#onlyBad')?.checked;
  $$('#items tbody tr').forEach(tr => {
    const txt = $$('input,select', tr).map(i => i.value).join(' ').toLowerCase();
    tr.hidden = (q && !txt.includes(q)) || (only && !tr.classList.contains('err'));
  });
}

// ---------------------------------------------------------------- 4. questions
function qHtml(q, i, n) {
  const done = String(q.answer || '').trim();
  return `<div class="q ${done ? 'done' : ''}" data-qi="${i}">
    <div class="qh"><span class="badge ${done ? 'st-done' : 'red'}">${done ? '✓ متجاوب' : 'مستني إجابة'}</span>
      <input data-q="id" value="${esc(q.id || 'Q' + n)}" class="ltr" style="width:70px"><div style="flex:1"></div>
      <button class="icon ghost danger" data-qrm title="حذف">✕</button></div>
    <textarea data-q="question_ar" placeholder="اكتب السؤال">${esc(q.question_ar)}</textarea>
    <div class="ans"><label class="f">الافتراضي<input data-q="default" value="${esc(q.default)}"></label>
      <label class="f">الإجابة<div style="display:flex;gap:6px"><input data-q="answer" value="${esc(q.answer)}" style="flex:1" placeholder="اكتب الإجابة">
      <button data-use title="خد الافتراضي">✓ الافتراضي</button></div></label></div></div>`;
}
function paneQs() {
  const open = T.open_questions.filter(q => !String(q.answer || '').trim()).length;
  $('#pane').innerHTML = `
    <div class="toolbar"><button class="pri" id="addQ">+ سؤال</button>
      ${open ? `<button id="allDef">✓ خد الافتراضي لكل الأسئلة الفاضية (${open})</button>` : ''}<div class="sp"></div>
      <span class="hint">${T.open_questions.length ? `${T.open_questions.length - open} من ${T.open_questions.length} متجاوب` : ''}</span></div>
    <div id="qs">${T.open_questions.map((q, i) => qHtml(q, i, i + 1)).join('') || '<div class="empty"><div class="ic">💬</div>مفيش أسئلة. الأسئلة بتيجي مع ملف Claude، أو ضيفها بنفسك.</div>'}</div>
    ${nextBar('البنود', 'الـ BOM')}`;
  const qs = $('#qs');
  $('#addQ').onclick = () => { $('.empty', qs)?.remove(); qs.insertAdjacentHTML('beforeend', qHtml({}, -1, $$('.q', qs).length + 1)); $('.q:last-child textarea', qs).focus(); changed(); };
  $('#allDef') && ($('#allDef').onclick = () => { $$('.q', qs).forEach(q => { const a = $('[data-q=answer]', q); if (!a.value.trim()) a.value = $('[data-q=default]', q).value || 'اتصرف – الافتراضي'; mark(q); }); changed(); toast('اتملت بالافتراضي'); });
  const mark = q => { const d = !!$('[data-q=answer]', q).value.trim(); q.classList.toggle('done', d); const b = $('.badge', q); b.className = 'badge ' + (d ? 'st-done' : 'red'); b.textContent = d ? '✓ متجاوب' : 'مستني إجابة'; };
  qs.addEventListener('input', e => { const q = e.target.closest('.q'); if (q) mark(q); });
  qs.addEventListener('click', e => {
    const q = e.target.closest('.q'); if (!q) return;
    if (e.target.matches('[data-use]')) { $('[data-q=answer]', q).value = $('[data-q=default]', q).value || 'اتصرف – الافتراضي'; mark(q); changed(); }
    if (e.target.matches('[data-qrm]')) { q.remove(); changed(); }
  });
}

// ---------------------------------------------------------------- 5. BOM + Claude
function paneBom() {
  const s = T.settings, st = status();
  const pre = [];
  if (!st.info) pre.push(['البيانات المطلوبة ناقصة', 0]);
  if (!st.items) pre.push(['مفيش بنود', 2]);
  if (st.bad) pre.push([`${st.bad} بند محتاج مراجعة`, 2]);
  if (st.openQ) pre.push([`${st.openQ} سؤال من غير إجابة`, 3]);
  $('#pane').innerHTML = `
    ${pre.length ? `<div class="msg warn"><b>قبل ما تعمل الـ BOM:</b><ul>${pre.map(([t, i]) => `<li>${t} – <a href="#" onclick="window.__go(${i});return false">روح صلّحه</a></li>`).join('')}</ul></div>` : (st.items ? '<div class="msg ok">كل حاجة جاهزة ✓</div>' : '')}
    <details ${s.kerf_mm != null && s.kerf_mm !== 10 ? 'open' : ''}><summary>⚙ إعدادات القص والرص (اختياري)</summary>
      <div class="grid" style="margin:8px 0">
        <label class="f">مسافة بين القطع – بلازما (مم)<input type="number" data-s="kerf_mm" value="${s.kerf_mm ?? 10}"></label>
        <label class="f">حرف اللوح (مم)<input type="number" data-s="edge_mm" value="${s.edge_mm ?? 10}"></label>
        <label class="f">نسبة الهالك % (فاضي = الفورم)<input type="number" data-s="scrap_pct" value="${s.scrap_pct ?? ''}"></label>
        <label class="f" style="flex-direction:row;align-items:center;gap:8px"><input type="checkbox" data-s="allow_imported" ${s.allow_imported ? 'checked' : ''}> مسموح لوح 2000×6000 مستورد</label></div>
      <p class="hint">ليزر = 5 مم بين القطع · أكسجين = 15 مم · سُمك 15 مم وأكتر بيتشترى قطع مقصوصة من التاجر · الأعواد 6 أو 12 م بأقل طول مشترى.</p></details>
    <div style="text-align:center;margin:18px 0">
      <button class="pri big" id="buildBtn" style="min-width:260px">⚙ اعمل الـ BOM</button>
      ${st.built ? `<a class="btn big" href="/api/tenders/${T.id}/out/BOM_TARRADCO_Form.xlsx">⬇ آخر BOM</a>` : ''}</div>
    <div id="res"></div>
    <details class="claude" ${!st.items ? 'open' : ''}><summary>🤖 عايز Claude يقرا الرسومات ويطلّع البنود؟</summary>
      <ol><li>اتأكد إن كل الرسومات مرفوعة في «الملفات».</li>
        <li><a class="btn pri" href="/api/tenders/${T.id}/package" onclick="window.__claude()">⬇ نزّل ملف المناقصة لـ Claude</a> – الحالة هتتغير لـ «مستنية Claude».</li>
        <li>ابعت الملف لـ Nabil (أو في شات Claude – مشروع Generating Bom) واكتب «اعمل parts.json».</li>
        <li>لما ييجي ملف <span class="ltr">parts.json</span>، استورده من «البنود» ← استيراد.</li></ol>
      <p class="hint">الصفحة مش بتبعت حاجة على الإنترنت – الملفات فاضلة على سيرفر المكتب.</p></details>
    ${nextBar('الأسئلة', 'ارسم في أوتوكاد (اختياري)')}`;
  $('#buildBtn').onclick = buildBom;
}
window.__claude = () => { T.stage = 'claude'; $('#stage').value = 'claude'; changed(); toast('الحالة: مستنية Claude'); };
async function buildBom() {
  if (dirty) await save();
  const b = $('#buildBtn'); b.disabled = true; b.textContent = '⏳ بيحسب الرص والقص…';
  const t0 = Date.now(); const tick = setInterval(() => b.textContent = `⏳ بيحسب الرص والقص… ${Math.round((Date.now() - t0) / 1000)} ث`, 1000);
  const r = await api(`/api/tenders/${T.id}/build`, {method: 'POST'});
  clearInterval(tick); b.disabled = false; b.textContent = '⚙ اعمل الـ BOM تاني';
  const res = $('#res');
  if (r.stop) { res.innerHTML = `<div class="msg err"><b>✋ وقف واسأل – الـ BOM ما اتعملش:</b><ul>${r.problems.map(p => `<li class="ltr">${esc(p)}</li>`).join('')}</ul>كمّل البيانات، أو جاوب الأسئلة، أو غيّر حالة البند لـ «مؤكد» بعد ما تتأكد.</div>`; res.scrollIntoView({behavior: 'smooth'}); return; }
  if (!r.ok) { res.innerHTML = `<div class="msg err">حصل خطأ: ${esc(r.error || r.status)}</div>`; return; }
  const by = {}; r.rows.forEach(x => by[x.profile] = (by[x.profile] || 0) + Number(x.total_kg || 0));
  const mix = Object.entries(by).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
  const ec = r.excel_check;
  res.innerHTML = `
    <div class="sum">
      <div class="kpi ok"><small>الوزن المشترى</small><b class="ltr">${fmt(r.total_kg, 0)}</b> <small style="display:inline">كجم</small></div>
      <div class="kpi"><small>سطور الـ BOM</small><b>${r.rows.length}</b></div>
      <div class="kpi ${ec && ec.errors.length ? 'err' : ''}"><small>مراجعة Excel</small><b style="font-size:15px">${ec ? (ec.errors.length ? 'فيه أخطاء' : 'صفر أخطاء ✓') : 'افتحه في Excel وراجع الإجمالي'}</b></div>
      ${mix.length ? `<div class="kpi" style="flex:2;min-width:260px"><small>التوزيع</small><div class="mix">${mix.map(([k, v]) => `<i style="width:${v / r.total_kg * 100}%;background:${PROF_COLOR[k] || '#999'}"></i>`).join('')}</div>
        <div class="legend">${mix.map(([k, v]) => `<span style="--c:${PROF_COLOR[k] || '#999'}">${PROF_AR[k] || k} ${fmt(v, 0)} كجم</span>`).join('')}</div></div>` : ''}</div>
    <div style="text-align:center;margin:10px 0 16px"><a class="btn pri big" href="/api/tenders/${T.id}/out/${r.file}">⬇ نزّل فورم طرادكو (Excel)</a></div>
    ${r.report.warnings.length ? `<details><summary>ملاحظات (${r.report.warnings.length})</summary><ul>${r.report.warnings.map(w => `<li class="ltr">${esc(w)}</li>`).join('')}</ul></details>` : ''}
    <div class="scroll"><table><thead><tr><th>#</th><th>النوع</th><th>الوصف</th><th>الخامة</th><th>العدد</th><th>الوحدة</th><th>كجم</th><th>ملاحظات</th></tr></thead><tbody>
    ${r.rows.map((x, i) => `<tr><td>${i + 1}</td><td><span class="badge" style="background:${PROF_COLOR[x.profile] || '#999'}22;color:${PROF_COLOR[x.profile] || '#444'}">${PROF_AR[x.profile] || esc(x.profile)}</span></td>
      <td class="ltr">${esc(x.description)}</td><td>${esc(x.material)}</td><td class="ltr">${esc(x.qty)}</td><td>${esc(x.unit)}</td>
      <td class="ltr" style="font-weight:600">${fmt(x.total_kg)}</td><td class="ltr hint" style="font-size:12px">${esc(x.notes)}</td></tr>`).join('')}</tbody></table></div>`;
  if (!T.outputs.includes(r.file)) T.outputs.push(r.file);
  T.stage = 'done'; $('#stage').value = 'done'; changed();
  toast('اتعمل الـ BOM ✓', 'ok'); refreshSteps(); res.scrollIntoView({behavior: 'smooth'});
}

// ================================================================= Draw in AutoCAD (ارسم في أوتوكاد)
const CAD_NEW = {
  PLATE: () => ({part_type: 'PLATE', mark: 'P-01', title: '', qty: 1, material: '', standard: 'none', issue: 'PRELIMINARY',
                 plate: {length_mm: '', width_mm: '', t_mm: '', corner_r_mm: 0, holes: []}}),
  VTANK: () => ({part_type: 'VTANK', mark: 'TK-01', title: '', qty: 1, material: '', standard: 'none', issue: 'PRELIMINARY',
                 tank: {id_mm: '', height_mm: '', t_shell_mm: '', t_bottom_mm: '', t_top_mm: '', top_overhang_mm: 0, hatch_d_mm: '',
                        pressure_bar: 0, nozzles: [], legs: {count: '', size_mm: '', height_mm: '', attach_mm: 150, start_deg: 90,
                        base_plate_mm: '', base_plate_t_mm: ''}}})
};
const numIn = (path, label, v, w) => `<label class="f">${label}<input type="number" step="any" data-c="${path}" value="${esc(v)}" class="ltr" ${w ? `style="width:${w}px"` : ''}></label>`;
const txtIn = (path, label, v) => `<label class="f">${label}<input data-c="${path}" value="${esc(v)}"></label>`;
const getP = (o, path) => path.split('.').reduce((a, k) => (a || {})[k], o);
function setP(o, path, v) {
  const ks = path.split('.'); let a = o;
  ks.slice(0, -1).forEach(k => { a[k] = a[k] || {}; a = a[k]; });
  if (v === '' || v === undefined) delete a[ks.at(-1)]; else a[ks.at(-1)] = v;
}
const HOLE_COLS = [['d_mm', 'Ø القطر'], ['x_mm', 'X من الأصل'], ['y_mm', 'Y من الأصل']];
const NOZ_COLS = [['mark', 'العلامة', 0], ['service', 'الخدمة', 0], ['size', 'المقاس (DN25 / 1")', 0], ['od_mm', 'OD القطر الخارجي', 1],
                  ['angle_deg', 'الزاوية°', 1], ['elev_mm', 'المنسوب', 1], ['proj_mm', 'البروز', 1]];
const cadRow = (cols, obj, cls) => `<tr class="${cls}">${cols.map(([k, , num]) =>
  `<td><input data-k="${k}" ${num === 0 ? '' : 'type="number" step="any" class="ltr"'} value="${esc(obj[k])}"></td>`).join('')}<td><button class="delR">✕</button></td></tr>`;

function paneCad() {
  T.drawings = T.drawings || [];
  if (cadSel >= T.drawings.length) cadSel = Math.max(0, T.drawings.length - 1);
  const d = T.drawings[cadSel];
  const list = T.drawings.map((x, i) => `<option value="${i}" ${i === cadSel ? 'selected' : ''}>${esc(x.mark || '?')} – ${x.part_type === 'PLATE' ? 'لوح / CNC' : 'خزان رأسي'}</option>`).join('');
  $('#pane').innerHTML = `<div class="toolbar">
      ${T.drawings.length ? `<select id="cadPick">${list}</select>` : ''}
      <button class="pri" id="newPlate">+ لوح / قطعة CNC</button><button class="pri" id="newTank">+ خزان رأسي</button>
      <label class="btn">استيراد drawing.json من Claude<input type="file" id="cadImp" accept=".json" hidden></label>
      ${d ? '<button id="cadDel">حذف الرسمة</button>' : ''}</div>
    <p class="hint">اكتب المقاسات بنفسك، أو ابعت ملف المقاسات في شات Claude (مشروع Generating Bom) واكتب: «اعمل drawing.json للرسمة دي» وبعدين استورده هنا.
      أي قيمة ناقصة بتوقّف الرسمة (وقف واسأل) – البرنامج مش بيخمّن مقاسات. كل رسمة بتتمضي «DRAWN BY: NABIL TARRAD».</p>
    ${d ? cadForm(d) : '<div class="empty">مفيش رسومات في المناقصة دي لسه.</div>'}
    <div id="cadRes"></div>`;
  const add = type => { collect(); T.drawings.push(CAD_NEW[type]()); cadSel = T.drawings.length - 1; changed(); paneCad(); };
  $('#newPlate').onclick = () => add('PLATE');
  $('#newTank').onclick = () => add('VTANK');
  if ($('#cadPick')) $('#cadPick').onchange = e => { collect(); cadSel = Number(e.target.value); paneCad(); };
  if ($('#cadDel')) $('#cadDel').onclick = () => { T.drawings.splice(cadSel, 1); cadSel = 0; changed(); paneCad(); };
  $('#cadImp').onchange = async e => {
    if (dirty) await save();
    const fd = new FormData(); fd.append('file', e.target.files[0]);
    const r = await api(`/api/tenders/${T.id}/drawings/import`, {method: 'POST', body: fd});
    if (!r.ok) return toast(r.error || 'الاستيراد فشل', 'err');
    const keep = T.drawings.length; await openTender(T.id, 5); cadSel = keep; render(); toast(`اتستورد ${r.imported} رسمة`, 'ok');
  };
  if (!d) return;
  $('#cadForm').addEventListener('click', e => {
    if (e.target.classList.contains('delR')) { e.target.closest('tr').remove(); changed(); }
    if (e.target.id === 'addHole') { $('#holes tbody').insertAdjacentHTML('beforeend', cadRow(HOLE_COLS, {}, 'hole')); changed(); }
    if (e.target.id === 'addNoz') { $('#nozzles tbody').insertAdjacentHTML('beforeend', cadRow(NOZ_COLS, {proj_mm: 60}, 'noz')); changed(); }
  });
  $('#cadBuild').onclick = buildDrawing;
}

function cadForm(d) {
  const common = `<div class="grid cadgrid">
      ${txtIn('mark', 'علامة القطعة', d.mark)}${txtIn('title', 'الاسم / الوصف', d.title)}
      ${numIn('qty', 'العدد', d.qty)}${txtIn('material', 'الخامة (A36, S275JR, SS304 …) – لازم', d.material)}
      ${txtIn('standard', 'المواصفة (API 650 / none)', d.standard)}
      <label class="f">حالة الرسمة<select data-c="issue">${['PRELIMINARY', 'FOR APPROVAL', 'FOR FABRICATION'].map(x => `<option ${x === (d.issue || 'PRELIMINARY') ? 'selected' : ''}>${x}</option>`).join('')}</select></label>
      ${txtIn('source', 'المصدر (الملف / الصفحة)', d.source)}</div>
    <label class="hint" style="display:block;margin-top:8px">ملاحظات تتكتب على الرسمة (سطر لكل ملاحظة)<textarea id="cadNotes" style="width:100%;min-height:50px">${esc((d.notes || []).join('\n'))}</textarea></label>`;
  let spec = '';
  if (d.part_type === 'PLATE') {
    const p = d.plate || {};
    spec = `<h3>اللوح (الأصل 0,0 = الركن الشمال تحت)</h3><div class="grid cadgrid">
        ${numIn('plate.length_mm', 'الطول L', p.length_mm)}${numIn('plate.width_mm', 'العرض W', p.width_mm)}
        ${numIn('plate.t_mm', 'السُمك t', p.t_mm)}${numIn('plate.corner_r_mm', 'نصف قطر الركن R', p.corner_r_mm)}</div>
      <h3>الخروم</h3><table id="holes"><thead><tr>${HOLE_COLS.map(([, h]) => `<th>${h}</th>`).join('')}<th></th></tr></thead>
      <tbody>${(p.holes || []).map(h => cadRow(HOLE_COLS, h, 'hole')).join('')}</tbody></table>
      <div class="toolbar"><button id="addHole">+ خرم</button></div>`;
  } else {
    const t = d.tank || {}, l = t.legs || {};
    spec = `<h3>الخزان (الأصل 0,0 = منتصف القاع من بره · الزاوية 0° يمين، 90° ورا، 270° قدام)</h3><div class="grid cadgrid">
        ${numIn('tank.id_mm', 'القطر الداخلي ID', t.id_mm)}${numIn('tank.height_mm', 'ارتفاع الجسم (لتحت الغطا)', t.height_mm)}
        ${numIn('tank.t_shell_mm', 'سُمك الجسم', t.t_shell_mm)}${numIn('tank.t_bottom_mm', 'سُمك القاع', t.t_bottom_mm)}
        ${numIn('tank.t_top_mm', 'سُمك الغطا', t.t_top_mm)}${numIn('tank.top_overhang_mm', 'بروز الغطا عن الجسم', t.top_overhang_mm)}
        ${numIn('tank.hatch_d_mm', 'قطر فتحة الغطا (لو فيه)', t.hatch_d_mm)}${numIn('tank.pressure_bar', 'ضغط التصميم bar (0 = مفتوح)', t.pressure_bar)}</div>
      <h3>الفتحات (Nozzles)</h3><p class="hint">الـ OD من جدول المواسير بس – لو مش متأكد سيبه فاضي (بيترسم 30 مم تخطيطي ومكتوب OD TBC).</p>
      <div class="scroll" style="max-height:40vh"><table id="nozzles"><thead><tr>${NOZ_COLS.map(([, h]) => `<th>${h}</th>`).join('')}<th></th></tr></thead>
      <tbody>${(t.nozzles || []).map(n => cadRow(NOZ_COLS, n, 'noz')).join('')}</tbody></table></div>
      <div class="toolbar"><button id="addNoz">+ فتحة</button></div>
      <h3>الرجول (سيبها فاضية لو مفيش)</h3><div class="grid cadgrid">
        ${numIn('tank.legs.count', 'العدد (3 أو أكتر)', l.count)}${numIn('tank.legs.size_mm', 'مقاس الماسورة المربعة', l.size_mm)}
        ${numIn('tank.legs.height_mm', 'الارتفاع تحت القاع', l.height_mm)}${numIn('tank.legs.attach_mm', 'الجزء الملحوم على الجسم', l.attach_mm)}
        ${numIn('tank.legs.start_deg', 'زاوية أول رجل°', l.start_deg)}${numIn('tank.legs.base_plate_mm', 'مقاس لوح القاعدة', l.base_plate_mm)}
        ${numIn('tank.legs.base_plate_t_mm', 'سُمك لوح القاعدة', l.base_plate_t_mm)}</div>`;
  }
  return `<div id="cadForm">${common}${spec}
    <div class="toolbar" style="margin-top:12px"><button class="pri" id="cadBuild">ارسم ← DXF + LISP</button>
    <span class="hint">بيتحفظ الأول وبعدين يرسم. الملفات بتتحفظ في مجلد out بتاع المناقصة.</span></div></div>`;
}

function collectCad() {
  const d = (T.drawings || [])[cadSel]; if (!d) return;
  document.querySelectorAll('#cadForm [data-c]').forEach(i => {
    const v = i.type === 'number' ? (i.value === '' ? '' : Number(i.value)) : i.value.trim();
    setP(d, i.dataset.c, v);
  });
  d.notes = ($('#cadNotes').value || '').split('\n').map(x => x.trim()).filter(Boolean);
  const rows = (sel, cols) => [...document.querySelectorAll(sel)].map(tr => {
    const o = {}; tr.querySelectorAll('[data-k]').forEach(i => { if (i.value !== '') o[i.dataset.k] = i.type === 'number' ? Number(i.value) : i.value.trim(); });
    return o;
  }).filter(o => Object.keys(o).length);
  if (d.part_type === 'PLATE') { d.plate = d.plate || {}; d.plate.holes = rows('#holes tr.hole'); }
  else {
    d.tank = d.tank || {}; d.tank.nozzles = rows('#nozzles tr.noz');
    const lg = d.tank.legs || {};
    if (!['count', 'size_mm', 'height_mm'].some(k => lg[k] !== undefined && lg[k] !== '')) delete d.tank.legs;
  }
}

async function buildDrawing() {
  collect(); dirty = true; if (!await save()) return;
  const b = $('#cadBuild'); b.disabled = true; b.textContent = 'بيرسم…';
  const r = await api(`/api/tenders/${T.id}/drawings/${cadSel}/build`, {method: 'POST'});
  b.disabled = false; b.textContent = 'ارسم ← DXF + LISP';
  const res = $('#cadRes');
  if (r.stop) {
    res.innerHTML = `<div class="msg err"><b>وقف واسأل – الرسمة ما اتعملتش:</b><ul>${r.problems.map(p => `<li class="ltr">${esc(p)}</li>`).join('')}</ul>كمّل القيم الناقصة أو صحّحها وارسم تاني.</div>`;
    return;
  }
  if (!r.ok) { res.innerHTML = `<div class="msg err">حصل خطأ: ${esc(r.error || r.status)}</div>`; return; }
  const base = `/api/tenders/${T.id}/out/`;
  res.innerHTML = `<div class="msg ok">اترسمت ✓ – ${r.objects} عنصر · مقياس 1:${r.scale} · ${esc(r.signature)}
      <div class="toolbar"><a class="btn pri" href="${base}${encodeURIComponent(r.dxf)}">تحميل DXF (افتحه في أوتوكاد)</a>
      <a class="btn" href="${base}${encodeURIComponent(r.lsp)}">تحميل LISP</a><a class="btn" href="${base}${encodeURIComponent(r.svg_file)}">تحميل الصورة SVG</a></div></div>
    ${r.warnings.length ? `<div class="msg err"><b>تنبيهات – راجعها قبل التصنيع:</b><ul>${r.warnings.map(w => `<li class="ltr">${esc(w)}</li>`).join('')}</ul></div>` : ''}
    <details open><summary>الحسابات خطوة بخطوة</summary><ul>${r.calcs.map(c => `<li class="ltr">${esc(c)}</li>`).join('')}</ul></details>
    <details><summary>إزاي أفتحها في أوتوكاد</summary><ol>
      <li><b>DXF</b>: دبل كليك على الملف أو من أوتوكاد Open ← نوع الملف DXF. بعدها Save As ← DWG.</li>
      <li><b>LISP</b> (يرسم جوه رسمة مفتوحة): افتح رسمة جديدة بالمم ← اكتب <span class="ltr">APPLOAD</span> ← اختار الملف ← Load ← اكتب <b class="ltr">${esc(r.command)}</b>.
      كله في خطوة Undo واحدة (U يمسحه).</li></ol></details>
    <div class="scroll" style="max-height:none;padding:6px">${r.svg}</div>`;
  T.outputs = [...new Set([...T.outputs, r.dxf, r.lsp, r.svg_file])]; toast('اترسمت ✓', 'ok');
}



// ---------------------------------------------------------------- users / login
async function loadMe() {
  ME = await api('/api/me');
  $('#usr').innerHTML = `<span>👤 <b>${esc(ME.name)}</b> ${ME.role === 'admin' ? '<span class="badge st-review">مدير</span>' : ''}</span>
    ${ME.role === 'admin' ? '<button class="ghost" id="usersBtn">المستخدمين</button>' : ''}
    <button class="ghost" id="pwBtn">الباسورد</button><button class="ghost" id="outBtn">خروج</button>`;
  $('#outBtn').onclick = async () => { if (dirty) await save(); await fetch('/api/logout', {method: 'POST'}); location.href = '/login'; };
  $('#pwBtn').onclick = changePw;
  if ($('#usersBtn')) $('#usersBtn').onclick = usersPanel;
}
function modal(html) {
  const m = document.createElement('div'); m.className = 'modal';
  m.innerHTML = `<div class="card" style="width:min(640px,94vw);max-height:88vh;overflow:auto">${html}</div>`;
  m.onclick = e => { if (e.target === m || e.target.matches('[data-x]')) m.remove(); };
  document.body.append(m); return m;
}
function changePw() {
  const m = modal(`<h3>تغيير الباسورد</h3><div class="grid" style="grid-template-columns:1fr">
    <label class="f">الباسورد الحالي<input type="password" id="pOld" class="ltr"></label>
    <label class="f">الباسورد الجديد (6 على الأقل)<input type="password" id="pNew" class="ltr"></label>
    <label class="f">الجديد تاني<input type="password" id="pNew2" class="ltr"></label></div><div id="pErr"></div>
    <div class="toolbar" style="margin-top:12px"><div class="sp"></div><button class="ghost" data-x>إلغاء</button><button class="pri" id="pOk">حفظ</button></div>`);
  $('#pOk', m).onclick = async () => {
    if ($('#pNew', m).value !== $('#pNew2', m).value) return $('#pErr', m).innerHTML = '<div class="msg err">الباسوردين مش زي بعض</div>';
    const r = await api('/api/me/password', json('POST', {old: $('#pOld', m).value, new: $('#pNew', m).value}));
    if (!r.ok) return $('#pErr', m).innerHTML = `<div class="msg err">${esc(r.error)}</div>`;
    m.remove(); toast('اتغيّر الباسورد ✓', 'ok');
  };
}
async function usersPanel() {
  const list = await api('/api/users');
  const rows = (Array.isArray(list) ? list : Object.values(list).filter(x => x && x.user)).map(u => `<tr class="urow ${u.active ? '' : 'off'}" data-u="${esc(u.user)}">
      <td class="ltr">${esc(u.user)}</td><td>${esc(u.name)}</td><td>${u.role === 'admin' ? 'مدير' : 'مهندس'}</td><td>${u.active ? 'شغال' : 'موقوف'}</td>
      <td class="act"><button class="icon ghost" data-a="pw" title="باسورد جديد">🔑</button>
      <button class="icon ghost" data-a="tog" title="${u.active ? 'إيقاف' : 'تشغيل'}">${u.active ? '⏸' : '▶'}</button></td></tr>`).join('');
  const m = modal(`<div class="toolbar"><h3 style="margin:0">المستخدمين</h3><div class="sp"></div><button class="ghost" data-x>✕</button></div>
    <div class="scroll" style="max-height:38vh"><table><thead><tr><th>المستخدم</th><th>الاسم</th><th>الصلاحية</th><th>الحالة</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    <h3 style="margin-top:16px">+ مهندس جديد</h3>
    <div class="grid"><label class="f">اسم المستخدم (إنجليزي صغير)<input id="nU" class="ltr" placeholder="ahmed"></label>
      <label class="f">الاسم الكامل<input id="nN" placeholder="م. أحمد ..."></label>
      <label class="f">باسورد مبدئي (6 على الأقل)<input id="nP" class="ltr" type="password"></label>
      <label class="f">الصلاحية<select id="nR"><option value="engineer">مهندس</option><option value="admin">مدير</option></select></label></div>
    <div id="uErr"></div><div class="toolbar" style="margin-top:10px"><div class="sp"></div><button class="pri" id="uAdd">إضافة</button></div>
    <p class="hint">المهندس يقدر يعمل كل حاجة ما عدا حذف المناقصات وإدارة المستخدمين. ادّيله الباسورد المبدئي وهو يغيّره من «الباسورد».</p>`);
  $('#uAdd', m).onclick = async () => {
    const r = await api('/api/users', json('POST', {user: $('#nU', m).value, name: $('#nN', m).value, password: $('#nP', m).value, role: $('#nR', m).value}));
    if (!r.ok) return $('#uErr', m).innerHTML = `<div class="msg err">${esc(r.error)}</div>`;
    m.remove(); toast('اتضاف ✓', 'ok'); usersPanel();
  };
  m.querySelector('tbody').onclick = async e => {
    const b = e.target.closest('[data-a]'); if (!b) return;
    const u = b.closest('tr').dataset.u;
    if (b.dataset.a === 'tog') {
      const on = b.closest('tr').classList.contains('off');
      const r = await api('/api/users/' + encodeURIComponent(u), json('PUT', {active: on}));
      if (!r.ok) return toast(r.error, 'err');
      m.remove(); usersPanel();
    } else {
      const pw = prompt('باسورد جديد لـ ' + u + ' (6 على الأقل):'); if (!pw) return;
      const r = await api('/api/users/' + encodeURIComponent(u), json('PUT', {password: pw}));
      toast(r.ok ? 'اتغيّر ✓' : r.error, r.ok ? 'ok' : 'err');
    }
  };
}
async function showHistory() {
  const h = await api(`/api/tenders/${T.id}/history`);
  const arr = Array.isArray(h) ? h : Object.values(h).filter(x => x && x.time);
  const AR = {create: 'إنشاء', save: 'حفظ', upload: 'رفع ملفات', 'delete file': 'حذف ملف', import: 'استيراد بنود', 'build BOM': 'عمل الـ BOM'};
  modal(`<div class="toolbar"><h3 style="margin:0">سجل المناقصة</h3><div class="sp"></div><button class="ghost" data-x>✕</button></div>
    <div class="scroll" style="max-height:60vh"><table><thead><tr><th>الوقت</th><th>مين</th><th>عمل إيه</th><th>تفاصيل</th></tr></thead><tbody>
    ${arr.map(x => `<tr><td class="ltr">${esc(x.time)}</td><td>${esc(x.name || x.user || '—')}</td><td>${esc(AR[x.action] || x.action)}</td><td class="ltr hint">${esc(x.detail)}</td></tr>`).join('') || '<tr><td colspan="4" class="hint">لسه مفيش سجل</td></tr>'}
    </tbody></table></div>`);
}

// ---------------------------------------------------------------- boot
window.addEventListener('beforeunload', e => { if (dirty) { save(); e.preventDefault(); e.returnValue = ''; } });
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); dirty = true; save(); } });
(async () => {
  await loadMe();
  REF = await api('/api/ref');
  if (!REF.ok) { $('#main').innerHTML = `<div class="card empty"><div class="ic">⚠</div>${esc(REF.error || 'السيرفر مش بيرد')}</div>`; return; }
  await loadList();
  const h = decodeURIComponent(location.hash.slice(1));
  if (h && LIST.some(t => t.id === h)) openTender(h); else home();
})();
}
