"""Disposable Quick review setup/readback for the web smoke. No AI or learner-state seeding.

Nothing runs on import. CLI writes require --allow-dev-write and the existing development
project guard. Credentials stay in an OS-temp state file; evidence contains identifiers only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import secrets
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import httpx

from app.modules.content.application.knowledge_resolution import normalize_concept_text, normalize_sense_key
from app.modules.content.application.word_lookup import is_unspaced, real_senses
from app.modules.content.domain.knowledge import DictionaryEntry
from app.modules.learning.domain.quick_review import build_quick_review_question, pick_meaning_distractors


def atomic_json_new(path: Path, value: dict) -> None:
    """Publish a complete new file exclusively. Existing evidence is never replaced."""
    raw = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)  # atomic publication, EEXIST even under concurrent creation
        if os.name != "nt":
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


ROOT = Path(__file__).resolve().parents[2]
MARKER = "M1_QUICK_REVIEW_SMOKE"


def atomic_new(path: Path, value: dict) -> None:
    """Reuse the existing write-once/fsync evidence publisher."""
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json_new(path, value)


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def validate_content(concept: dict, entry: dict, links: list, translations: list, *, language: str, support: str,
                     pool_translations: list | None = None) -> dict:
    """Require the exact pre-existing dictionary identity the normal save API will resolve.

    Using the dictionary save API otherwise creates shared content. No repair is attempted.
    The production builder also checks that this word can yield a question from stored data.
    """
    metadata = concept.get("metadata") or {}
    sense_id = metadata.get("dictionary_sense_id")
    offered = real_senses(DictionaryEntry.model_validate(entry))
    sense = next((s for s in offered if s["sense_id"] == sense_id), None)
    if (concept.get("language_code") != language or entry.get("language_code") != language or not sense
            or metadata.get("dictionary_entry_id") != entry["id"]
            or concept.get("normalized_text") != normalize_concept_text(entry["headword"], language_code=language)
            or concept.get("sense_key") != normalize_sense_key(sense["text"])
            or concept.get("type") != ("expression" if not is_unspaced(language) and " " in entry["headword"].strip() else "vocabulary")
            or not any(r["dictionary_entry_id"] == entry["id"] and r.get("relation_type") == "supports" for r in links)):
        raise ValueError("missing_exact_existing_dictionary_concept_or_support_link")
    if support == "en":
        # For this smoke require a persisted translation as well: this keeps its pool and
        # answer on the same production support-meaning path, with no dictionary sampling.
        raise ValueError("smoke_recipe_requires_stored_non_english_support_meanings")
    meaning = next((r for r in translations if r["dictionary_entry_id"] == entry["id"]
                    and r["sense_id"] == sense_id and r["support_language_code"] == support), None)
    if not meaning:
        raise ValueError("missing_stored_support_translation_for_exact_dictionary_sense")
    pool = [(r["headword"], r["meaning"], r.get("part_of_speech")) for r in (pool_translations if pool_translations is not None else translations)
            if r["language_code"] == language and r["support_language_code"] == support]
    # The user id is not yet created. The server builder is checked again after saving.
    distractors = pick_meaning_distractors(correct=meaning["meaning"], headword=concept["normalized_text"],
        pool=pool, order_seed="smoke-preflight:" + concept["id"], part_of_speech=meaning.get("part_of_speech"))
    build_quick_review_question(concept_id=UUID(concept["id"]), language_code=language,
        sentence=None, target_form=concept["canonical_text"], correct_meaning=meaning["meaning"],
        distractors=distractors, example_source_kind=None, seed=0)
    return {"concept_id": concept["id"], "entry_id": entry["id"], "sense_id": sense_id,
            "language": language, "support": support, "shared_sha256": digest([concept, entry, links]),
            "builder": "production", "semantic_quality": "not_evaluated"}


class Store:
    def __init__(self, client, supabase_url: str, key: str):
        self.client, self.url = client, supabase_url.rstrip("/")
        self.headers = {"apikey": key, "Authorization": "Bearer " + key}

    def auth(self, method: str, path: str, body=None):
        response = self.client.request(method, self.url + "/auth/v1/" + path, headers=self.headers, json=body)
        if response.status_code >= 400:
            raise RuntimeError(f"auth_http_{response.status_code}")
        return response.json() if response.content else {}

    def rows(self, table: str, filters: dict, select="*", limit=1000, allow_limit=False):
        response = self.client.get(self.url + "/rest/v1/" + table,
            headers={**self.headers, "Accept-Profile": "v3"},
            params={"select": select, "limit": limit, **filters})
        response.raise_for_status()
        result = response.json()
        if len(result) >= limit and not allow_limit:
            raise RuntimeError("readback_truncated:" + table)
        return result


def content_preflight(store: Store, recipe: dict) -> dict:
    if not recipe.get("concept_id"):
        candidates = store.rows("concepts", {"language_code": "eq." + recipe["language"],
            "metadata->>dictionary_entry_id": "not.is.null", "metadata->>dictionary_sense_id": "not.is.null",
            "order": "id.asc"}, limit=201)
        failures = []
        for candidate in candidates:
            try:
                return content_preflight(store, {**recipe, "concept_id": candidate["id"]})
            except ValueError as exc:
                failures.append({"concept_id": candidate["id"], "reason": str(exc)})
        raise ValueError("no_reusable_dictionary_concept_for_smoke:" + json.dumps({
            "language": recipe["language"], "support": recipe["support"],
            "candidates_with_dictionary_binding": len(candidates), "rejected": failures}))
    cid = str(UUID(recipe["concept_id"]))
    concepts = store.rows("concepts", {"id": "eq." + cid})
    if len(concepts) != 1:
        raise ValueError("missing_existing_concept:" + cid)
    concept = concepts[0]
    eid = (concept.get("metadata") or {}).get("dictionary_entry_id")
    if not eid:
        raise ValueError("missing_dictionary_binding_on_existing_concept:" + cid)
    entries = store.rows("dictionary_entries", {"id": "eq." + str(UUID(eid))})
    if len(entries) != 1:
        raise ValueError("missing_dictionary_entry:" + eid)
    links = store.rows("concept_dictionary_links", {"concept_id": "eq." + cid})
    # Same bound/pool ordering as the production support-language sampler.
    translations = store.rows("dictionary_sense_translations", {"language_code": "eq." + recipe["language"],
        "support_language_code": "eq." + recipe["support"], "order": "created_at.desc"}, limit=200, allow_limit=True)
    own = store.rows("dictionary_sense_translations", {"dictionary_entry_id": "eq." + eid,
        "support_language_code": "eq." + recipe["support"]})
    return validate_content(concept, entries[0], links, own, pool_translations=translations,
                            language=recipe["language"], support=recipe["support"])


def api(client, base, token, method, path, body=None):
    response = client.request(method, base.rstrip("/") + path,
        headers={"Authorization": "Bearer " + token}, json=body)
    if response.status_code >= 400:
        raise RuntimeError(f"learner_api_http_{response.status_code}")
    return response.json()


def setup(store, client, base: str, run_dir: Path, recipe: dict, run_id: str) -> dict:
    UUID(run_id)
    prepared = content_preflight(store, recipe)  # no Auth mutation until data checks pass
    atomic_new(run_dir / "content-preflight.json", prepared)
    created = create_disposable(store, run_dir, run_id)
    uid, state_path = created["user_id"], Path(created["state_path"])
    state = json.loads(state_path.read_text())
    token = store.auth("POST", "token?grant_type=password", {"email": state["email"], "password": state["password"]})["access_token"]
    api(client, base, token, "POST", "/learner/me/initialize", {"language_codes": [recipe["language"]], "create_profile": True})
    api(client, base, token, "PUT", "/learner/me/language-profile",
        {"learning_language": recipe["language"], "support_language": recipe["support"]})
    saved = api(client, base, token, "POST", "/learner/me/words", {"source": "dictionary",
        "language_code": recipe["language"], "entry_id": prepared["entry_id"], "sense_id": prepared["sense_id"]})
    if saved.get("concept_id") != prepared["concept_id"]:
        raise RuntimeError("dictionary_save_resolved_unexpected_concept")
    # This branch upserts an already existing supports link. Check the entire selected
    # Concept, dictionary entry and its links; never delete/repair shared content.
    if content_preflight(store, {**recipe, "concept_id": prepared["concept_id"]})["shared_sha256"] != prepared["shared_sha256"]:
        raise RuntimeError("shared_content_changed_after_save")
    preview = api(client, base, token, "GET", "/learner/me/quick-review")
    atomic_new(run_dir / "setup-result.json", {"run_id": run_id, "user_id": uid,
        "concept_id": prepared["concept_id"], "preview": preview, "shared_unchanged": True})
    if preview.get("new_count", 0) < 1:
        raise RuntimeError("saved_word_not_eligible_for_production_quick_review")
    baseline = readback(store, uid)
    if any(baseline[table] for table in ("review_states", "attempts", "learning_sessions", "learner_videos")):
        raise RuntimeError("disposable_learner_has_unexpected_preexisting_learning_state")
    atomic_new(run_dir / "learner-baseline.json", {"run_id": run_id, "user_id": uid})
    return {"state_path": str(state_path), "user_id": uid}


def create_disposable(store, run_dir: Path, run_id: str, *, full: bool = False) -> dict:
    """Shared write-ahead Auth setup; full M1 onboarding stays in the learner UI."""
    UUID(run_id)
    email, password = f"devqr{run_id.replace('-', '')}@example.invalid", secrets.token_hex(24)
    prefix = "deeplingo-web-e2e" if full else "deeplingo-qr"
    state_path = Path(tempfile.gettempdir()) / f"{prefix}-{run_id}.json"
    # Persist the identity/email before the create send. Unknown creates must be reconciled,
    # never automatically repeated. Recovery uses that exact email and run marker.
    state = {"run": "WEB_PRODUCT_V1_E2E" if full else MARKER, "run_id": run_id, "email": email, "password": password,
             "supabase_url": store.url, "user_id": None, "setup_run_dir": str(run_dir.resolve())}
    atomic_new(state_path, state)
    atomic_new(run_dir / "setup-intent.json", {"run_id": run_id, "state_path": str(state_path), "status": "unknown"})
    user = store.auth("POST", "admin/users", {"email": email, "password": password, "email_confirm": True,
        "user_metadata": {"display_name": "DEV_E2E_WEB_" + run_id if full else MARKER, "smoke_run_id": run_id}})
    uid = str(UUID(user["id"]))
    # A separate write-once receipt means a failed write leaves the original intent recoverable.
    atomic_new(run_dir / "learner.json", {"run_id": run_id, "user_id": uid, "state_path": str(state_path)})
    if full:
        ready = state_path.with_name(f"{prefix}-{run_id}-ready.json")
        atomic_new(ready, {**state, "user_id": uid, "intent_state_path": str(state_path)})
        state_path = ready
    return {"state_path": str(state_path), "user_id": uid}


OWNED = ("review_states", "attempts", "learning_sessions",
    "saved_concepts", "learner_videos", "user_language_preferences",
    "learner_practice_events", "learner_video_workspaces", "learner_region_preparation_requests",
    "learner_companion_memory", "learner_companion_settings", "learner_looked_up_concepts", "learner_quick_review_skips",
    "companion_plans", "companion_proposals")


def readback(store, uid: str, prior: dict | None = None) -> dict:
    rows = {t: store.rows(t, {"user_id": "eq." + uid}) for t in OWNED}
    rows["profiles"] = store.rows("profiles", {"id": "eq." + uid})
    # Indirect ownership remains queryable even after its parent was deleted.
    parents = prior or rows
    for table, parent, field in (("session_activities", "learning_sessions", "session_id"),
                                 ("review_events", "review_states", "review_state_id")):
        ids = [str(UUID(r["id"])) for r in parents[parent]]
        rows[table] = store.rows(table, {field: "in.(" + ",".join(ids) + ")"}) if ids else []
    return rows


def safe_readback(rows: dict) -> dict:
    """Do not export answer payloads, learner responses or memory text."""
    allowed = {"id", "user_id", "attempt_id", "session_id", "session_activity_id", "activity_id", "review_state_id",
               "concept_id", "version", "status", "review_mode", "submission_id", "outcome", "score", "graded_at", "effects"}
    return {table: [{k: v for k, v in row.items() if k in allowed} for row in values]
            for table, values in rows.items()}


def review_state_confirmed(rows: dict, expected_concept_id: str) -> bool:
    """One saved word on a fresh learner must get its first recognition schedule once."""
    states = rows["review_states"]
    return (len(states) == 1 and states[0].get("concept_id") == expected_concept_id
            and states[0].get("review_mode") == "concept_to_meaning" and states[0].get("version") == 1)


def resolve_user(store, state: dict, run_dir: Path) -> str | None:
    receipt = run_dir / "learner.json"
    if receipt.exists():
        uid = str(UUID(json.loads(receipt.read_text())["user_id"]))
        response = store.client.get(store.url + "/auth/v1/admin/users/" + uid, headers=store.headers)
        if response.status_code == 404:
            return uid  # reconcile an earlier delete; still read back every owned table
        response.raise_for_status()
        user = response.json()
        if user.get("email") != state["email"] or user.get("user_metadata", {}).get("smoke_run_id") != state["run_id"]:
            raise RuntimeError("cleanup_identity_mismatch")
        return uid
    # Unknown create outcome: explicit cleanup can reconcile by the durable email/marker.
    for page in range(1, 101):
        data = store.auth("GET", f"admin/users?page={page}&per_page=100")
        users = data.get("users", [])
        for user in users:
            if user.get("email") == state["email"]:
                if user.get("user_metadata", {}).get("smoke_run_id") != state["run_id"]:
                    raise RuntimeError("cleanup_identity_mismatch")
                return str(UUID(user["id"]))
        if len(users) < 100:
            return None
    raise RuntimeError("auth_reconciliation_truncated")


def cleanup(store, state_path: Path, run_dir: Path, remove_rows) -> dict:
    state = json.loads(state_path.read_text())
    if (state_path.resolve().parent != Path(tempfile.gettempdir()).resolve()
            or state_path.name != f"deeplingo-qr-{state['run_id']}.json" or state["run"] != MARKER
            or state["supabase_url"] != store.url):
        raise RuntimeError("cleanup_state_or_target_mismatch")
    uid = resolve_user(store, state, run_dir)
    return cleanup_owned(store, uid, state_path, run_dir, state["run_id"], remove_rows)


def cleanup_owned(store, uid, state_path, run_dir, run_id, remove_rows) -> dict:
    attempt_dir = run_dir / ("cleanup-" + secrets.token_hex(12))
    before = readback(store, uid) if uid else {}
    atomic_new(attempt_dir / "before-cleanup.json", {"run_id": run_id, "user_id": uid,
        "rows": safe_readback(before), "captured_at": datetime.now(UTC).isoformat()})
    # Keep an explicit auth receipt even if the process stops before the report.
    if uid:
        remove_rows(uid)
        response = store.client.delete(store.url + "/auth/v1/admin/users/" + uid, headers=store.headers)
        if response.status_code not in {200, 204, 404}:
            raise RuntimeError("cleanup_auth_delete_failed")
        after = readback(store, uid, before)
        # GET after DELETE must be 404; do not convert a network error into absence.
        response = store.client.get(store.url + "/auth/v1/admin/users/" + uid, headers=store.headers)
        auth_absent = response.status_code == 404
        clean = auth_absent and not any(after.values())
    else:
        after, clean, auth_absent = {}, True, True
    report = {"run_id": run_id, "user_id": uid, "status": "passed" if clean else "failed",
              "remaining": {t: len(r) for t, r in after.items()}, "auth_absent": auth_absent}
    atomic_new(attempt_dir / "cleanup-result.json", report)
    if clean:
        state_path.unlink()
    return report


def cleanup_web(store, state_path: Path, run_dir: Path, run_id: str, remove_rows) -> dict:
    """Readback wrapper for the existing full-harness disposable-learner helper.

    Both write-ahead setup-web and legacy state are checked against Auth before
    reusing the existing scoped cleanup implementation.
    """
    UUID(run_id)
    if (state_path.resolve().parent != Path(tempfile.gettempdir()).resolve()
            or not state_path.name.startswith("deeplingo-web-e2e-")):
        raise RuntimeError("cleanup_web_state_location_mismatch")
    state = json.loads(state_path.read_text())
    if state.get("run") != "WEB_PRODUCT_V1_E2E":
        raise RuntimeError("cleanup_web_marker_mismatch")
    if state.get("supabase_url") and state["supabase_url"] != store.url:
        raise RuntimeError("cleanup_web_target_mismatch")
    if state.get("user_id") is None and state.get("setup_run_dir"):
        uid = resolve_user(store, state, Path(state["setup_run_dir"]))
        result = cleanup_owned(store, uid, state_path, run_dir, run_id, remove_rows)
        if result["status"] == "passed":
            remove_full_credentials(state)
        return result
    uid = str(UUID(state["user_id"]))
    response = store.client.get(store.url + "/auth/v1/admin/users/" + uid, headers=store.headers)
    if response.status_code != 404:
        response.raise_for_status()
        user = response.json()
        if (user.get("email") != state["email"]
                or not user.get("user_metadata", {}).get("display_name", "").startswith("DEV_E2E_WEB_")):
            raise RuntimeError("cleanup_web_auth_identity_mismatch")
    result = cleanup_owned(store, uid, state_path, run_dir, run_id, remove_rows)
    if result["status"] == "passed" and state.get("run_id"):
        remove_full_credentials(state)
    return result


def remove_full_credentials(state: dict) -> None:
    run_id = str(UUID(state["run_id"]))
    for suffix in ("", "-ready"):
        path = Path(tempfile.gettempdir()) / f"deeplingo-web-e2e-{run_id}{suffix}.json"
        if path.exists():
            saved = json.loads(path.read_text())
            if saved.get("run_id") != run_id or saved.get("run") != "WEB_PRODUCT_V1_E2E":
                raise RuntimeError("cleanup_web_credentials_identity_mismatch")
            path.unlink()


def existing_learner_helper():
    spec = importlib.util.spec_from_file_location("web_e2e_learner", ROOT.parent / "deeplingo_web/scripts/e2e_learner.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "preflight", "setup", "setup-web", "collect", "cleanup", "cleanup-web"])
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--allow-dev-write", action="store_true")
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    helper = existing_learner_helper()
    helper._guard()  # exact existing environment/project guard; not a budget guard
    if args.action in {"setup", "setup-web", "cleanup", "cleanup-web"} and not args.allow_dev_write:
        parser.error("mutating actions require --allow-dev-write and environment authorization")
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        store = Store(client, helper.settings.SUPABASE_URL, helper.settings.SUPABASE_SERVICE_ROLE_KEY)
        if store.url != config["supabase_url"].rstrip("/"):
            raise RuntimeError("configured_supabase_target_mismatch")
        if args.action == "check":
            result = {"status": "guard_passed", "run_id": config["run_id"]}
        elif args.action == "preflight":
            result = content_preflight(store, config["recipe"])
        elif args.action == "setup":
            result = setup(store, client, config["api_base"], args.run_dir, config["recipe"], config["run_id"])
        elif args.action == "setup-web":
            result = create_disposable(store, args.run_dir, config["run_id"], full=True)
        elif args.action == "collect":
            identity = json.loads((args.run_dir / "learner.json").read_text())
            rows = readback(store, identity["user_id"])
            baseline = json.loads((args.run_dir / "learner-baseline.json").read_text())
            setup_receipt = json.loads((args.run_dir / "setup-result.json").read_text())
            result = {"run_id": config["run_id"], "user_id": identity["user_id"],
                      "rows": safe_readback(rows),
                      "first_recognition_state_confirmed": review_state_confirmed(rows, setup_receipt["concept_id"])}
            atomic_new(args.run_dir / "server-readback.json", result)
            if not result["first_recognition_state_confirmed"]:
                raise RuntimeError("first_recognition_state_not_confirmed")
        elif args.action == "cleanup-web":
            state_path = config.get("state_path") or json.loads((args.run_dir / "setup-intent.json").read_text())["state_path"]
            result = cleanup_web(store, Path(state_path), args.run_dir,
                                 config["run_id"], helper._remove_learner_rows)
        else:
            intent = json.loads((args.run_dir / "setup-intent.json").read_text())
            result = cleanup(store, Path(intent["state_path"]), args.run_dir, helper._remove_learner_rows)
    print(json.dumps(result))
    return 1 if result.get("status") == "failed" else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Safe diagnosis only. Keep raw HTTP errors and secrets out of process output.
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print(json.dumps({"status": "failed", "reason": reason}))
        raise SystemExit(1) from None
