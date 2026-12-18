(function () {
  const B = window.BM;
  // filter buttons: listen and set classes only
  document.querySelectorAll('#now-filter button').forEach((b) => b.addEventListener('click', () => {
    B.state.filter = b.dataset.f;
    document.querySelectorAll('#now-filter button').forEach((x) => x.classList.toggle('on', x === b));
    dash.draw('dumbbell');
  }));

  dash.draw('dumbbell', (el) => {
    const d = dash.data('current');
    if (d.status !== 'ok') { B.empty(el, d.status); return; }
    let rows = d.data.map((r) => ({ ...r, now: +r.index_now, prior: +r.index_4w_ago, gt: B.n(r.google_trends_score), ig: B.n(r.instagram_score) }));
    const f = B.state.filter;
    if (f === 'gain') rows = rows.filter((r) => r.alert === 'Gaining traction');
    if (f === 'loss') rows = rows.filter((r) => r.alert === 'Losing momentum');
    if (f === 'ig') rows = rows.filter((r) => r.confidence !== 'low');
    rows.sort((a, b) => b.now - a.now);
    el.replaceChildren();
    const W = el.clientWidth, wide = W > 560;
    const rowH = 22, top = 26, bottom = 34;
    const svg = d3.select(el).append('svg').attr('role', 'img').attr('aria-label', 'Momentum index now and four weeks ago for each brand').attr('width', W);
    const probe = svg.append('g').style('font-size', '12px');
    const nameW = d3.max(rows, (r) => { const t = probe.append('text').text(r.brand); const w = t.node().getComputedTextLength(); t.remove(); return w; }) || 80;
    probe.remove();
    const left = nameW + 12, right = wide ? 112 : 34;
    const H = top + rows.length * rowH + bottom;
    svg.attr('height', H);
    const x = d3.scaleLinear().domain([0, 100]).range([left, W - right]);
    const y = (i) => top + i * rowH + rowH / 2;
    svg.append('rect').attr('x', x(45)).attr('width', x(55) - x(45)).attr('y', top - 6).attr('height', rows.length * rowH + 12).attr('fill', 'var(--cds-chart-grid)').attr('opacity', 0.7);
    svg.append('line').attr('x1', x(50)).attr('x2', x(50)).attr('y1', top - 6).attr('y2', top + rows.length * rowH + 6).attr('stroke', 'var(--cds-chart-reference)').attr('stroke-dasharray', '3 3');
    svg.append('text').attr('x', x(50)).attr('y', top - 12).attr('text-anchor', 'middle').style('font-size', '11px').attr('fill', 'var(--cds-text-secondary)').text('typical week (45–55)');
    svg.append('g').attr('transform', `translate(0,${H - bottom + 6})`).call(d3.axisBottom(x).tickValues([0, 25, 50, 75, 100]).tickSizeOuter(0));
    if (wide) {
      svg.append('text').attr('x', W - 78).attr('y', top - 12).attr('text-anchor', 'middle').style('font-size', '11px').attr('fill', 'var(--cds-text-secondary)').text('Trends');
      svg.append('text').attr('x', W - 26).attr('y', top - 12).attr('text-anchor', 'middle').style('font-size', '11px').attr('fill', 'var(--cds-text-secondary)').text('Instagram');
    }
    const tip = B.tip(el);
    const g = svg.selectAll('g.row').data(rows).join('g').attr('class', 'row');
    g.append('text').attr('x', left - 10).attr('y', (r, i) => y(i) + 4).attr('text-anchor', 'end').style('font-size', '12px')
      .attr('fill', (r) => r.alert === 'Stable / mixed' ? 'var(--color-fg-muted)' : 'var(--color-fg)').style('font-weight', (r) => r.alert === 'Stable / mixed' ? 400 : 600).text((r) => r.brand);
    g.append('line').attr('x1', (r) => x(r.prior)).attr('x2', (r) => x(r.now)).attr('y1', (r, i) => y(i)).attr('y2', (r, i) => y(i)).attr('stroke', (r) => B.alertColor(r.alert)).attr('stroke-width', 2.5);
    g.append('circle').attr('cx', (r) => x(r.prior)).attr('cy', (r, i) => y(i)).attr('r', 3.5).attr('fill', 'var(--color-bg)').attr('stroke', (r) => B.alertColor(r.alert)).attr('stroke-width', 1.5);
    g.append('circle').attr('cx', (r) => x(r.now)).attr('cy', (r, i) => y(i)).attr('r', 5).attr('fill', (r) => B.alertColor(r.alert));
    if (wide) {
      const sc = (v) => v === null ? 'var(--color-fg-muted)' : v >= 55 ? 'var(--color-ok)' : v <= 45 ? 'var(--color-bad)' : 'var(--color-fg-muted)';
      g.append('text').attr('x', W - 78).attr('y', (r, i) => y(i) + 4).attr('text-anchor', 'middle').style('font-size', '12px').style('font-variant-numeric', 'tabular-nums').attr('fill', (r) => sc(r.gt)).text((r) => r.gt === null ? '—' : Math.round(r.gt));
      g.append('text').attr('x', W - 26).attr('y', (r, i) => y(i) + 4).attr('text-anchor', 'middle').style('font-size', '12px').style('font-variant-numeric', 'tabular-nums').attr('fill', (r) => sc(r.ig)).text((r) => r.ig === null ? '—' : Math.round(r.ig));
    }
    g.append('rect').attr('x', 0).attr('width', W).attr('y', (r, i) => y(i) - rowH / 2).attr('height', rowH).attr('fill', 'transparent')
      .on('mousemove', (ev, r) => tip.show(ev, [r.brand, ['Index now', B.f1(r.now)], ['4 weeks ago', B.f1(r.prior)], ['Change', B.sgn1(r.now - r.prior)], ['Google Trends score', r.gt === null ? '—' : B.f1(r.gt)], ['Instagram score', r.ig === null ? 'no account' : B.f1(r.ig)], ['Alert', r.alert]]))
      .on('mouseleave', () => tip.hide())
      .on('click', (ev, r) => { B.state.brand = r.brand; ['brand-select', 'explorer', 'b-name', 'b-index', 'b-change', 'b-gt', 'b-ig', 'b-alert', 'b-rank', 'b-forecast', 'season', 'b-season'].forEach((n) => dash.draw(n)); document.querySelectorAll('#deep-dive').forEach((s) => s.scrollIntoView({ behavior: 'smooth', block: 'start' })); });
  });

  dash.draw('loadings', (el) => {
    const d = dash.data('loadings');
    if (d.status !== 'ok') { B.empty(el, d.status); return; }
    const rows = d.data.map((r) => ({ ...r, v: +r.loading }));
    el.replaceChildren();
    const W = el.clientWidth, rowH = 22, groups = ['Google Trends', 'Instagram'];
    const H = groups.length * 22 + rows.length * rowH + 8;
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', 'PCA weight of each signal in the Google Trends and Instagram scores');
    const x = d3.scaleLinear().domain([0, 0.75]).range([0, Math.max(60, W - 40)]);
    let yy = 0;
    groups.forEach((gname, gi) => {
      svg.append('text').attr('x', 0).attr('y', yy + 14).style('font-size', '11px').style('font-weight', 600).attr('fill', 'var(--color-fg)').text(gname.toUpperCase());
      yy += 22;
      rows.filter((r) => r.source === gname).forEach((r) => {
        svg.append('text').attr('x', 0).attr('y', yy + 9).style('font-size', '11px').attr('fill', 'var(--cds-text-secondary)').text(r.signal);
        svg.append('rect').attr('x', 0).attr('y', yy + 12).attr('height', 6).attr('width', x(r.v)).style('fill', gi === 0 ? B.GT : B.IG);
        svg.append('text').attr('x', x(r.v) + 6).attr('y', yy + 18).style('font-size', '11px').attr('fill', 'var(--color-fg)').text(B.f2(r.v));
        yy += rowH;
      });
    });
  });
})();

