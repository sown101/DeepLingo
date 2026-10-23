// Runtime and write-once evidence shared by the full M1 harness and the narrow smoke.
import { createHash, randomUUID } from "node:crypto";
import { closeSync, fsyncSync, linkSync, mkdirSync, openSync, readFileSync, readdirSync, unlinkSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { BUILD_INPUTS, fingerprint, distFingerprint } from "./release_lib.mjs";
const WEB = fileURLToPath(new URL("..", import.meta.url));
const sha = (b) => createHash("sha256").update(b).digest("hex");
// Write once, file-fsync, atomic publication. Hard links fail closed on unsupported filesystems.
// This is process-interruption evidence; it is not a Windows power-loss durability claim.
export function receipt(file, value) {
  mkdirSync(dirname(file), { recursive: true });
  const temp = file + "." + randomUUID() + ".tmp";
  const fd = openSync(temp, "wx", 0o600);
  try {
    writeFileSync(fd, JSON.stringify(value, null, 2) + "\n");
    fsyncSync(fd);
  } finally { closeSync(fd); }
  try { linkSync(temp, file); } finally { unlinkSync(temp); }
}

function files(root, prefix = "") {
  return readdirSync(root, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? files(join(root, e.name), prefix + e.name + "/") : [prefix + e.name]);
}

// An operator captures docker inspect from the deployed API host. This is an attributed
// runtime receipt, not local Git metadata and not proof of budget enforcement. The HTTP
// origin-to-container binding remains an explicit operator attestation.
export function backendRuntimeIdentity(config) {
  if (!config.backend_runtime_inspect || !config.backend_observed_at)
    throw new Error("deployed_backend_runtime_inspect_and_observation_time_required");
  const age = Date.now() - Date.parse(config.backend_observed_at);
  if (!Number.isFinite(age) || age < -300000 || age > 86400000) throw new Error("backend_runtime_receipt_stale");
  const raw = readFileSync(config.backend_runtime_inspect);
  const parsed = JSON.parse(raw.toString("utf8"));
  const container = Array.isArray(parsed) && parsed.length === 1 ? parsed[0] : null;
  if (!container || !/^sha256:[a-f0-9]{64}$/.test(container.Image ?? "") ||
      !/^[a-f0-9]{64}$/.test(container.Id ?? "")) throw new Error("invalid_container_identity");
  const env = Object.fromEntries((container.Config?.Env ?? []).map((v) => {
    const i = v.indexOf("="); return [v.slice(0, i), v.slice(i + 1)];
  }));
  if (env.ENVIRONMENT !== "development" || env.SUPABASE_URL?.replace(/\/$/, "") !== config.supabase_url.replace(/\/$/, ""))
    throw new Error("deployed_container_environment_or_project_mismatch");
  return { image_digest: container.Image, container_id: container.Id,
    revision: container.Config?.Labels?.["org.opencontainers.image.revision"] ?? "unknown",
    observed_at: config.backend_observed_at, inspect_sha256: sha(raw),
    receipt_source: "operator-captured deployed container inspect; raw secret-bearing file stays private",
    route_binding: "operator attests this container serves " + new URL(config.api_base).origin };
}

export async function captureRuntime(config, { fetcher = fetch, root = WEB } = {}) {
  const backend = backendRuntimeIdentity(config);
  const record = JSON.parse(readFileSync(join(root, "release/build-record.json"), "utf8"));
  if (fingerprint(root, BUILD_INPUTS).sha256 !== record.build_inputs.sha256 ||
      distFingerprint(root)?.sha256 !== record.dist.sha256)
    throw new Error("local_candidate_or_dist_stale");
  if (record.config.values.VITE_API_BASE_URL.replace(/\/$/, "") !== config.api_base.replace(/\/$/, "") ||
      record.config.values.VITE_SUPABASE_URL.replace(/\/$/, "") !== config.supabase_url.replace(/\/$/, ""))
    throw new Error("built_target_configuration_mismatch");
  const get = async (url) => {
    const r = await fetcher(url, { redirect: "error", signal: AbortSignal.timeout(15000) });
    if (!r.ok) throw new Error("runtime_identity_http_" + r.status);
    return { bytes: Buffer.from(await r.arrayBuffer()), headers: r.headers };
  };
  const served = [];
  for (const name of files(join(root, "dist"))) {
    const actual = await get(new URL(name, config.web_origin + "/"));
    const expected = readFileSync(join(root, "dist", name));
    if (sha(actual.bytes) !== sha(expected)) throw new Error("served_web_artifact_mismatch:" + name);
    served.push({ file: name, sha256: sha(actual.bytes) });
  }
  const api = new URL(config.api_base);
  const health = await get(new URL("/health", api.origin));
  const healthBody = JSON.parse(health.bytes.toString("utf8"));
  if (healthBody.environment !== "development" || healthBody.status !== "healthy")
    throw new Error("actual_backend_is_not_healthy_development");
  const schema = await get(new URL("/openapi.json", api.origin));
  return {
    observed_at: new Date().toISOString(), web_origin: config.web_origin, api_base: config.api_base,
    supabase_url: config.supabase_url, web: { candidate: "web-" + record.build_inputs.sha256.slice(0, 12),
      dist_sha256: record.dist.sha256, served_files: served, revision: "unknown",
      identity_basis: "every served artifact matched local dist bytes; no local HEAD substitution" },
    backend: { ...backend, health_sha256: sha(health.bytes),
      openapi_sha256: sha(schema.bytes), server_header: health.headers.get("server"),
      identity_basis: "observed HTTP artifacts plus attributed deployed container receipt; no local HEAD substitution" },
  };
}
