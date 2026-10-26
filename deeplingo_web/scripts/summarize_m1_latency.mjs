// Aggregate actual click-to-render samples from one candidate, language, origin and condition.
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { latencyStats } from "./m1_runtime_helpers.mjs";

export function summarizeReports(reports) {
  if (!reports.length) throw new Error("At least one report is required");
  const first = [], next = [], transitionsPerRun = [];
  const identity = reports[0].candidate;
  const language = reports[0].language;
  const origin = reports[0].web_origin;
  const condition = reports[0].condition;
  // "cold" is the only defined condition: one fresh browser process per run (empty HTTP cache and storage),
  // sign-in and Home loaded in that run before the measured Quick review starts. There is no warm-up pass
  // today, so a "warm" label would be unsupported and is refused rather than relabelled.
  if (condition !== "cold") throw new Error(`Unsupported latency condition: ${String(condition)}`);
  if (!identity || !language || !origin) throw new Error("Missing candidate, language or origin");
  const runs = new Set();
  for (const report of reports) {
    if (report.gate !== "M1" || report.functional !== "passed" || report.cleanup !== "passed")
      throw new Error("Only completed, cleaned M1 runs may qualify latency");
    if (
      report.candidate !== identity ||
      report.language !== language ||
      report.web_origin !== origin ||
      report.condition !== condition
    ) {
      throw new Error("Do not mix candidates, languages, origins or conditions");
    }
    if (!report.run_id || runs.has(report.run_id)) throw new Error("Missing or duplicate run identity");
    runs.add(report.run_id);
    const review = report.observations?.quick_review;
    if (!review?.server_completed || !Array.isArray(review.next_question_ms) || typeof review.first_question_ms !== "number")
      throw new Error("Missing measured review completion");
    first.push(review.first_question_ms);
    next.push(...review.next_question_ms);
    transitionsPerRun.push(review.next_question_ms.length);
  }
  const result = {
    candidate: identity,
    language,
    web_origin: origin,
    condition,
    runs: runs.size,
    // Transitions of one run share a session, a browser and a learner: they are correlated, not independent.
    // The p95 pools them; the independent unit is the run, and first-question samples are one per run.
    next_transitions_per_run_max: Math.max(...transitionsPerRun),
    first: latencyStats(first, 1000),
    next: latencyStats(next, 300),
  };
  return { ...result, qualified: result.first.target_met === true && result.next.target_met === true };
}

export function formatHumanReport(result) {
  const statusStr = (stat) => {
    if (stat.target_met === null) return `INSUFFICIENT_SAMPLES (n=${stat.n}/${stat.required_samples})`;
    return stat.target_met
      ? `PASS (p95: ${stat.p95_ms.toFixed(1)}ms <= ${stat.target_ms}ms)`
      : `FAIL (p95: ${stat.p95_ms.toFixed(1)}ms > ${stat.target_ms}ms)`;
  };
  return [
    `=== M1 Latency Qualification Report ===`,
    `Candidate:   ${result.candidate}`,
    `Language:    ${result.language}`,
    `Web Origin:  ${result.web_origin}`,
    `Condition:   ${result.condition} (fresh browser process per run)`,
    `Total Runs:  ${result.runs}`,
    `----------------------------------------`,
    `First Question (Click-to-DOM, Target <= 1000ms):`,
    `  Samples:   ${result.first.n} (required: ${result.first.required_samples})`,
    `  p95:       ${result.first.p95_ms !== null ? result.first.p95_ms.toFixed(1) + " ms" : "N/A"}`,
    `  Max:       ${result.first.max_ms !== null ? result.first.max_ms.toFixed(1) + " ms" : "N/A"}`,
    `  Status:    ${statusStr(result.first)}`,
    `Next Question Transitions (Click-to-DOM, Target <= 300ms):`,
    `  Note:      transitions of one run share a session; ${result.next.n} samples come from ${result.runs} run(s), not independent`,
    `  Samples:   ${result.next.n} (required: ${result.next.required_samples})`,
    `  p95:       ${result.next.p95_ms !== null ? result.next.p95_ms.toFixed(1) + " ms" : "N/A"}`,
    `  Max:       ${result.next.max_ms !== null ? result.next.max_ms.toFixed(1) + " ms" : "N/A"}`,
    `  Status:    ${statusStr(result.next)}`,
    `----------------------------------------`,
    `OVERALL QUALIFICATION: ${result.qualified ? "QUALIFIED (PASS)" : "NOT QUALIFIED"}`,
    `========================================`,
  ].join("\n");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const args = process.argv.slice(2);
    const jsonOnly = args.includes("--json");
    const filePaths = args.filter((arg) => arg !== "--json");
    const result = summarizeReports(filePaths.map((p) => JSON.parse(readFileSync(p, "utf8"))));
    if (jsonOnly) {
      console.log(JSON.stringify(result, null, 2));
    } else {
      console.log(formatHumanReport(result));
      console.log("\nJSON:");
      console.log(JSON.stringify(result, null, 2));
    }
    process.exitCode = result.qualified ? 0 : 1;
  } catch (err) {
    console.error("Invalid or incompatible M1 reports:", err?.message ?? err);
    process.exitCode = 2;
  }
}
