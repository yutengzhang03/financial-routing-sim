const sum = (a) => a.reduce((x, y) => x + y, 0);
export function spark(ys, color) {
  const step = Math.max(1, Math.floor(ys.length / 36)),
    x = ys.filter((_, i) => i % step === 0);
  if (x.length < 2) return '';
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
// Samples are indexed by the second they finish. Never include later samples,
// even in axis bounds or hit testing. The right edge moves between arrivals.
export function liveWindow(length, now, span) {
  const end = Math.min(length, Math.max(1, now)),
    last = Math.floor(end) - 1;
  const left = Math.max(0, end - span);
  return { end, left, last, first: Math.floor(left), width: Math.max(1, end - left) };
}
// The stream sends overlapping pages. Order each page once, then look up the
// newest completed dialogue at fractional simulation time (including ties).
const recentPages = new WeakMap();
export function recentPage(run, time) {
  let rows = recentPages.get(run);
  if (!rows) {
    rows = run.tasks.filter((r) => r[3] != null && r[3] >= 0).sort((a, b) => a[3] - b[3] || a[0] - b[0]);
    recentPages.set(run, rows);
  }
  let lo = 0,
    hi = rows.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (rows[mid][3] <= time) lo = mid + 1;
    else hi = mid;
  }
  return { rows, end: lo };
}

// Play simultaneous completions in a stable order. After a long hover or a
// traffic burst, resume near live time rather than replaying an unbounded queue.
export function nextRecent(rows, end, latest, time, speed) {
  let next = end - 1;
  while (next > 0 && rows[next - 1][0] !== latest && time - rows[next - 1][3] < 0.45 * speed) next--;
  return next;
}