(function () {
  const B = window.BM;

  dash.draw('quadrant', (el) => {
    const d = dash.data('current');
    if (d.status !== 'ok') { B.empty(el, d.status); return; }
    const rows = d.data.filter((r) => r.has_instagram === 'yes').map((r) => ({ ...r, gx: +r.google_trends_score, iy: +r.instagram_score }));
    el.replaceChildren();
    const W = el.clientWidth, H = Math.max(300, Math.min(460, W * 0.72));
    const m = { l: 44, r: 16, t: 14, b: 40 };
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', 'Google Trends score against Instagram score for brands with Instagram data');
    const ext = (k) => { const e = d3.extent(rows, (r) => r[k]); return [Math.min(e[0], 50) - 6, Math.max(e[1], 50) + 6]; };
    const x = d3.scaleLinear().domain(ext('gx')).range([m.l, W - m.r]);
    const y = d3.scaleLinear().domain(ext('iy')).range([H - m.b, m.t]);
    svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(Math.max(3, Math.floor(W / 90))).tickSizeOuter(0));
    svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSizeOuter(0));
    svg.append('line').attr('x1', x(50)).attr('x2', x(50)).attr('y1', m.t).attr('y2', H - m.b).attr('stroke', 'var(--cds-chart-reference)');
    svg.append('line').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(50)).attr('y2', y(50)).attr('stroke', 'var(--cds-chart-reference)');
    const cap = (tx, ty, anchor, t) => svg.append('text').attr('x', tx).attr('y', ty).attr('text-anchor', anchor).style('font-size', '10px').style('letter-spacing', '.06em').attr('fill', 'var(--cds-text-secondary)').text(t);
    cap(W - m.r - 4, m.t + 12, 'end', 'HOT ON BOTH'); cap(m.l + 6, m.t + 12, 'start', 'INSTAGRAM-LED');
    cap(W - m.r - 4, H - m.b - 8, 'end', 'GOOGLE TRENDS-LED'); cap(m.l + 6, H - m.b - 8, 'start', 'COOL ON BOTH');
    svg.append('text').attr('x', (m.l + W - m.r) / 2).attr('y', H - 6).attr('text-anchor', 'middle').style('font-size', '11px').attr('fill', 'var(--cds-text-secondary)').text('Google Trends score →');
    svg.append('text').attr('transform', `translate(12,${(m.t + H - m.b) / 2}) rotate(-90)`).attr('text-anchor', 'middle').style('font-size', '11px').attr('fill', 'var(--cds-text-secondary)').text('Instagram score →');
    const tip = B.tip(el);
    svg.selectAll('circle.pt').data(rows).join('circle').attr('class', 'pt').attr('cx', (r) => x(r.gx)).attr('cy', (r) => y(r.iy))
      .attr('r', (r) => r.alert === 'Stable / mixed' ? 5 : 7).attr('fill', (r) => B.alertColor(r.alert)).attr('stroke', 'var(--color-bg)').attr('stroke-width', 1.5)
      .on('mousemove', (ev, r) => tip.show(ev, [r.brand, ['Google Trends score', B.f1(r.gx)], ['Instagram score', B.f1(r.iy)], ['Index now', B.f1(+r.index_now)], ['Alert', r.alert]]))
      .on('mouseleave', () => tip.hide());
    // greedy labels
    const placed = [];
    const order = rows.slice().sort((a, b) => (a.alert === 'Stable / mixed') - (b.alert === 'Stable / mixed') || (Math.hypot(b.gx - 50, b.iy - 50) - Math.hypot(a.gx - 50, a.iy - 50)));
    order.forEach((r) => {
      const tw = r.brand.length * 6.2 + 4, th = 12, px = x(r.gx), py = y(r.iy);
      const opts = [[px + 9, py - 6, 'start'], [px - 9 - tw, py - 6, 'end'], [px - tw / 2, py - 20, 'middle'], [px - tw / 2, py + 9, 'middle']];
      for (const [bx, by, anc] of opts) {
        if (bx < m.l || bx + tw > W - m.r || by < m.t || by + th > H - m.b) continue;
        const hit = placed.some((p) => bx < p.x + p.w && bx + tw > p.x && by < p.y + p.h && by + th > p.y) || rows.some((o) => o !== r && x(o.gx) > bx - 4 && x(o.gx) < bx + tw + 4 && y(o.iy) > by - 3 && y(o.iy) < by + th + 3);
        if (hit) continue;
        placed.push({ x: bx, y: by, w: tw, h: th });
        const tx = anc === 'start' ? bx : anc === 'end' ? bx + tw : bx + tw / 2;
        svg.append('text').attr('x', tx).attr('y', by + 10).attr('text-anchor', anc).style('font-size', '11px').style('font-weight', r.alert === 'Stable / mixed' ? 400 : 600)
          .attr('fill', r.alert === 'Stable / mixed' ? 'var(--color-fg)' : B.alertColor(r.alert)).text(r.brand);
        break;
      }
    });
  });
})();

