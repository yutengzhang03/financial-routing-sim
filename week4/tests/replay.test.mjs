import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  packetsFor,
  phase,
  geometry,
  plot,
  liveWindow,
  poolSnapshot,
  recentPage,
  nextRecent,
  chartMotion,
} from '../console/static/charts.js';

test('recover the previous pool across interleaved requests, including H (index zero)', () => {
  const run = {
    events: [
      [0, 0, 1, 0, 0, 1, 9, 0, 0, 0],
      [1, 1, 2, 0.2, 0.3, 1, 4, 0, 0, 0],
      [0, 0, 1, 1.5, 2, 3, 9, 1, 0, 1],
      [1, 1, 2, 2, 3, 4, 3, 0, 0, 1],
      [0, 2, 0, 4, 4, 6, 2, 0, 1, 2],
    ],
    tasks: [{ 8: 'HHL' }, { 8: 'MM' }],
  };
  const calls = packetsFor(run);
  assert.deepEqual(
    calls.map((x) => x.source),
    [0, 0, 3, 1, 2],
  );
  assert.deepEqual(
    calls.map((x) => x.fromPool),
    [null, null, '0', '1', '0'],
  );
  assert.equal(phase(calls[2], 0.25, true).returning, true);
  assert.equal(phase(calls[2], 0.25, false), null);
  assert.equal(phase(calls[2], 1.5, true), null);
  assert.equal(phase(calls[0], -0.4, true).returning, false);
  assert.equal(packetsFor(run), calls);
});
test('prewarm predecessor is recovered even when it ended before the window', () => {
  const [c] = packetsFor({ events: [[0, 1, 0, 2, 2.4, 4, 4, 0, 1, 1]], tasks: [{ 8: 'LM' }] });
  assert.equal(c.fromPool, '2');
  assert.equal(phase(c, 1.9, true).returning, false);
});
test('return rails connect to the source label on mobile and desktop', () => {
  for (const mobile of [false, true]) {
    const rail = geometry(800, 400, mobile, { 0: [745, 80] }, [
      [120, 60],
      [120, 140],
      [120, 200],
      [120, 260],
    ]);
    for (const [i, t] of Object.entries(rail.tracks[0])) {
      assert.deepEqual(t.sample(0), [745, 80]);
      assert.deepEqual(t.sample(t.length), [rail.end, [60, 140, 200, 260][i]]);
    }
  }
});

test('live chart window scrolls continuously and never selects an upcoming sample', () => {
  assert.deepEqual(liveWindow(60, 19.5, 15), { end: 19.5, left: 4.5, first: 4, last: 18, width: 15 });
  assert.deepEqual(liveWindow(60, 20, 15), { end: 20, left: 5, first: 5, last: 19, width: 15 });
  assert.deepEqual(liveWindow(60, 55, 40), { end: 55, left: 15, first: 15, last: 54, width: 40 });
  for (const span of [10, 15, 30, 40, 60]) {
    for (let now = 1; now < 61; now += 0.25) {
      const w = liveWindow(60, now, span);
      assert.ok(w.last + 1 <= now && w.first >= 0 && w.last < 60 && w.last >= w.first);
      assert.ok(w.width <= span && w.width > 0);
    }
  }
});
test('hover is the only source of a cursor, and the tooltip excludes future values', () => {
  const oldWindow = globalThis.window;
  globalThis.window = { devicePixelRatio: 1 };
  try {
    const dashes = [];
    const ctx = new Proxy(
      { setLineDash: (xs) => dashes.push(...xs), createLinearGradient: () => ({ addColorStop() {} }) },
      {
        get: (o, k) => o[k] ?? (() => {}),
      },
    );
    const tip = { dataset: {}, style: {}, offsetWidth: 100 };
    const canvas = { getContext: () => ctx, clientWidth: 440, clientHeight: 200, nextElementSibling: tip };
    let clicked;
    const spec = {
      lines: [{ name: 'Pool', color: '#ffaaee', data: [11, 22, 9999] }],
      span: 15,
      digits: 0,
      unit: '%',
    };
    plot(canvas, spec, 2.5, (t) => (clicked = t));
    assert.equal(tip.hidden, true);
    assert.equal(dashes.length, 0);
    canvas.onpointermove({ offsetX: 414, offsetY: 51 });
    assert.match(tip.innerHTML, /22%/);
    assert.doesNotMatch(tip.innerHTML, /9999/);
    assert.ok(dashes.length > 0);
    canvas.onclick({ offsetX: 414 });
    assert.equal(clicked, 2);
    canvas.onpointerleave();
    assert.equal(tip.hidden, true);
    // Local samples 1 and 2 are now seconds 181 and 182 of the same session.
    spec.offset = 180;
    plot(canvas, spec, 182.5, (t) => (clicked = t));
    canvas.onpointermove({ offsetX: 414, offsetY: 51 });
    assert.match(tip.innerHTML, /第 182 秒/);
    canvas.onclick({ offsetX: 414 });
    assert.equal(clicked, 182);
  } finally {
    if (oldWindow === undefined) delete globalThis.window;
    else globalThis.window = oldWindow;
  }
});

