(function () {
  const raw = window.__BM_DATA__;
  const conv = (v) => (v === '' ? null : /^-?\d+(\.\d+)?$/.test(v) ? +v : v);
  const sets = {};
  for (const k in raw) sets[k] = d3.csvParse(raw[k], (r) => { const o = {}; for (const c in r) o[c] = conv(r[c]); return o; });
  const fns = {};
  window.dash = {
    data(id) { return sets[id] ? { status: 'ok', data: sets[id] } : { status: 'error', data: [] }; },
    calc(id, spec) { sets[id] = spec.fn(...spec.inputs.map((i) => sets[i])); },
    draw(name, fn) {
      if (fn) fns[name] = fn;
      const f = fns[name]; if (!f) return;
      document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => { try { f(el); } catch (e) { console.error(name, e); } });
    }
  };
})();
