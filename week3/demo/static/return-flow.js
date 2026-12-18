// Both layers end exactly at admission. The schematic lead time never enters metrics.
export const FORWARD_SECONDS = 0.85;
const RETURN_SECONDS = 1.45;
export const PREVIEW_SECONDS = FORWARD_SECONDS + RETURN_SECONDS;

// The event stream is ordered by dispatch, not grouped by task. A retry is also
// a call and becomes the origin of any following step, even after a pool change.
export function traceSources(calls) {
  const lastByTask = new Map();
  for (const call of calls) {
    const previous = lastByTask.get(call.task);
    if (call.source !== 0 && previous) {
      call.fromPool = previous.pool;
      call.preview = Math.min(PREVIEW_SECONDS, call.arrival - previous.arrival);
    }
    lastByTask.set(call.task, call);
  }
}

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
    const a = toward(vertices[i - 1]), b = toward(vertices[i + 1]);
    for (let j = 0; j <= 10; j++) {
      const t = j / 10, u = 1 - t;
      append([u*u*a[0] + 2*u*t*x + t*t*b[0], u*u*a[1] + 2*u*t*y + t*t*b[1]]);
    }
  }
  append(vertices.at(-1));
  const length = points.at(-1).s;
  function sample(s) {
    let i = 1;
    while (i + 1 < points.length && points[i].s < s) i++;
    const a = points[i - 1], b = points[i];
    const f = (s - a.s) / (b.s - a.s);
    return [a.x + f * (b.x - a.x), a.y + f * (b.y - a.y)];
  }
  return { points, length, sample };
}

export function geometry(w, h, small, outlets, origins) {
  const inset = small ? 9 : 18;
  const right = w - inset, bottom = h - (small ? 10 : 15);
  const left = inset, end = origins[0][0] - (small ? 61 : 76);
  const tracks = {};
  for (const [pool, start] of Object.entries(outlets)) {
    tracks[pool] = {};
    for (let i = 1; i < origins.length; i++) {
      const y = origins[i][1];
      tracks[pool][i] = track([
        start, [right, start[1]], [right, bottom], [left, bottom], [left, y], [end, y],
      ], small ? 7 : 13);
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
  ctx.lineJoin = ctx.lineCap = "round";
  ctx.lineWidth = small ? 1.15 : 1.45;
  // Opaque strokes avoid multiplying brightness where branches share the rail.
  ctx.strokeStyle = "#365368";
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
  for (let i = 1; i < origins.length; i++)
    arrow(ctx, end, origins[i][1], 0, colors[i], size);
  for (const f of [0.2, 0.5, 0.8])
    arrow(ctx, left + f * (right - left), bottom, Math.PI, "#88aabd", size);
  arrow(ctx, right, (Math.min(...Object.values(outlets).map(p => p[1])) + bottom) / 2, Math.PI/2, "#88aabd", size);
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
    for (let i = small ? 6 : 14; i >= 0; i -= 2)
      ctx.lineTo(...path.sample(Math.max(0, s - i)));
    ctx.stroke();
    ctx.globalAlpha = 0.94 / Math.sqrt(density);
    ctx.beginPath();
    ctx.arc(...head, small ? 1.45 : 2.05, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}
