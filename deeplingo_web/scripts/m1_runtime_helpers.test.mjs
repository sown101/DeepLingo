import assert from "node:assert/strict";
import test from "node:test";
import { latencyStats } from "./m1_runtime_helpers.mjs";

test("missing/short samples never claim the latency gate passed", () => {
  assert.equal(latencyStats([], 300).target_met, null);
  assert.equal(latencyStats([20, 30], 300).p95_ms, null);
});
test("p95 uses whole measured click-to-render durations", () => {
  assert.equal(latencyStats(Array(20).fill(299), 300).target_met, true);
  assert.equal(latencyStats([...Array(18).fill(20), 400, 500], 300).target_met, false);
});
test("invalid samples cannot disappear from a report", () => {
  for (const bad of [NaN, Infinity, -1]) assert.throws(() => latencyStats([bad], 300));
});
