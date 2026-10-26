import assert from "node:assert/strict";
import test from "node:test";
import { formatHumanReport, summarizeReports } from "./summarize_m1_latency.mjs";

const report = (id, overrides = {}) => ({
  gate: "M1",
  functional: "passed",
  cleanup: "passed",
  candidate: "candidate-1",
  language: "en",
  web_origin: "http://localhost:5173",
  condition: "cold",
  run_id: id,
  observations: {
    quick_review: {
      server_completed: true,
      first_question_ms: 900,
      next_question_ms: [250],
    },
  },
  ...overrides,
});

test("requires enough distinct runs and measured transitions", () => {
  const single = summarizeReports([report("1")]);
  assert.equal(single.qualified, false);
  assert.equal(single.first.p95_ms, null);
  assert.equal(single.next.p95_ms, null);

  const twenty = summarizeReports(Array.from({ length: 20 }, (_, i) => report(String(i))));
  assert.equal(twenty.qualified, true);
  assert.equal(twenty.runs, 20);
  assert.equal(twenty.first.target_met, true);
  assert.equal(twenty.next.target_met, true);
});

test("cannot qualify duplicate, failed, mixed or missing reports", () => {
  // Duplicate run_id
  assert.throws(() => summarizeReports([report("1"), report("1")]));

  // Field mismatches
  for (const field of ["candidate", "language", "web_origin", "condition", "functional", "cleanup"]) {
    assert.throws(() => summarizeReports([report("1"), report("2", { [field]: "other" })]));
  }

  // Missing first_question_ms or invalid
  const missing = report("1");
  delete missing.observations.quick_review.first_question_ms;
  assert.throws(() => summarizeReports([missing]));

  const notNumber = report("1", {
    observations: { quick_review: { server_completed: true, first_question_ms: "fast", next_question_ms: [200] } },
  });
  assert.throws(() => summarizeReports([notNumber]));
});

test("formatHumanReport generates readable summary with accurate targets and metrics", () => {
  const twenty = summarizeReports(Array.from({ length: 20 }, (_, i) => report(String(i))));
  const text = formatHumanReport(twenty);
  assert.match(text, /M1 Latency Qualification Report/);
  assert.match(text, /Candidate:\s+candidate-1/);
  assert.match(text, /Condition:\s+cold/);
  assert.match(text, /Target <= 1000ms/);
  assert.match(text, /Target <= 300ms/);
  assert.match(text, /OVERALL QUALIFICATION: QUALIFIED \(PASS\)/);

  const insufficient = summarizeReports([report("1")]);
  const textInsufficient = formatHumanReport(insufficient);
  assert.match(textInsufficient, /INSUFFICIENT_SAMPLES \(n=1\/20\)/);
  assert.match(textInsufficient, /OVERALL QUALIFICATION: NOT QUALIFIED/);
});

test("refuses unsupported or missing condition labels instead of relabelling", () => {
  for (const condition of ["warm", "unspecified", undefined]) {
    const r = report("1", { condition });
    if (condition === undefined) delete r.condition;
    assert.throws(() => summarizeReports([r]), /Unsupported latency condition/);
  }
});

test("report states that transitions of one run are not independent samples", () => {
  const text = formatHumanReport(summarizeReports([report("1")]));
  assert.match(text, /not independent/);
  assert.match(text, /fresh browser process per run/);
});
