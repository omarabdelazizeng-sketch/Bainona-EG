// HTML Window Test -- page side.
// `window.oa` is injected by lib/bainona/webview.py before this file runs:
//   oa.ready (Promise of the init message), oa.post(type, data), oa.on(type, fn),
//   oa.action(name, data) -> Python stashes it and closes the window.
// The page never touches Revit. Every button only tells Python what was chosen.
(function () {
  'use strict';

  var inRevit = !!(window.oa && window.chrome && window.chrome.webview);
  var oa = window.oa || {
    // Plain-browser preview (open index.html in a browser to work on the styling).
    ready: Promise.resolve({ data: { model: 'Preview (no Revit)', read_ms: 0, rows: [
      { id: 311, name: 'Level 1', kind: 'Level', detail: '8mm Head', level: 'Level 1', status: 'Has plan', tone: 'ok' },
      { id: 694, name: 'Level 2', kind: 'Level', detail: '8mm Head', level: 'Level 2', status: 'Has plan', tone: 'ok' },
      { id: 312, name: 'Level 1', kind: 'View', detail: 'FloorPlan', level: 'Level 1', status: 'Not on sheet', tone: 'warn' },
      { id: 695, name: 'Level 2', kind: 'View', detail: 'FloorPlan', level: 'Level 2', status: 'Not on sheet', tone: 'warn' }
    ] }, tokens: {} }),
    post: function () {}, on: function () {},
    action: function (name, data) { toast('Would close with "' + name + '" and ' + (data.ids || []).length + ' ids'); }
  };

  var state = { rows: [], selected: {}, kind: 'all', filter: '', sort: 'name', desc: false };
  var $ = function (id) { return document.getElementById(id); };

  function toast(text) {
    var el = $('toast');
    el.textContent = text; el.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { el.hidden = true; }, 3000);
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  function visibleRows() {
    var f = state.filter.toLowerCase();
    var rows = state.rows.filter(function (r) {
      if (state.kind !== 'all' && r.kind !== state.kind) { return false; }
      return !f || (r.name + ' ' + r.detail + ' ' + r.level + ' ' + r.kind).toLowerCase().indexOf(f) !== -1;
    });
    var key = state.sort, dir = state.desc ? -1 : 1;
    rows.sort(function (a, b) {
      var x = a[key], y = b[key];
      if (typeof x === 'number' && typeof y === 'number') { return (x - y) * dir; }
      return String(x).localeCompare(String(y), undefined, { numeric: true }) * dir;
    });
    return rows;
  }

  function selectedIds() { return Object.keys(state.selected).map(Number); }

  function render() {
    var rows = visibleRows();
    $('rows').innerHTML = rows.map(function (r) {
      var sel = !!state.selected[r.id];
      return '<tr data-id="' + r.id + '"' + (sel ? ' class="sel"' : '') + '>' +
        '<td><input type="checkbox"' + (sel ? ' checked' : '') + '></td>' +
        '<td class="name">' + esc(r.name) + '</td>' +
        '<td><span class="kind ' + esc(r.kind) + '">' + esc(r.kind) + '</span></td>' +
        '<td>' + esc(r.detail) + '</td>' +
        '<td>' + esc(r.level || '—') + '</td>' +
        '<td><span class="pill ' + esc(r.tone) + '">' + esc(r.status) + '</span></td>' +
        '<td class="mono">' + r.id + '</td></tr>';
    }).join('');
    $('empty').hidden = rows.length > 0;
    var nSel = selectedIds().length;
    $('stat-total').textContent = state.rows.length;
    $('stat-sel').textContent = nSel;
    $('btn-reload').disabled = nSel === 0;
    $('sel-all').checked = rows.length > 0 && rows.every(function (r) { return state.selected[r.id]; });
    document.querySelectorAll('th[data-sort]').forEach(function (th) {
      th.classList.toggle('sorted', th.dataset.sort === state.sort);
      th.classList.toggle('desc', th.dataset.sort === state.sort && state.desc);
    });
  }

  // ---------- UI events ----------
  $('rows').addEventListener('click', function (ev) {
    var tr = ev.target.closest('tr');
    if (!tr) { return; }
    var id = Number(tr.dataset.id);
    if (state.selected[id]) { delete state.selected[id]; } else { state.selected[id] = true; }
    render();
  });
  $('sel-all').addEventListener('change', function (ev) {
    visibleRows().forEach(function (r) {
      if (ev.target.checked) { state.selected[r.id] = true; } else { delete state.selected[r.id]; }
    });
    render();
  });
  $('filter').addEventListener('input', function (ev) { state.filter = ev.target.value; render(); });
  $('filter').addEventListener('keydown', function (ev) {
    // Esc in the filter box clears it instead of closing the window.
    if (ev.key === 'Escape' && ev.target.value) {
      ev.preventDefault(); ev.target.value = ''; state.filter = ''; render();
    }
  });
  $('seg').addEventListener('click', function (ev) {
    var b = ev.target.closest('button');
    if (!b) { return; }
    state.kind = b.dataset.kind;
    document.querySelectorAll('#seg button').forEach(function (x) { x.classList.toggle('on', x === b); });
    render();
  });
  document.querySelectorAll('th[data-sort]').forEach(function (th) {
    th.addEventListener('click', function () {
      if (state.sort === th.dataset.sort) { state.desc = !state.desc; } else { state.sort = th.dataset.sort; state.desc = false; }
      render();
    });
  });
  document.querySelectorAll('[data-action]').forEach(function (b) {
    b.addEventListener('click', function () {
      var name = b.dataset.action;
      oa.action(name === 'cancel' ? null : name, { ids: selectedIds() });
    });
  });

  // ---------- bridge test: 20 round trips, then report ----------
  var samples = [];
  function ping(seq) { oa.post('ping', { t0: performance.now(), seq: seq }); }
  oa.on('pong', function (m) {
    samples.push(performance.now() - m.t0);
    if (m.seq < 20) { ping(m.seq + 1); return; }
    var avg = samples.reduce(function (a, b) { return a + b; }, 0) / samples.length;
    var max = Math.max.apply(null, samples);
    $('stat-rtt').textContent = avg.toFixed(1);
    $('status').innerHTML = 'Bridge round trip <b>' + avg.toFixed(1) + ' ms</b> avg (max ' + max.toFixed(1) +
      ' ms, 20 pings). Buttons close the window and report what you clicked. Nothing writes to Revit.';
    oa.post('measured', { rtt_avg: avg, rtt_max: max, rtt_n: samples.length,
                          w: window.innerWidth, h: window.innerHeight, dpr: window.devicePixelRatio });
  });

  // Python calls this through ExecuteScriptAsync; the return value goes back as JSON.
  window.htmlTest = {
    toast: function (text) { toast(text); return { ok: true, echoed: text }; }
  };

  oa.ready.then(function (init) {
    var d = init.data || {};
    state.rows = d.rows || [];
    $('model-name').textContent = d.model || 'this model';
    $('hero-sub').textContent = state.rows.length + ' elements read from Revit in ' + d.read_ms +
      ' ms · palette from OAStyles.xaml (' + Object.keys(init.tokens || {}).length + ' colours)';
    render();
    if (inRevit) { $('status').textContent = 'Measuring the bridge…'; ping(1); }
    else { $('status').textContent = 'Browser preview: no Revit, no bridge.'; }
  });
})();