(function () {
  const B = window.BM;
  const pick = () => {
    const c = B.rows('current');
    if (!c || !c.length) return null;
    if (!B.state.brand || !c.some((r) => r.brand === B.state.brand)) {
      const g = c.filter((r) => r.alert === 'Gaining traction' && r.has_instagram === 'yes').sort((a, b) => +b.index_now - +a.index_now);
      B.state.brand = (g[0] || c[0]).brand;
    }
    return c.find((r) => r.brand === B.state.brand);
  };
  const redraw = () => ['explorer', 'b-name', 'b-index', 'b-change', 'b-gt', 'b-ig', 'b-alert', 'b-rank', 'b-forecast', 'season', 'b-season'].forEach((n) => dash.draw(n));

  dash.draw('brand-select', (sel) => {
    const c = B.rows('current');
    const cur = pick();
    const names = c ? c.map((r) => r.brand).sort((a, b) => a.localeCompare(b)) : [];
    sel.replaceChildren(...names.map((n) => new Option(n, n)));
    if (cur) sel.value = cur.brand;
    sel.onchange = () => { B.state.brand = sel.value; redraw(); };
  });

  const field = (name, key, fmt) => dash.draw(name, (el) => {
    const r = pick();
    if (!r) { el.textContent = '—'; return; }
    el.dataset.where = 'brand=' + B.enc(r.brand);
    el.textContent = fmt(r[key], r);
  });
  dash.draw('b-name', (el) => { const r = pick(); el.textContent = r ? r.brand : '—'; });
  field('b-index', 'index_now', (v) => B.f1(+v));
  field('b-change', 'change_4w', (v) => B.sgn1(+v));
  field('b-gt', 'google_trends_score', (v) => v === null || v === '' ? '—' : B.f1(+v));
  field('b-ig', 'instagram_score', (v) => v === null || v === '' ? 'No account' : B.f1(+v));
  field('b-rank', 'forecast_rank', (v) => String(v));
  field('b-forecast', 'forecast_8w', (v, r) => '8-week outlook: ' + v + (r.confidence === 'low' ? ' · low confidence (sparse or ambiguous data)' : '') + ' · driver: ' + B.driver(r));
  dash.draw('b-alert', (el) => { const r = pick(); if (!r) { el.textContent = '—'; return; } el.dataset.where = 'brand=' + B.enc(r.brand); el.textContent = r.alert; el.style.color = B.alertColor(r.alert); });

  dash.draw('explorer', (el) => {
    const d = dash.data('weekly');
    const r = pick();
    if (d.status !== 'ok' || !r) { B.empty(el, d.status); return; }
    const parse = d3.utcParse('%Y-%m-%d');
    const all = d.data.filter((x) => x.brand === r.brand).map((x) => ({ t: parse(x.week), idx: B.n(x.index), gt: B.n(x.google_trends_score), ig: B.n(x.instagram_score) })).sort((a, b) => a.t - b.t);
    const last = all.at(-1).t;
    const rows = all.filter((x) => x.t > d3.utcWeek.offset(last, -52));
    el.replaceChildren();
    const W = el.clientWidth, H = Math.max(280, Math.min(380, W * 0.5));
    const m = { l: 34, r: 12, t: 10, b: 28 };
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', 'Weekly momentum index, Google Trends score and Instagram score for ' + r.brand);
    const x = d3.scaleUtc().domain(d3.extent(rows, (v) => v.t)).range([m.l, W - m.r]);
    const vals = rows.flatMap((v) => [v.idx, v.gt, v.ig]).filter((v) => v !== null);
    const y = d3.scaleLinear().domain([Math.min(20, d3.min(vals) - 3), Math.max(80, d3.max(vals) + 3)]).range([H - m.b, m.t]);
    svg.append('rect').attr('x', m.l).attr('width', W - m.l - m.r).attr('y', y(55)).attr('height', y(45) - y(55)).attr('fill', 'var(--cds-chart-grid)').attr('opacity', 0.7);
    svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(Math.max(3, Math.floor(W / 110))).tickFormat(d3.utcFormat('%b %y')).tickSizeOuter(0));
    svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSizeOuter(0));
    const line = (k) => d3.line().defined((v) => v[k] !== null).x((v) => x(v.t)).y((v) => y(v[k]));
    const gtc = B.GT, igc = B.IG;
    svg.append('path').datum(rows).attr('d', line('gt')).attr('fill', 'none').style('stroke', gtc).attr('stroke-width', 1.5).attr('opacity', 0.85);
    if (rows.some((v) => v.ig !== null)) svg.append('path').datum(rows).attr('d', line('ig')).attr('fill', 'none').style('stroke', igc).attr('stroke-width', 1.5).attr('opacity', 0.85);
    svg.append('path').datum(rows).attr('d', line('idx')).attr('fill', 'none').attr('stroke', 'var(--color-fg)').attr('stroke-width', 2.5);
    const cs = (B.rows('cusum') || []).filter((c) => c.brand === r.brand).map((c) => ({ t: parse(c.week), up: c.direction === 'up' })).filter((c) => c.t >= rows[0].t);
    svg.selectAll('path.cs').data(cs).join('path').attr('class', 'cs').attr('d', (c) => c.up ? 'M0,-6L6,5L-6,5Z' : 'M0,6L6,-5L-6,-5Z').attr('transform', (c) => `translate(${x(c.t)},${H - m.b - 9})`).style('fill', (c) => c.up ? 'var(--color-ok)' : 'var(--color-bad)')
      .append('title').text((c) => 'Momentum shift ' + (c.up ? 'up' : 'down') + ', week of ' + d3.utcFormat('%-d %b %Y')(c.t));
    const tip = B.tip(el);
    const guide = svg.append('line').attr('y1', m.t).attr('y2', H - m.b).attr('stroke', 'var(--cds-chart-reference)').attr('opacity', 0);
    const fmtD = d3.utcFormat('%-d %b %Y'), bis = d3.bisector((v) => v.t).center;
    svg.append('rect').attr('x', m.l).attr('y', m.t).attr('width', W - m.l - m.r).attr('height', H - m.t - m.b).attr('fill', 'transparent')
      .on('mousemove', (ev) => { const [px] = d3.pointer(ev); const v = rows[bis(rows, x.invert(px))]; guide.attr('x1', x(v.t)).attr('x2', x(v.t)).attr('opacity', 1); tip.show(ev, ['Week of ' + fmtD(v.t), ['Momentum index', B.f1(v.idx)], ['Google Trends score', v.gt === null ? '—' : B.f1(v.gt)], ['Instagram score', v.ig === null ? 'no account' : B.f1(v.ig)]]); })
      .on('mouseleave', () => { guide.attr('opacity', 0); tip.hide(); });
  });
})();

