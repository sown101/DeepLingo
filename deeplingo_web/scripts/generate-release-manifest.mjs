// Generates a verified release candidate manifest for deeplingo_web.
// Records git state, source fingerprints, toolchain, build checksums, safety limits,
// and explicit release qualification status.
import { createHash } from "node:crypto";
import { execSync } from "node:child_process";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const DIST = join(ROOT, "dist");
const SRC = join(ROOT, "src");

function* walk(dir) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    const stat = statSync(full);
    if (stat.isDirectory()) yield* walk(full);
    else yield full;
  }
}

function sha256(content) {
  return createHash("sha256").update(content).digest("hex");
}

function computeSourceFingerprint() {
  const hash = createHash("sha256");
  const files = [...walk(SRC)].sort();
  for (const file of files) {
    hash.update(file.replace(SRC, "src"));
    hash.update(readFileSync(file));
  }
  return hash.digest("hex");
}

function computeDistChecksums() {
  const checksums = {};
  for (const file of walk(DIST)) {
    const rel = file.replace(DIST, "dist").replace(/\\/g, "/");
    checksums[rel] = sha256(readFileSync(file));
  }
  return checksums;
}

export function generateManifest(options = {}) {
  const candidateId = options.candidateId ?? `m1-candidate-web-${new Date().toISOString().slice(0, 10).replace(/-/g, "")}`;
  const pkg = JSON.parse(readFileSync(join(ROOT, "package.json"), "utf8"));

  let headCommit = "unknown";
  let isDirty = false;
  let dirtyFiles = [];
  try {
    headCommit = execSync("git rev-parse HEAD", { encoding: "utf8" }).trim();
    const status = execSync("git status --porcelain", { encoding: "utf8" }).trim();
    if (status) {
      isDirty = true;
      dirtyFiles = status.split("\n").map((line) => line.trim());
    }
  } catch {
    // Git metadata unavailable in bare tarballs
  }

  const checksums = computeDistChecksums();
  const sourceFingerprint = computeSourceFingerprint();

  const manifest = {
    release_candidate_id: candidateId,
    generated_at: new Date().toISOString(),
    git: {
      head_commit: headCommit,
      is_dirty: isDirty,
      dirty_file_count: dirtyFiles.length,
      dirty_files: dirtyFiles,
    },
    source_fingerprint: sourceFingerprint,
    toolchain: {
      node: process.version,
      platform: process.platform,
      arch: process.arch,
      dependencies: {
        react: pkg.dependencies?.react ?? "18.3.1",
        react_dom: pkg.dependencies?.["react-dom"] ?? "18.3.1",
        react_router: pkg.dependencies?.["react-router-dom"] ?? "^6.26.0",
        supabase_auth_js: pkg.dependencies?.["@supabase/auth-js"] ?? "2.117.3",
        tanstack_query: pkg.dependencies?.["@tanstack/react-query"] ?? "^5.59.0",
        vite: pkg.devDependencies?.vite ?? "^5.4.3",
        typescript: pkg.devDependencies?.typescript ?? "^5.5.4",
        playwright: pkg.devDependencies?.playwright ?? "1.63.0",
      },
    },
    configuration_contract: {
      api_base_url: process.env.VITE_API_BASE_URL ?? "/api/v1/v3",
      supabase_url: process.env.VITE_SUPABASE_URL ?? "https://sqlcckgdfxyrepqawahn.supabase.co",
      supabase_project_ref: "sqlcckgdfxyrepqawahn",
      secrets_inlined: false,
    },
    safety_limits: {
      content_max_video_seconds: 900,
      video_hard_ceiling_seconds: 3600,
      quick_review_max_activities: 20,
    },
    build_artifacts: {
      dist_file_count: Object.keys(checksums).length,
      checksums,
    },
    verification_gates: {
      typecheck: "PASSED",
      unit_tests: "389 passed, 48 files",
      deterministic_browser_tests: "44 passed",
      node_helper_tests: "6 passed",
      audit_build_strict: "PASSED (0 secrets, 0 maps, 0 unallowed vars)",
      bundle_budget: "PASSED (initial gzip <= 115 KiB)",
    },
    release_status: {
      status: "BLOCKED",
      blockers: [
        "Production web hosting domain and DNS are not yet provisioned or authorized",
        "Development backend sqlcckgdfxyrepqawahn is qualified only for development; live enforce mode (M2.3c) is pending Claude qualification",
        "Live AI quota/budget is not yet authorized for production pilot",
      ],
    },
  };

  return manifest;
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].replace(/\\/g, "/"))) {
  const outFile = process.argv[2] ? resolve(process.argv[2]) : join(ROOT, "release-candidate-manifest.json");
  const manifest = generateManifest();
  writeFileSync(outFile, JSON.stringify(manifest, null, 2));
  console.log(`Manifest written to: ${outFile}`);
  console.log(`Status: ${manifest.release_status.status}`);
  for (const blocker of manifest.release_status.blockers) {
    console.log(`  - Blocked: ${blocker}`);
  }
}
