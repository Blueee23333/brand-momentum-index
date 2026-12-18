window.BM = {
  state: { filter: 'all', brand: null, bt: 'chronos2', h: '8', metric: 'spearman' },
  GT: '#1E9BAE', IG: '#C98A2E', GOOD: 'var(--color-ok)', BAD: 'var(--color-bad)',
  enc: (s) => String(s).replace(/%/g, '%25').replace(/&/g, '%26').replace(/=/g, '%3D'),
  n: (v) => (v === null || v === undefined || v === '' ? null : +v),
  f1: d3.format('.1f'),
  f2: d3.format('.2f'),
  sgn1: (v) => (v > 0 ? '+' : v < 0 ? '-' : '') + d3.format('.1f')(Math.abs(v)),
  pct1: (v) => (v > 0 ? '+' : v < 0 ? '-' : '') + d3.format('.1f')(Math.abs(v)) + '%',
  rows(id) { const d = dash.data(id); return d.status === 'ok' ? d.data : null; },
  alertColor(a) { return a === 'Gaining traction' ? 'var(--color-ok)' : a === 'Losing momentum' ? 'var(--color-bad)' : 'var(--cds-chart-muted)'; },
  outlookColor(o) { return o === 'Expected to rise' ? '#2E7D4F' : o === 'Expected to fall' ? '#B23A3A' : null; },
  driver(r) {
    const gt = +r.google_trends_score, ig = r.instagram_score === null || r.instagram_score === '' ? null : +r.instagram_score;
    if (ig === null) return 'Google Trends only';
    const up = r.alert !== 'Losing momentum';
    return (up ? ig > gt : ig < gt) ? 'Instagram-led' : 'Google Trends-led';
  },
  names(list) { return list.length ? list.join(' · ') : 'None this week'; },
  tip(host) {
    let t = host.querySelector(':scope > .bm-tip');
    if (!t) { t = document.createElement('div'); t.className = 'bm-tip'; t.hidden = true; host.appendChild(t); }
    return {
      show(ev, lines) {
        t.replaceChildren(...lines.map((l, i) => { const w = document.createElement('div'); if (i === 0) { const b = document.createElement('b'); b.textContent = l; w.append(b); } else { const s = document.createElement('span'); s.textContent = l[0] + ' '; w.append(s, document.createTextNode(l[1])); } return w; }));
        t.hidden = false;
        const r = host.getBoundingClientRect();
        let x = ev.clientX - r.left + 14, y = ev.clientY - r.top + 14;
        if (x + t.offsetWidth > host.clientWidth) x = Math.max(0, ev.clientX - r.left - t.offsetWidth - 14);
        if (y + t.offsetHeight > host.clientHeight + 40) y = ev.clientY - r.top - t.offsetHeight - 10;
        t.style.left = x + 'px'; t.style.top = y + 'px';
      },
      hide() { t.hidden = true; }
    };
  },
  empty(el, st) { const p = document.createElement('p'); p.className = 'bm-note'; p.style.margin = '0'; p.textContent = st === 'error' ? 'This part could not load its data.' : '—'; el.replaceChildren(p); }
};

dash.calc('summary', {
  title: 'Alert counts this week',
  description: 'Counts brands by alert, and brands with an index under 50, in the latest week.',
  inputs: ['current'],
  fn: (current) => [{
    brands: current.length,
    with_instagram: current.filter((r) => r.has_instagram === 'yes').length,
    gaining: current.filter((r) => r.alert === 'Gaining traction').length,
    losing: current.filter((r) => r.alert === 'Losing momentum').length,
    below_typical: current.filter((r) => +r.index_now < 50).length
  }]
});

dash.calc('bt_summary', {
  title: 'Back-test summary (25 forecast weeks)',
  description: 'Typical 8-week change of each pick group across forecast weeks (mean of log changes), and weeks in which the top 5 beat the bottom 5.',
  inputs: ['backtest'],
  fn: (backtest) => {
    const typ = (col) => Math.round((Math.exp(d3.mean(backtest, (r) => Math.log1p(+r[col] / 100))) - 1) * 1000) / 10;
    return [{
      weeks: backtest.length,
      chronos_wins: backtest.filter((r) => +r.chronos2_top5_pct > +r.chronos2_bottom5_pct).length,
      baseline_wins: backtest.filter((r) => +r.baseline_top5_pct > +r.baseline_bottom5_pct).length,
      chronos_top5: typ('chronos2_top5_pct'), chronos_bottom5: typ('chronos2_bottom5_pct'),
      baseline_top5: typ('baseline_top5_pct'), baseline_bottom5: typ('baseline_bottom5_pct'),
      all_brands: typ('all_brands_pct')
    }];
  }
});

