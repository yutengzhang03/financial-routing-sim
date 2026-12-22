import { test } from 'node:test';
import assert from 'node:assert/strict';
import { packetsFor, phase, geometry } from '../static/charts.js';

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