// End times are exclusive. Matching the batch engine's t−ε convention keeps
// exact-second readings consistent with the historical points on the chart.
const timelines = new WeakMap();
export function poolSnapshot(run, time) {
  let pools = timelines.get(run);
  if (!pools) {
    pools = Array.from('HML', () => [[], [], []]);
    for (const [, pool, , arrival, start, end] of run.events) {
      pools[pool][0].push(arrival);
      pools[pool][1].push(start);
      pools[pool][2].push(end);
    }
    for (const pool of pools) for (const times of pool) times.sort((a, b) => a - b);
    timelines.set(run, pools);
  }
  function count(times) {
    let lo = 0,
      hi = times.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (times[mid] < time) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
  return Object.fromEntries(
    pools.map(([arrivals, starts, ends], i) => {
      const n = count(starts);
      return ['HML'[i], { active: n - count(ends), queue: count(arrivals) - n }];
    }),
  );
}

// Animate only the latest completed sample. Hover, seek and paused charts
// always use the recorded values, never an observation from the next second.
export function chartMotion(spec, last, end, target, animate) {
  const prev = spec.motion;
  if (!prev || last !== prev.index || !animate) {
    const adjacent = animate && prev && last === prev.index + 1;
    spec.motion = { index: last, from: adjacent ? prev.bound : target, transition: !!adjacent };
  }
  const state = spec.motion;
  const t = state.transition ? Math.min(1, Math.max(0, (end - last - 1) / 0.85)) : 1;
  const mix = t * t * (3 - 2 * t);
  state.bound = state.from + (target - state.from) * mix;
  return { mix, bound: state.bound };
}

const axisFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
export function plot(el, spec, now, pick, animate = false) {
  const { lines, max, digits, unit, span, offset = 0 } = spec;
  const [g, w, h] = surface(el);
  if (w < 85 || h < 50) return;
  const { end, left: from, last, first, width } = liveWindow(lines[0].data.length, now - offset, span);
  const left = unit.includes('tok') ? 56 : 38,
    top = 13,
    ww = w - left - 19,
    hh = h - 42;
  const target =
    max ||
    Math.max(4, Math.ceil((Math.max(...lines.flatMap((l) => l.data.slice(first, last + 1))) * 1.04) / 4) * 4);
  const { mix, bound } = chartMotion(spec, last + offset, end + offset, target, animate);
  const x = (i) => left + (ww * (i + 1 - from)) / width,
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
    g.fillText(axisFormat.format(v) + (unit === '%' ? '%' : ''), left - 9, y(v) + 4);
  }
  g.textAlign = 'center';
  const interval = width === 40 ? (ww >= 440 ? 5 : 10) : Math.max(1, Math.ceil(width / (w < 400 ? 4 : 6)));
  for (let t = Math.ceil((from + offset) / interval) * interval - offset; t <= end; t += interval) {
    const stamp = t + offset;
    const label =
      stamp < 1000 ? stamp + 's' : Math.floor(stamp / 60) + ':' + String(stamp % 60).padStart(2, '0');
    g.fillText(label, Math.max(20, Math.min(w - 20, x(t - 1))), h - 6);
  }
  g.save();
  g.beginPath();
  g.rect(left, top - 5, ww + 6, hh + 10);
  g.clip();
  const valueAt = (data, i) =>
    i === last && data[i - 1] != null && data[i] != null
      ? data[i - 1] + mix * (data[i] - data[i - 1])
      : data[i];
  for (const l of lines) {
    let points = [];
    const tipValue = valueAt(l.data, last);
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
    for (let i = Math.max(0, first - 1); i <= last; i++) {
      if (l.data[i] == null) draw();
      else points.push([x(i), y(i === last ? tipValue : l.data[i])]);
    }

    if (points.length && end > last + 1) points.push([left + ww, y(tipValue)]);
    draw();
    if (l.data[last] != null) {
      g.beginPath();
      g.arc(left + ww, y(tipValue), 3, 0, Math.PI * 2);
      g.fillStyle = l.color;
      g.fill();
      g.strokeStyle = 'white';
      g.lineWidth = 1;
      g.stroke();
    }
  }
  g.restore();
  const tip = el.nextElementSibling;
  const index = (px) => Math.min(last, Math.max(first, Math.round(from + ((px - left) * width) / ww) - 1));
  const px = spec.pointer;
  if (px != null && px >= left && px <= left + ww) {
    const ix = index(px),
      at = x(ix);
    g.beginPath();
    g.setLineDash([4, 4]);
    g.lineWidth = 1;
    g.strokeStyle = '#8b9cb5';
    g.moveTo(at, top);
    g.lineTo(at, y(0));
    g.stroke();
    g.setLineDash([]);
    for (const l of lines) {
      if (l.data[ix] == null) continue;
      g.beginPath();
      g.arc(at, y(valueAt(l.data, ix)), 4.2, 0, Math.PI * 2);
      g.fillStyle = l.color;
      g.fill();
      g.strokeStyle = 'white';
      g.lineWidth = 1.7;
      g.stroke();
    }
    tip.hidden = false;
    if (tip.dataset.ix !== String(ix + offset)) {
      tip.dataset.ix = ix + offset;
      tip.innerHTML =
        '<b>第 ' +
        (ix + 1 + offset) +
        ' 秒</b>' +
        lines
          .map(
            (l) =>
              `<div><i class="dot" style="background:${l.color}"></i> ${l.name}　${l.data[ix] == null ? '—' : l.data[ix].toFixed(digits) + unit}</div>`,
          )
          .join('');
    }
    tip.style.top = '4px';
    tip.style.left = Math.max(0, at + tip.offsetWidth + 12 > w ? at - tip.offsetWidth - 11 : at + 11) + 'px';
  } else tip.hidden = true;
  el.onpointermove = (e) => {
    spec.pointer = e.offsetY >= top - 6 && e.offsetY <= top + hh + 5 ? e.offsetX : null;
    plot(el, spec, now, pick, animate);
  };
  el.onpointerleave = el.onpointercancel = () => {
    spec.pointer = null;
    plot(el, spec, now, pick, animate);
  };
  el.onclick = (e) => {
    if (e.offsetX < left || e.offsetX > left + ww) return;
    spec.pointer = null;
    pick(index(e.offsetX) + 1 + offset);
  };
}
// W3 return-rail geometry and cadence. The W4 trace is decoded once per run.
// Both layers end exactly at admission. The schematic lead time never enters metrics.
export const FORWARD_SECONDS = 0.85;
const RETURN_SECONDS = 1.45;
export const PREVIEW_SECONDS = FORWARD_SECONDS + RETURN_SECONDS;