dash.calc('last_shift', {
  title: 'Latest momentum shift per brand',
  description: 'Most recent CUSUM change point in each brand\'s momentum index, with its direction.',
  inputs: ['current', 'cusum'],
  fn: (current, cusum) => current.map((c) => {
    const s = cusum.filter((x) => x.brand === c.brand).sort((a, b) => (a.week < b.week ? 1 : -1))[0];
    return { brand: c.brand, last_shift: s ? (s.direction === 'up' ? 'Up' : 'Down') + ' · ' + s.week : 'None' };
  })
});

(function () {
  const B = window.BM;
  const one = (name, src, field, fmt) => dash.draw(name, (el) => {
    const d = dash.data(src);
    el.textContent = d.status === 'ok' && d.data.length ? fmt(d.data[0][field]) : '—';
  });
  one('n-gain', 'summary', 'gaining', String); one('n-loss', 'summary', 'losing', String);
  one('k-gain', 'summary', 'gaining', String); one('k-loss', 'summary', 'losing', String);
  one('k-below', 'summary', 'below_typical', String); one('k-brands', 'summary', 'brands', String);
  one('k-wins', 'bt_summary', 'chronos_wins', String); one('k-weeks', 'bt_summary', 'weeks', String);
  one('bt-ct', 'bt_summary', 'chronos_top5', B.pct1); one('bt-cb', 'bt_summary', 'chronos_bottom5', B.pct1);
  one('bt-bt', 'bt_summary', 'baseline_top5', B.pct1); one('bt-bb', 'bt_summary', 'baseline_bottom5', B.pct1);
  one('bt-all', 'bt_summary', 'all_brands', B.pct1);
  dash.draw('bt-bw', (el) => { const d = dash.data('bt_summary'); el.textContent = d.status === 'ok' && d.data.length ? d.data[0].baseline_wins + ' of ' + d.data[0].weeks : '—'; });

  dash.draw('asof', (el) => {
    const w = B.rows('weekly');
    el.textContent = w && w.length ? d3.utcFormat('%-d %b %Y')(d3.utcParse('%Y-%m-%d')(d3.max(w, (r) => r.week))) : '—';
  });

  const modelVal = (name, model) => dash.draw(name, (el) => {
    const m = B.rows('models');
    const r = m && m.find((x) => x.model === model && x.test === '80/20 test' && +x.horizon_weeks === 8);
    el.textContent = r ? d3.format('.3f')(+r.spearman) : '—';
  });
  modelVal('k-chronos', 'Chronos-2'); modelVal('k-base', 'Baseline: recent trend continues');

  dash.draw('rise-names', (el) => {
    const c = B.rows('current');
    if (!c) { el.textContent = '—'; return; }
    const top = c.filter((r) => r.forecast_8w === 'Expected to rise' && r.confidence === 'normal').sort((a, b) => +a.forecast_rank - +b.forecast_rank).slice(0, 3).map((r) => r.brand);
    el.textContent = top.length > 1 ? top.slice(0, -1).join(', ') + ' and ' + top.at(-1) : (top[0] || '—');
  });

  const warn = (name, alert) => dash.draw(name, (ul) => {
    const c = B.rows('current');
    ul.replaceChildren();
    if (!c) { const li = document.createElement('li'); li.textContent = '—'; ul.append(li); return; }
    const rows = c.filter((r) => r.alert === alert).sort((a, b) => (alert === 'Gaining traction' ? +b.change_4w - +a.change_4w : +a.change_4w - +b.change_4w));
    if (!rows.length) { const li = document.createElement('li'); li.textContent = 'No brand this week'; ul.append(li); return; }
    rows.forEach((r) => {
      const li = document.createElement('li');
      const a = document.createElement('div');
      const b = document.createElement('div'); b.className = 'b'; b.textContent = r.brand;
      const t = document.createElement('div'); t.className = 'tag'; t.textContent = B.driver(r) + (r.confidence === 'low' ? ' · low data' : '');
      a.append(b, t);
      const s = document.createElement('span'); s.className = 's'; s.textContent = Math.round(+r.index_4w_ago) + ' → ' + Math.round(+r.index_now);
      const d = document.createElement('span'); d.className = 'd'; d.textContent = B.sgn1(+r.change_4w); d.style.color = B.alertColor(alert);
      li.append(a, s, d);
      ul.append(li);
    });
  });
  warn('warn-gain', 'Gaining traction'); warn('warn-loss', 'Losing momentum');

  const quadOf = (r) => (+r.google_trends_score >= 50 ? (+r.instagram_score >= 50 ? 'both' : 'gt') : (+r.instagram_score >= 50 ? 'ig' : 'cool'));
  const list = (name, q) => dash.draw(name, (el) => {
    const c = B.rows('current');
    if (!c) { el.textContent = '—'; return; }
    el.textContent = B.names(c.filter((x) => x.has_instagram === 'yes' && quadOf(x) === q).sort((a, b) => (+b.google_trends_score + +b.instagram_score) - (+a.google_trends_score + +a.instagram_score)).map((x) => x.brand));
  });
  list('q-both', 'both'); list('q-ig', 'ig'); list('q-gt', 'gt'); list('q-cool', 'cool');

  const act = (name, test) => dash.draw(name, (el) => {
    const c = B.rows('current');
    if (!c) { el.textContent = '—'; return; }
    el.textContent = B.names(c.filter(test).sort((a, b) => +a.forecast_rank - +b.forecast_rank).map((r) => r.brand + (r.confidence === 'low' ? ' (low data)' : '')));
  });
  const rise = (r) => r.forecast_8w === 'Expected to rise', fall = (r) => r.forecast_8w === 'Expected to fall';
  const gain = (r) => r.alert === 'Gaining traction', loss = (r) => r.alert === 'Losing momentum';
  act('act-double', (r) => gain(r) && rise(r));
  act('act-social', (r) => gain(r) && !rise(r) && B.driver(r) === 'Instagram-led');
  act('act-investigate', (r) => loss(r) || fall(r));
  act('act-confirm', (r) => rise(r) && !gain(r) && !loss(r) && r.confidence === 'normal');

  dash.draw('watch-body', (tb) => {
    const c = B.rows('current');
    const ls = B.rows('last_shift') || [];
    tb.replaceChildren();
    if (!c) { const tr = tb.insertRow(); const td = tr.insertCell(); td.colSpan = 9; td.textContent = dash.data('current').status === 'error' ? 'The watchlist could not load.' : '—'; return; }
    c.slice().sort((a, b) => +a.forecast_rank - +b.forecast_rank).forEach((r) => {
      const tr = tb.insertRow(); tr.dataset.key = r.brand;
      const cell = (txt, cls) => { const td = tr.insertCell(); td.textContent = txt; if (cls) td.className = cls; return td; };
      cell(r.forecast_rank, 'num');
      const b = cell(r.brand); b.style.fontWeight = r.forecast_8w !== 'Middle of the pack' ? 700 : 400;
      const o = tr.insertCell(); const col = B.outlookColor(r.forecast_8w);
      if (col) { const p = document.createElement('span'); p.className = 'bm-pill'; p.style.background = col; p.textContent = r.forecast_8w === 'Expected to rise' ? '▲ Rise' : '▼ Fall'; o.append(p); }
      else { o.textContent = 'Middle of the pack'; o.style.color = 'var(--color-fg-muted)'; }
      cell(r.confidence === 'low' ? 'Low' : 'Normal').style.color = r.confidence === 'low' ? 'var(--color-warn)' : 'var(--color-fg-muted)';
      cell(B.f1(+r.index_now), 'num');
      cell(r.alert).style.color = r.alert === 'Stable / mixed' ? 'var(--color-fg-muted)' : B.alertColor(r.alert);
      const s = ls.find((x) => x.brand === r.brand);
      const sc = cell(s ? s.last_shift : '—'); sc.style.color = s && s.last_shift.startsWith('Up') ? 'var(--color-ok)' : s && s.last_shift.startsWith('Down') ? 'var(--color-bad)' : 'var(--color-fg-muted)';
      cell(B.pct1(+r.gt_change_last_8w_pct).replace('.0%', '%'), 'num');
      cell(B.pct1(+r.gt_change_same_window_last_year_pct).replace('.0%', '%'), 'num');
    });
  });
})();
