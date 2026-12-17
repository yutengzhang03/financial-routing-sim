import assert from "node:assert/strict";
import { test } from "node:test";
import { geometry, phase, traceSources, FORWARD_SECONDS } from "../static/return-flow.js";

test("follow the last pool of this task, including its retry", () => {
  const calls = [
    { task: 1, pool: "L", arrival: 0, source: 0 },
    { task: 2, pool: "H", arrival: 1, source: 0 },
    { task: 1, pool: "M", arrival: 2, source: 2 },
    { task: 2, pool: "H", arrival: 3, source: 1 },
    { task: 1, pool: "H", arrival: 5, source: 3 },
  ];
  traceSources(calls);
  assert.deepEqual(calls.map(c => c.fromPool), [undefined, undefined, "L", "H", "M"]);
  for (const c of calls.slice(2)) {
    assert.equal(phase(c, c.arrival - 1.7, true).returning, true);
    assert.equal(phase(c, c.arrival - 0.2, true).returning, false);
    assert.equal(phase(c, c.arrival, true), null);
    assert.equal(phase(c, c.arrival - 1.7, false), null);
  }
  assert.equal(phase(calls[1], 1 - FORWARD_SECONDS, true).returning, false);
});

test("short follow-ups cannot show a return before their predecessor", () => {
  const calls = [{task: 1, pool: "H", source: 0, arrival: 1},
                 {task: 1, pool: "H", source: 1, arrival: 1.1}];
  traceSources(calls);
  assert.equal(phase(calls[1], .999, true), null);
  assert.equal(phase(calls[1], 1.02, true).returning, true);
  assert.equal(phase(calls[1], 1.09, true).returning, false);
});

test("only enabled pools have return paths, all terminate before their label", () => {
  for (const small of [true, false]) {
    const w = small ? 340 : 1080, h = small ? 185 : 308;
    const origins = [1,2,3,4].map(i => [small ? 87 : 120, i*h/5]);
    const outlets = {H: [w-48, 50], L: [w-48, h-75]};
    const layout = geometry(w, h, small, outlets, origins);
    assert.equal(layout.tracks.M, undefined);
    for (const key of Object.keys(outlets)) {
      assert.equal(layout.tracks[key][0], undefined);
      for (let i = 1; i < 4; i++) {
        const path = layout.tracks[key][i];
        assert.deepEqual(path.sample(0), outlets[key]);
        assert.deepEqual(path.sample(path.length), [layout.end, origins[i][1]]);
        assert.ok(path.points.every(({x,y}) => x >= 0 && x <= w && y >= 0 && y <= h));
      }
    }
  }
});