export function phase(call, t, loop) {
  const duration = loop && call.fromPool ? call.preview : FORWARD_SECONDS;
  const remaining = call.arrival - t;
  if (remaining <= 0 || remaining > duration) return null;
  // First requests always enter directly. Allow short successive calls to use
  // a compressed path without showing a return before the previous admission.
  const elapsed = 1 - remaining / duration;
  const split = loop && call.fromPool ? RETURN_SECONDS / PREVIEW_SECONDS : 0;
  return elapsed < split
    ? { returning: true, progress: elapsed / split }
    : { returning: false, progress: (elapsed - split) / (1 - split) };
}

// Round each bend once. Drawing and distance-based motion use the same samples.
function track(vertices, radius) {
  const points = [];
  const append = ([x, y]) => {
    const p = points.at(-1);
    const distance = p ? Math.hypot(x - p.x, y - p.y) : 0;
    if (!p || distance) points.push({ x, y, s: (p?.s ?? 0) + distance });
  };
  append(vertices[0]);
  for (let i = 1; i < vertices.length - 1; i++) {
    const [x, y] = vertices[i];
    const toward = ([u, v]) => {
      const a = Math.min(0.5, radius / (Math.hypot(u - x, v - y) || 1));
      return [x + a * (u - x), y + a * (v - y)];
    };
    const a = toward(vertices[i - 1]),
      b = toward(vertices[i + 1]);
    for (let j = 0; j <= 10; j++) {
      const t = j / 10,
        u = 1 - t;
      append([u * u * a[0] + 2 * u * t * x + t * t * b[0], u * u * a[1] + 2 * u * t * y + t * t * b[1]]);
    }
  }
  append(vertices.at(-1));
  const length = points.at(-1).s;
  function sample(s) {
    let i = 1;
    while (i + 1 < points.length && points[i].s < s) i++;
    const a = points[i - 1],
      b = points[i];
    const f = (s - a.s) / (b.s - a.s);
    return [a.x + f * (b.x - a.x), a.y + f * (b.y - a.y)];
  }
  return { points, length, sample };
}

export function geometry(w, h, small, outlets, origins) {
  const inset = small ? 9 : 18;
  const right = w - inset,
    bottom = h - (small ? 10 : 15);
  const left = inset,
    end = origins[0][0] - (small ? 61 : 76);
  const tracks = {};
  for (const [pool, start] of Object.entries(outlets)) {
    tracks[pool] = {};
    for (let i = 1; i < origins.length; i++) {
      const y = origins[i][1];
      tracks[pool][i] = track(
        [start, [right, start[1]], [right, bottom], [left, bottom], [left, y], [end, y]],
        small ? 7 : 13,
      );
    }
  }
  return { tracks, right, bottom, left, end };
}

function arrow(ctx, x, y, angle, color, size) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.beginPath();
  ctx.moveTo(-size, -size * 0.68);
  ctx.lineTo(0, 0);
  ctx.lineTo(-size, size * 0.68);
  ctx.strokeStyle = color;
  ctx.stroke();
  ctx.restore();
}

