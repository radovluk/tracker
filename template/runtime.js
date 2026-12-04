// Minimal stand-in for the dashboard runtime: parses the embedded CSVs and runs the page's drawings.
window.dash = (function () {
  const rows = {}, calcs = {}, draws = {};
  document.querySelectorAll('script[type="text/csv"]').forEach((s) => { rows[s.dataset.id] = d3.csvParse(s.textContent.trim()); });
  function data(id) {
    if (rows[id]) return { status: 'ok', data: rows[id] };
    if (calcs[id]) { if (!('v' in calcs[id])) calcs[id].v = calcs[id].fn(...calcs[id].inputs.map((i) => data(i).data)); return { status: 'ok', data: calcs[id].v }; }
    return { status: 'error', data: [] };
  }
  function run(name) { (draws[name] || []).forEach((fn) => document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => fn(el))); }
  function draw(name, fn) { if (fn) (draws[name] = draws[name] || []).push(fn); else run(name); }
  function all() { Object.keys(draws).forEach(run); }
  let w = window.innerWidth, t;
  window.addEventListener('resize', () => { if (window.innerWidth === w) return; w = window.innerWidth; clearTimeout(t); t = setTimeout(all, 150); });
  return { data, draw, calc: (id, o) => { calcs[id] = o; }, colors: ['var(--hk-c0)', 'var(--hk-c1)'], _all: all };
})();
