const sum = (a) => a.reduce((x, y) => x + y, 0);
export function spark(ys, color) {
  const step = Math.max(1, Math.floor(ys.length / 36)),
    x = ys.filter((_, i) => i % step === 0);
  const min = Math.min(...x),
    max = Math.max(...x),
    pts = x.map((v, i) => [(i * 110) / (x.length - 1), 32 - ((v - min) / (max - min || 1)) * 26]);
  const d = 'M' + pts.map((p) => p.join(',')).join('L');
  return `<svg class="spark" viewBox="0 0 110 40" aria-hidden="true"><defs><linearGradient x1="0" y1="0" x2="0" y2="1" id="s${color.slice(1)}"><stop stop-color="${color}" stop-opacity=".18"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs><path fill="url(#s${color.slice(1)})" d="${d} L110,39 0,39 Z"/><path fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" d="${d}"/></svg>`;
}
function surface(el) {
  const d = window.devicePixelRatio || 1,
    w = el.clientWidth,
    h = el.clientHeight;
  if (el.width !== Math.round(w * d) || el.height !== Math.round(h * d)) {
    el.width = w * d;
    el.height = h * d;
  }
  const g = el.getContext('2d');
  g.setTransform(d, 0, 0, d, 0, 0);
  g.clearRect(0, 0, w, h);
  return [g, w, h];
}
export function plot(el, { lines, max, digits, unit }, second, pick) {
  const [g, w, h] = surface(el),
    n = lines[0].data.length,
    start = lines[0].start || 1;
  const left = unit.includes('tok') ? 50 : 38,
    top = 13,
    ww = w - left - 17,
    hh = h - 42;
  const bound = max || Math.max(4, Math.ceil((Math.max(...lines.flatMap((l) => l.data)) * 1.04) / 4) * 4);
  const x = (i) => left + (i * ww) / Math.max(1, n - 1),
    y = (v) => top + hh * (1 - v / bound);
  g.font = '11px -apple-system, sans-serif';
  g.fillStyle = '#8090a5';
  g.lineWidth = 1;
  for (let j = 0; j <= 4; j++) {
    let v = (j * bound) / 4;
    g.strokeStyle = '#e9eef5';
    g.beginPath();
    g.moveTo(left, y(v));
    g.lineTo(w - 17, y(v));
    g.stroke();
    g.textAlign = 'right';
    g.fillText(v.toLocaleString('en-US') + (unit === '%' ? '%' : ''), left - 9, y(v) + 4);
  }
  g.textAlign = 'center';
  const ticks = Math.min(n - 1, w < 400 ? 4 : 6);
  for (let j = 0; j <= ticks; j++) {
    let i = Math.round(((n - 1) * j) / (ticks || 1));
    g.fillText(i + start + 's', x(i), h - 6);
  }
  for (const l of lines) {
    let points = [];
    function draw() {
      if (!points.length) return;
      g.beginPath();
      g.moveTo(...points[0]);
      for (let i = 1; i < points.length; i++) {
        const [a, b] = points[i - 1],
          [c, d] = points[i];
        g.bezierCurveTo((a + c) / 2, b, (a + c) / 2, d, c, d);
      }
      g.lineJoin = 'round';
      g.lineWidth = 2.2;
      g.strokeStyle = l.color;
      g.stroke();
      g.lineTo(points.at(-1)[0], y(0));
      g.lineTo(points[0][0], y(0));
      g.closePath();
      const grad = g.createLinearGradient(0, top, 0, y(0));
      grad.addColorStop(0, l.color + '22');
      grad.addColorStop(1, l.color + '01');
      g.fillStyle = grad;
      g.fill();
      if (points.length === 1) {
        g.beginPath();
        g.arc(...points[0], 2, 0, Math.PI * 2);
        g.fillStyle = l.color;
        g.fill();
      }
      points = [];
    }
    l.data.forEach((v, i) => {
      if (v == null) draw();
      else points.push([x(i), y(v)]);
    });
    draw();
  }
  const ix = second - start;
  if (ix >= 0 && ix < n) {
    g.beginPath();
    g.setLineDash([4, 4]);
    g.lineWidth = 1;
    g.strokeStyle = '#8b9cb5';
    g.moveTo(x(ix), top);
    g.lineTo(x(ix), y(0));
    g.stroke();
    g.setLineDash([]);
    for (const l of lines) {
      if (l.data[ix] == null) continue;
      g.beginPath();
      g.arc(x(ix), y(l.data[ix]), 4.2, 0, Math.PI * 2);
      g.fillStyle = l.color;
      g.fill();
      g.strokeStyle = 'white';
      g.lineWidth = 1.7;
      g.stroke();
    }
  }
  const index = (e) => Math.min(n - 1, Math.max(0, Math.round(((e.offsetX - left) / ww) * (n - 1))));
  const tip = el.nextElementSibling;
  el.onpointermove = (e) => {
    let i = index(e);
    tip.hidden = false;
    tip.innerHTML =
      '<b>第 ' +
      (start + i) +
      ' 秒</b>' +
      lines
        .map(
          (l) =>
            `<div><i class="dot" style="background:${l.color}"></i> ${l.name}　${l.data[i] == null ? '—' : l.data[i].toFixed(digits) + unit}</div>`,
        )
        .join('');
    tip.style.top = '6px';
    tip.style.left = Math.max(0, Math.min(w - tip.offsetWidth, x(i) + 11)) + 'px';
  };
  el.onpointerleave = () => (tip.hidden = true);
  el.onclick = (e) => pick(index(e) + start);
}
export function network(el, r, time, colors, select) {
  const [g, w, h] = surface(el),
    pools = ['H', 'M', 'L'],
    s = r.series[Math.min(r.series.length - 1, Math.floor(time))];
  const x = w * 0.33,
    end = w * 0.65,
    mid = h * 0.5;
  const y = (j) => h * (0.17 + 0.33 * j);
  function text(str, x, y, size, color = '#e7eefb', align = 'left') {
    g.fillStyle = color;
    g.font = '500 ' + size + 'px -apple-system, sans-serif';
    g.textAlign = align;
    g.fillText(str, x, y);
  }
  function circle(x, y, r, c) {
    g.beginPath();
    g.arc(x, y, r, 0, Math.PI * 2);
    g.fillStyle = c;
    g.fill();
  }
  function path(a, b, c, d, t, hue) {
    const k = (a + c) / 2;
    if (t === null) {
      g.strokeStyle = hue + '88';
      g.lineWidth = 1.35;
      g.beginPath();
      g.moveTo(a, b);
      g.bezierCurveTo(k, b, k, d, c, d);
      g.stroke();
      return;
    }
    const px = a * (1 - t) ** 3 + 3 * k * (1 - t) * t + c * t ** 3,
      py = b * (1 - 3 * t * t + 2 * t ** 3) + d * t * t * (3 - 2 * t);
    circle(px, py, 6, hue + '33');
    circle(px, py, 3, hue);
  }
  for (let j = 0; j < 7; j++) path(13, 33 + (j * (h - 66)) / 6, x - 44, mid, null, '#539cc5');
  const slots = pools.map((m) => Array(r.layout[m]).fill(0));
  for (const e of r.events) {
    const [, j, ri, at, start, done] = e;
    if (at > time + 1.6) break;
    if (start <= time && time < done) slots[j][ri]++;
  }
  for (let j = 0; j < 3; j++) {
    const m = pools[j],
      v = s[m],
      c = colors[m],
      n = r.layout[m],
      p = r.config.pools[m];
    path(x + 44, mid, end, y(j), null, c);
    const left = end + 13,
      top = y(j) - 47;
    g.fillStyle = '#192c46';
    g.beginPath();
    g.roundRect(end, top, w - end - 5, 94, 10);
    g.fill();
    text(m + '  ' + ['DeepSeek V4 Flash', 'Qwen4 35B', 'Qwen3.5 4B'][j], left, top + 23, 14);
    text(n ? Math.round((100 * v.active) / (p.limit * n)) + '%' : '停用', w - 18, top + 23, 15, c, 'right');
    const cols = Math.min(n, 48),
      slot = (w - end - 34) / Math.max(cols, 1);
    for (let i = 0; i < cols; i++) {
      const b = slots[j].slice(Math.floor((i * n) / cols), Math.floor(((i + 1) * n) / cols));
      const ratio = sum(b) / (b.length * p.limit);
      g.fillStyle = '#334760';
      g.fillRect(left + slot * i, top + 36, slot - 2, 22);
      g.fillStyle = c;
      g.fillRect(left + slot * i, top + 58 - ratio * 22, slot - 2, ratio * 22);
    }
    text(p.cards + ' 卡 · ' + n + ' 副本', left, top + 80, 12, '#b6c9e2');
    text('运行 ' + v.active + '   排队 ' + v.queue, w - 18, top + 80, 12, '#b6c9e2', 'right');
  }
  for (const e of r.events) {
    const [id, j, , at] = e;
    if (at > time + 1.6) break;
    if (at < time) continue;
    let t = (time - at + 1.6) / 1.6;
    if (t < 0.5) path(13, 33 + ((id % 7) * (h - 66)) / 6, x - 44, mid, t * 2, '#7bcadf');
    else path(x + 44, mid, end, y(j), 2 * t - 1, colors[pools[j]]);
  }
  circle(x, mid, 57, '#4ce4c41a');
  circle(x, mid, 47, '#68ead0');
  circle(x, mid, 45, '#153f4a');
  text('Router', x, mid + 5, 16, '#7af5da', 'center');
  el.style.cursor = 'pointer';
  el.onclick = (e) => {
    if (e.offsetX >= end) select(pools[Math.min(2, Math.floor((e.offsetY * 3) / h))]);
  };
}