export function drawReturn(ctx, layout, origins, outlets, packets, colors, small) {
  const { tracks, right, bottom, left, end } = layout;
  ctx.save();
  ctx.lineJoin = ctx.lineCap = 'round';
  ctx.lineWidth = small ? 1.15 : 1.45;
  // Opaque strokes avoid multiplying brightness where branches share the rail.
  ctx.strokeStyle = '#365368';
  for (const branches of Object.values(tracks)) {
    for (const path of Object.values(branches)) {
      ctx.beginPath();
      for (const p of path.points) ctx.lineTo(p.x, p.y);
      ctx.stroke();
    }
  }
  for (const [id, [x, y]] of Object.entries(outlets)) {
    ctx.fillStyle = colors[id];
    ctx.beginPath();
    ctx.arc(x, y, small ? 2 : 3, 0, 2 * Math.PI);
    ctx.fill();
  }
  const size = small ? 4 : 5;
  for (let i = 1; i < origins.length; i++) arrow(ctx, end, origins[i][1], 0, colors[i], size);
  for (const f of [0.2, 0.5, 0.8]) arrow(ctx, left + f * (right - left), bottom, Math.PI, '#88aabd', size);
  arrow(
    ctx,
    right,
    (Math.min(...Object.values(outlets).map((p) => p[1])) + bottom) / 2,
    Math.PI / 2,
    '#88aabd',
    size,
  );
  const density = Math.max(1, packets.length / (small ? 16 : 62));
  for (const { call, progress } of packets) {
    const path = tracks[call.fromPool]?.[call.source];
    if (!path) continue;
    const s = path.length * progress;
    const c = colors[call.source];
    const head = path.sample(s);
    ctx.strokeStyle = ctx.fillStyle = c;
    ctx.globalAlpha = 0.48 / density;
    ctx.beginPath();
    for (let i = small ? 6 : 14; i >= 0; i -= 2) ctx.lineTo(...path.sample(Math.max(0, s - i)));
    ctx.stroke();
    ctx.globalAlpha = 0.94 / Math.sqrt(density);
    ctx.beginPath();
    ctx.arc(...head, small ? 1.45 : 2.05, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

const flows = new WeakMap();
const tones = ['#66e5cb', '#b9a1ff', '#76beff', '#ffb563'];
const sources = ['新任务', '沿用模型', '切换模型', '重新生成'];
const poolColors = [tones[1], tones[2], tones[0]];
export function packetsFor(r) {
  if (flows.has(r)) return flows.get(r);
  const last = new Map(),
    all = r.events.map(([task, pool, replica, arrival, start, done, action, retry, switching, index]) => {
      const prev = last.get(task);
      const source = retry ? 3 : switching ? 2 : index ? 1 : 0;
      const fromPool = prev?.pool ?? 'HML'.indexOf((r.rows?.get(task) ?? r.tasks[task])[8][index - 1]);
      const call = {
        task,
        pool,
        replica,
        arrival,
        start,
        done,
        source,
        fromPool: fromPool < 0 ? null : String(fromPool),
        preview: Math.min(PREVIEW_SECONDS, prev ? arrival - prev.arrival : PREVIEW_SECONDS),
        color: retry ? 3 : [2, 5, 6, 8, 9].includes(action) ? 1 : 0,
      };
      last.set(task, call);
      return call;
    });
  flows.set(r, all);
  return all;
}
function point(a, b, t) {
  const k = (a[0] + b[0]) / 2;
  return [
    a[0] * (1 - t) ** 3 + 3 * k * t * (1 - t) + b[0] * t ** 3,
    a[1] + (b[1] - a[1]) * t * t * (3 - 2 * t),
  ];
}
function stroke(g, a, b, color) {
  const k = (a[0] + b[0]) / 2;
  g.beginPath();
  g.moveTo(...a);
  g.bezierCurveTo(k, a[1], k, b[1], ...b);
  g.lineWidth = 1.55;
  g.strokeStyle = color;
  g.stroke();
}
function glow(g, x, y, color, r = 2.8) {
  g.beginPath();
  g.fillStyle = color;
  g.shadowColor = color;
  g.shadowBlur = 7;
  g.arc(x, y, r, 0, Math.PI * 2);
  g.fill();
  g.shadowBlur = 0;
}
function box(g, x, y, w, h, r, fill, border) {
  g.beginPath();
  g.roundRect(x, y, w, h, r);
  g.fillStyle = fill;
  g.fill();
  if (border) {
    g.strokeStyle = border;
    g.lineWidth = 1;
    g.stroke();
  }
}
function text(g, x, y, word, size, color, align = 'left', bold = 500, max = 999) {
  g.font = bold + ' ' + size + 'px -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif';
  g.textAlign = align;
  g.fillStyle = color;
  g.textBaseline = 'middle';
  g.fillText(word, x, y, max);
}
export function network(el, r, time, router, select, returns) {
  const [g, w, h] = surface(el);
  if (w < 1 || h < 1) return;
  const mobile = w < 602;
  const routeH = mobile ? h * 0.44 : h;
  const compact = w < 920,
    hub = [Math.round(w * (mobile ? 0.52 : 0.31)), routeH * 0.48];
  const radius = Math.min(mobile ? 31 : compact ? 40 : 54, routeH * 0.145);
  const startX = mobile ? 85 : compact ? 104 : 139,
    dst = Math.round(w * 0.48),
    right = w - (mobile ? 8 : returns ? 47 : 20),
    width = right - (mobile ? 8 : dst);
  const pad = mobile ? 7 : returns ? 36 : 18,
    gap = mobile ? 6 : Math.min(17, h * 0.033),
    boxH = (h - (mobile ? routeH : 13) - pad - 2 * gap) / 3;
  const origins = sources.map((_, i) => [startX, hub[1] + (i - 1.5) * routeH * 0.193]);
  const devices = [r.config, ...(r.config.extra || [])];
  const slots = Array.from('HML', (m) => Array.from({ length: r.layout[m] }, () => []));
  const wait = [0, 0, 0],
    hits = [],
    outlets = {},
    dest = [],
    packets = [],
    moving = [];
  for (const c of packetsFor(r)) {
    if (c.arrival > time + PREVIEW_SECONDS) break;
    if (c.arrival > time) {
      const pos = phase(c, time, returns);
      if (pos) (pos.returning ? packets : moving).push({ call: c, ...pos });
    } else if (c.done > time) {
      if (c.start > time) wait[c.pool]++;
      else slots[c.pool][c.replica].push(c);
    }
  }
  for (let j = 0; j < 3; j++) {
    const y = 13 + j * (boxH + gap) + boxH / 2;
    dest.push(mobile ? [w - 43, routeH * (0.17 + j * 0.31)] : [dst, y]);
    if (mobile) text(g, w - 35, dest[j][1], 'HML'[j], 13, poolColors[j]);
    if (slots[j].length) {
      stroke(g, hub, dest[j], poolColors[j] + 'a8');
      outlets[j] = mobile ? [w - 21, dest[j][1]] : [right, y];
    }
  }
  if (returns) {
    const signature = [w, h, ...slots.map((a) => a.length)].join('/');
    if (el.railKey !== signature) {
      el.railKey = signature;
      el.rail = geometry(w, routeH, mobile, outlets, origins);
    }
    const layout = el.rail;
    drawReturn(g, layout, origins, outlets, packets, [null, '#94b4dd', tones[2], tones[3]], mobile);
  }
  for (const [i, from] of origins.entries()) {
    stroke(g, from, hub, ['#436680', '#49657e', '#406b9d', '#825b36'][i]);
    const col = i < 2 ? '#c0d2ec' : tones[i];
    text(g, startX - 11, from[1], sources[i], compact ? 12 : 14, col, 'right');
    glow(g, ...from, col, 2.3);
  }
  for (const { call: c, progress: t } of moving) {
    const [a, b, f] = t < 0.48 ? [origins[c.source], hub, t / 0.48] : [hub, dest[c.pool], (t - 0.48) / 0.52];
    const p = point(a, b, f),
      col = tones[c.color];
    g.beginPath();
    g.moveTo(...point(a, b, Math.max(f - 0.055, 0)));
    g.lineTo(...p);
    g.lineWidth = 2;
    g.strokeStyle = col + '88';
    g.stroke();
    if (c.source === 2) glow(g, ...p, tones[2], 4.6);
    glow(g, ...p, col, c.color === 3 ? 3.5 : 2.6);
  }
  g.save();
  g.translate(...hub);
  const grad = g.createRadialGradient(0, 0, 0, 0, 0, radius * 1.6);
  grad.addColorStop(0, '#1d595a');
  grad.addColorStop(0.61, '#123240');
  grad.addColorStop(0.65, '#56e9ce26');
  grad.addColorStop(1, '#54e9c800');
  g.fillStyle = grad;
  g.fillRect(-radius * 2, -radius * 2, radius * 4, radius * 4);
  for (let i = 0; i < 2; i++) {
    g.beginPath();
    g.arc(0, 0, radius + i * 7, 0, Math.PI * 2);
    g.strokeStyle = i ? '#49bda0a8' : '#6bf1d2';
    g.lineWidth = i ? 1 : 2;
    g.stroke();
  }
  glow(g, Math.cos(time * 1.5) * (radius + 7), Math.sin(time * 1.5) * (radius + 7), tones[0], 2.7);
  text(g, 0, -8, router, compact ? 13 : 16, '#a0f6de', 'center', 650, radius * 1.82);
  text(g, 0, 12, 'ROUTER', 10, '#86b8bd', 'center', 600);
  g.restore();
  let running = 0;
  for (let i = 0; i < 3; i++) {
    const m = 'HML'[i],
      limits = (r.replicaGroups?.[m] || Array(r.layout[m]).fill(0)).map(
        (index) => devices[index].pools[m].limit,
      ),
      col = poolColors[i],
      mid = mobile ? routeH + boxH / 2 + i * (boxH + gap) : dest[i][1],
      top = mid - boxH / 2;
    const n = slots[i].length,
      nActive = sum(slots[i].map((a) => a.length));
    running += nActive;
    const size = compact ? 12 : 14,
      x = (mobile ? 8 : dst) + (compact ? 12 : 19);
    box(g, mobile ? 8 : dst, top, width, boxH, 12, '#111f32', n ? col + '75' : '#324055');
    if (n) {
      glow(g, ...dest[i], col, 3.3);
      if (returns) glow(g, ...outlets[i], col, 3);
    }
    text(
      g,
      x,
      mid - 14,
      ['DeepSeek-V4-Flash', 'Qwen4-35B-A3B', 'Qwen3.5-4B'][i],
      size + 2,
      n ? col : '#8594ac',
      'left',
      650,
      width * 0.405,
    );
    const ratio = n ? Math.round((100 * nActive) / sum(limits)) : 0;
    text(
      g,
      x,
      mid + 13,
      n ? sum(devices.map((g) => g.pools[m].cards)) + ' 卡 · ' + n + ' 副本 · ' + ratio + '%' : '未部署',
      size - 1,
      '#a8bdd7',
      'left',
      450,
      width * 0.4,
    );
    const sx = (mobile ? 8 : dst) + width * 0.46,
      space = width * 0.305;
    const cols = Math.min(n, Math.floor(space / 5)),
      step = Math.min(19, space / cols);
    for (let j = 0; j < cols; j++) {
      const group = slots[i].slice(Math.floor((j * n) / cols), Math.floor(((j + 1) * n) / cols));
      const list = group.flat(),
        cap = sum(limits.slice(Math.floor((j * n) / cols), Math.floor(((j + 1) * n) / cols)));
      const barW = Math.max(2, step - 2.2),
        sx0 = sx + j * step;
      const bh = Math.min(boxH - 20, 100),
        y0 = mid - bh / 2;
      g.save();
      box(g, sx0, y0, barW, bh, Math.min(3, barW / 2), '#283a51');
      g.clip();
      const dy = bh / cap,
        margin = Math.min(0.94, dy * 0.28);
      for (let z = 0; z < list.length; z++) {
        const c = list[z];
        g.fillStyle = tones[c.color];
        if (dy >= 1.65) {
          const floor = Math.round(y0 + bh - z * dy),
            ceil = Math.round(y0 + bh - (z + 1) * dy);
          g.fillRect(sx0, ceil, barW, Math.max(1, floor - ceil - 1));
        } else g.fillRect(sx0, y0 + bh - (z + 1) * dy, barW, dy - margin);
      }
      g.restore();
    }
    for (const [j, nm] of ['运行', '排队'].entries()) {
      const y = mid + (j ? 14 : -14),
        v = j ? wait[i] : nActive;
      text(g, right - (compact ? 43 : 58), y, nm, size - 1, '#94aaca', 'right');
      text(
        g,
        right - (compact ? 9 : 16),
        y,
        String(v),
        size + 2,
        j ? tones[3] : '#f4f8ff',
        'right',
        650,
        compact ? 32 : 41,
      );
    }
    hits.push([top, top + boxH, m]);
  }
  el.onclick = (e) => {
    const hit = hits.find(([y, b]) => e.offsetY >= y && e.offsetY <= b);
    if (hit && e.offsetX >= (mobile ? 8 : dst) && e.offsetX <= right) select(hit[2]);
  };
  el.onpointermove = (e) => {
    el.style.cursor = e.offsetX >= (mobile ? 8 : dst) && e.offsetX <= right ? 'pointer' : 'default';
  };
  return { running, queued: sum(wait) };
}
