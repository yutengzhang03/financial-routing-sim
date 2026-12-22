import { test } from 'node:test';
import assert from 'node:assert/strict';
import { packetsFor, phase, geometry, plot, liveWindow } from '../static/charts.js';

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
  } finally {
    if (oldWindow === undefined) delete globalThis.window;
    else globalThis.window = oldWindow;
  }
});