test('pool counts follow admission and completion inside each second, including backward seeks', () => {
  const run = {
    events: [
      [1, 0, 0, -0.5, -0.3, 1.4],
      [2, 0, 1, 1.1, 1.5, 2.1],
      [3, 1, 0, 1.25, 1.25, 1.6],
      [4, 0, 0, 1.3, 1.4, 1.8],
    ],
  };
  for (const time of [1, 1.1, 1.3, 1.4, 1.45, 1.5, 1.7, 1.9, 2.1, 2.2, 1.45, 0.9]) {
    const snapshot = poolSnapshot(run, time);
    for (const [i, m] of [...'HML'].entries()) {
      const pool = run.events.filter((e) => e[1] === i);
      assert.deepEqual(snapshot[m], {
        active: pool.filter((e) => e[4] < time && e[5] >= time).length,
        queue: pool.filter((e) => e[3] < time && e[4] >= time).length,
      });
    }
  }
});

test('new observations and axis scale ease together, but seeks and pauses take effect immediately', () => {
  const spec = {};
  assert.deepEqual(chartMotion(spec, 39, 40, 4, true), { mix: 1, bound: 4 });
  assert.deepEqual(chartMotion(spec, 40, 41, 16, true), { mix: 0, bound: 4 });
  const mid = chartMotion(spec, 40, 41.425, 16, true);
  assert.ok(Math.abs(mid.mix - 0.5) < 1e-8 && Math.abs(mid.bound - 10) < 1e-8);
  assert.deepEqual(chartMotion(spec, 40, 41.95, 16, true), { mix: 1, bound: 16 });
  assert.deepEqual(chartMotion(spec, 41, 42, 8, true), { mix: 0, bound: 16 });
  assert.deepEqual(chartMotion(spec, 41, 42.1, 8, false), { mix: 1, bound: 8 });
  assert.deepEqual(chartMotion(spec, 29, 30, 12, true), { mix: 1, bound: 12 });
});

test('rolling snapshots keep the request identity after earlier pages expire', () => {
  const run = { events: [[7101, 1, 0, 212, 214, 218, 4, 0, 1, 1]], rows: new Map([[7101, { 8: 'HM' }]]) };
  assert.equal(packetsFor(run)[0].fromPool, '0');
  assert.deepEqual(poolSnapshot(run, 213).M, { active: 0, queue: 1 });
  assert.deepEqual(poolSnapshot(run, 215).M, { active: 1, queue: 0 });
});

test('recent requests follow completion times within a second, including ties and seeks', () => {
  const run = {
    tasks: [
      [3, '', 1, 5.28],
      [4, '', 2, null],
      [1, '', 0, -1],
      [2, '', 1, 5.28],
      [5, '', 2, 5.83],
    ],
  };
  assert.equal(recentPage(run, 5.27).end, 0);
  const { rows, end } = recentPage(run, 5.28);
  assert.equal(end, 2);
  assert.equal(rows[nextRecent(rows, end, undefined, 5.28, 1)][0], 2);
  assert.equal(rows[nextRecent(rows, end, 2, 5.28, 1)][0], 3);
  assert.equal(recentPage(run, 5.82).end, 2);
  assert.equal(recentPage(run, 5.83).end, 3);
  assert.equal(recentPage(run, 3).end, 0);
  assert.deepEqual(
    run.tasks.map((r) => r[0]),
    [3, 4, 1, 2, 5],
  );
});
test('recent list resumes close to live time without repeating the previous page', () => {
  const run = {
    tasks: [
      [10, '', 1, 2],
      [11, '', 1, 6.95],
      [12, '', 1, 7],
      [13, '', 1, 7.2],
    ],
  };
  const { rows, end } = recentPage(run, 7.1);
  assert.equal(rows[nextRecent(rows, end, 10, 7.1, 1)][0], 11);
  assert.equal(rows[nextRecent(rows, end, 11, 7.1, 1)][0], 12);
  assert.equal(rows[nextRecent(rows, end, 10, 9, 1)][0], 12);
});