(function () {
  const B = window.BM;
  const btSel = document.querySelectorAll('#bt-model');
  btSel.forEach((s) => s.addEventListener('change', () => { B.state.bt = s.value; dash.draw('bt-chart'); }));

  dash.draw('bt-chart', (el) => {
    const d = dash.data('backtest');
    if (d.status !== 'ok') { B.empty(el, d.status); return; }
    const k = B.state.bt, parse = d3.utcParse('%Y-%m-%d');
    const rows = d.data.map((r) => ({ t: parse(r.forecast_week), top: +r[k + '_top5_pct'], bot: +r[k + '_bottom5_pct'], all: +r.all_brands_pct }));
    el.replaceChildren();
    const W = el.clientWidth, H = Math.max(280, Math.min(380, W * 0.5));
    const m = { l: 44, r: 12, t: 12, b: 28 };
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', 'Actual 8-week change of the top-5 and bottom-5 picks in each forecast week');
    const x = d3.scaleUtc().domain(d3.extent(rows, (r) => r.t)).range([m.l, W - m.r]);
    const ext = d3.extent(rows.flatMap((r) => [r.top, r.bot, r.all]));
    const y = d3.scaleLinear().domain([Math.min(ext[0], -10), Math.max(ext[1], 10)]).nice().range([H - m.b, m.t]);
    svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(Math.max(3, Math.floor(W / 110))).tickFormat(d3.utcFormat('%-d %b')).tickSizeOuter(0));
    svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(6).tickFormat((v) => (v > 0 ? '+' : '') + v + '%').tickSizeOuter(0));
    svg.append('line').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(0)).attr('y2', y(0)).attr('stroke', 'var(--cds-chart-axis)');
    const ln = (key) => d3.line().x((r) => x(r.t)).y((r) => y(r[key]));
    svg.append('path').datum(rows).attr('d', ln('all')).attr('fill', 'none').attr('stroke', 'var(--cds-chart-reference)').attr('stroke-dasharray', '4 3').attr('stroke-width', 1.5);
    svg.append('path').datum(rows).attr('d', ln('top')).attr('fill', 'none').style('stroke', B.GOOD).attr('stroke-width', 2.2);
    svg.append('path').datum(rows).attr('d', ln('bot')).attr('fill', 'none').style('stroke', B.BAD).attr('stroke-width', 2.2);
    svg.selectAll('circle.t').data(rows).join('circle').attr('class', 't').attr('cx', (r) => x(r.t)).attr('cy', (r) => y(r.top)).attr('r', 2.5).style('fill', B.GOOD);
    svg.selectAll('circle.b').data(rows).join('circle').attr('class', 'b').attr('cx', (r) => x(r.t)).attr('cy', (r) => y(r.bot)).attr('r', 2.5).style('fill', B.BAD);
    const tip = B.tip(el), fmtD = d3.utcFormat('%-d %b %Y'), bis = d3.bisector((r) => r.t).center;
    const guide = svg.append('line').attr('y1', m.t).attr('y2', H - m.b).attr('stroke', 'var(--cds-chart-reference)').attr('opacity', 0);
    svg.append('rect').attr('x', m.l).attr('y', m.t).attr('width', W - m.l - m.r).attr('height', H - m.t - m.b).attr('fill', 'transparent')
      .on('mousemove', (ev) => { const [px] = d3.pointer(ev); const r = rows[bis(rows, x.invert(px))]; guide.attr('x1', x(r.t)).attr('x2', x(r.t)).attr('opacity', 1); tip.show(ev, ['Forecast made ' + fmtD(r.t), ['Top 5', B.pct1(r.top)], ['Bottom 5', B.pct1(r.bot)], ['All 30 brands', B.pct1(r.all)], ['Top beat bottom', r.top > r.bot ? 'yes' : 'no']]); })
      .on('mouseleave', () => { guide.attr('opacity', 0); tip.hide(); });
  });

  document.querySelectorAll('#m-h').forEach((s) => s.addEventListener('change', () => { B.state.h = s.value; dash.draw('models'); }));
  document.querySelectorAll('#m-metric').forEach((s) => s.addEventListener('change', () => { B.state.metric = s.value; dash.draw('models'); }));

  dash.draw('models', (el) => {
    const d = dash.data('models');
    if (d.status !== 'ok') { B.empty(el, d.status); return; }
    const h = +B.state.h, k = B.state.metric;
    const tests = ['80/20 test', '52-week check'];
    const rows = d.data.filter((r) => +r.horizon_weeks === h && r[k] !== null && r[k] !== '').map((r) => ({ model: r.model, test: r.test, v: +r[k] }));
    const models = d3.groups(rows, (r) => r.model).map(([mname, rs]) => ({ model: mname, v: d3.max(rs.filter((r) => r.test === '80/20 test'), (r) => r.v) ?? -9 })).sort((a, b) => b.v - a.v).map((x) => x.model);
    el.replaceChildren();
    const W = el.clientWidth, band = 40;
    const svg = d3.select(el).append('svg').attr('width', W).attr('role', 'img').attr('aria-label', 'Accuracy of each forecasting model in two tests');
    const probe = svg.append('text').style('font-size', '12px');
    const nameW = d3.max(models, (mm) => { probe.text(mm); return probe.node().getComputedTextLength(); }) || 100; probe.remove();
    const m = { l: Math.min(nameW + 14, W * 0.45), r: 44, t: 6, b: 26 };
    const H = m.t + models.length * band + m.b; svg.attr('height', H);
    const lo = Math.min(0, d3.min(rows, (r) => r.v)), hi = Math.max(0, d3.max(rows, (r) => r.v));
    const x = d3.scaleLinear().domain([lo, hi]).nice().range([m.l, W - m.r]);
    const y = d3.scaleBand().domain(models).range([m.t, H - m.b]).paddingInner(0.25);
    const yi = d3.scaleBand().domain(tests).range([0, y.bandwidth()]).padding(0.08);
    svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(Math.max(3, Math.floor((W - m.l) / 80))).tickSizeOuter(0));
    svg.append('line').attr('x1', x(0)).attr('x2', x(0)).attr('y1', m.t).attr('y2', H - m.b).attr('stroke', 'var(--cds-chart-axis)');
    svg.append('g').selectAll('text').data(models).join('text').attr('x', m.l - 10).attr('y', (mm) => y(mm) + y.bandwidth() / 2 + 4).attr('text-anchor', 'end').style('font-size', '12px')
      .style('font-weight', (mm) => mm === 'Chronos-2' ? 600 : 400).attr('fill', (mm) => mm.startsWith('Baseline') ? 'var(--color-fg-muted)' : 'var(--color-fg)').text((mm) => mm);
    const col = (r) => r.test === '80/20 test' ? B.GT : 'var(--cds-chart-muted)';
    const fmt = k === 'spearman' ? d3.format('.2f') : d3.format('.0%');
    const tip = B.tip(el);
    const g = svg.append('g').selectAll('g').data(rows).join('g');
    g.append('rect').attr('x', (r) => Math.min(x(0), x(r.v))).attr('width', (r) => Math.abs(x(r.v) - x(0))).attr('y', (r) => y(r.model) + yi(r.test)).attr('height', yi.bandwidth()).style('fill', col)
      .on('mousemove', (ev, r) => tip.show(ev, [r.model, ['Test', r.test], ['Horizon', h + ' weeks'], ['Value', fmt(r.v).replace('-', '−')]])).on('mouseleave', () => tip.hide());
    g.append('text').attr('x', (r) => r.v >= 0 ? x(r.v) + 4 : x(0) + 4).attr('text-anchor', 'start').attr('y', (r) => y(r.model) + yi(r.test) + yi.bandwidth() / 2 + 4).style('font-size', '11px').style('font-variant-numeric', 'tabular-nums')
      .attr('fill', 'var(--color-fg)').text((r) => fmt(r.v).replace('-', '−'));
  });
})();

(function () {
  const B = window.BM;
  const brandNow = () => { const c = B.rows('current'); if (!B.state.brand && c && c.length) { const g = c.filter((r) => r.alert === 'Gaining traction').sort((a, b) => +b.index_now - +a.index_now); B.state.brand = (g[0] || c[0]).brand; } return B.state.brand; };
  dash.draw('b-season', (el) => {
    const d = dash.data('season'); const b = brandNow();
    if (d.status !== 'ok' || !b) { el.textContent = '—'; return; }
    const r = d.data.find((x) => x.brand === b);
    el.dataset.where = 'brand=' + B.enc(b);
    el.textContent = r ? r.season_type + (r.note ? ' · ' + r.note : '') : '—';
    el.style.color = r && r.note ? 'var(--color-bad)' : 'var(--color-fg-muted)';
  });
  dash.draw('season', (el) => {
    const d = dash.data('season'); const b = brandNow();
    if (d.status !== 'ok' || !b) { B.empty(el, d.status); return; }
    const parse = d3.utcParse('%Y-%m-%d');
    const rows = d.data.filter((x) => x.brand === b).map((x) => { const t = parse(x.week); return { year: +x.year, doy: d3.utcDay.count(d3.utcYear(t), t), v: +x.google_trends, t }; });
    el.replaceChildren();
    const W = el.clientWidth, H = Math.max(220, Math.min(300, W * 0.36)), m = { l: 34, r: 48, t: 10, b: 26 };
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', 'Weekly Google Trends by calendar year for ' + b);
    const x = d3.scaleLinear().domain([0, 365]).range([m.l, W - m.r]);
    const y = d3.scaleLinear().domain([0, Math.max(10, d3.max(rows, (r) => r.v))]).nice().range([H - m.b, m.t]);
    const months = d3.range(12).map((i) => d3.utcDay.count(d3.utcYear(new Date(Date.UTC(2025, 0, 1))), new Date(Date.UTC(2025, i, 1))));
    svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).tickValues(months).tickFormat((v, i) => ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][i]).tickSizeOuter(0));
    svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(4).tickSizeOuter(0));
    svg.append('rect').attr('x', x(months[10])).attr('width', x(365) - x(months[10])).attr('y', m.t).attr('height', H - m.t - m.b).attr('fill', 'var(--cds-chart-grid)').attr('opacity', 0.6);
    const col = { 2024: '#B5B5B5', 2025: '#555555', 2026: '#1E9BAE' };
    const tip = B.tip(el), fmtD = d3.utcFormat('%-d %b %Y');
    d3.groups(rows, (r) => r.year).forEach(([yr, rs]) => {
      rs.sort((a, b2) => a.doy - b2.doy);
      svg.append('path').datum(rs).attr('d', d3.line().x((r) => x(r.doy)).y((r) => y(r.v))).attr('fill', 'none').style('stroke', col[yr] || 'var(--cds-chart-muted)').attr('stroke-width', yr === 2026 ? 2.6 : 1.8);
      const last = rs.at(-1);
      svg.append('text').attr('x', x(last.doy) + 5).attr('y', y(last.v) + 4).style('font-size', '11px').style('font-weight', 600).style('fill', col[yr]).text(yr);
      svg.selectAll(null).data(rs).join('circle').attr('cx', (r) => x(r.doy)).attr('cy', (r) => y(r.v)).attr('r', 6).attr('fill', 'transparent')
        .on('mousemove', (ev, r) => tip.show(ev, ['Week of ' + fmtD(r.t), ['Google Trends', String(r.v)]])).on('mouseleave', () => tip.hide());
    });
  });
})();
