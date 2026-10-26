"""Offline failure and ownership checks for disposable smoke preparation. No network."""
import copy
import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from scripts.learning import quick_review_smoke as smoke


def content(language="en"):
    cid, eid = str(uuid4()), str(uuid4())
    text = "sleep" if language == "en" else "睡觉"
    concept = {"id": cid, "type": "vocabulary", "language_code": language,
        "normalized_text": text, "canonical_text": text, "sense_key": "to rest",
        "metadata": {"dictionary_entry_id": eid, "dictionary_sense_id": "s1"}}
    entry = {"id": eid, "language_code": language, "headword": text, "normalized_headword": text,
             "definitions": [{"sense_id": "s1", "text": "to rest"}]}
    links = [{"concept_id": cid, "dictionary_entry_id": eid, "relation_type": "supports"}]
    translations = [{"dictionary_entry_id": eid, "sense_id": "s1", "headword": text, "meaning": "ngủ",
                     "language_code": language, "support_language_code": "vi", "part_of_speech": "verb"}]
    for word, meaning in [("eat", "ăn cơm"), ("walk", "đi bộ"), ("read", "đọc sách")]:
        translations.append({**translations[0], "dictionary_entry_id": str(uuid4()), "headword": word, "meaning": meaning})
    return concept, entry, links, translations


@pytest.mark.parametrize("language", ["en", "zh"])
def test_existing_dictionary_identity_builds_with_production_builder(language):
    c, e, links, meanings = content(language)
    result = smoke.validate_content(c, e, links, meanings, language=language, support="vi")
    assert result["concept_id"] == c["id"]
    assert result["semantic_quality"] == "not_evaluated"


@pytest.mark.parametrize("defect", ["binding", "identity", "link", "translation", "distractors"])
def test_missing_data_never_becomes_permission_to_create_shared_content(defect):
    c, e, links, meanings = content()
    if defect == "binding":
        c["metadata"]["dictionary_sense_id"] = "not-offered"
    elif defect == "identity":
        c["sense_key"] = "a different sense"
    elif defect == "link":
        links.clear()
    elif defect == "translation":
        meanings.pop(0)
    else:
        meanings[:] = meanings[:1]
    with pytest.raises(ValueError):
        smoke.validate_content(c, e, links, meanings, language="en", support="vi")


def test_preflight_failure_does_not_create_auth_user(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(smoke, "content_preflight", lambda *_: (_ for _ in ()).throw(ValueError("missing binding")))
    class Store:
        def auth(self, *args):
            calls.append(args)
    with pytest.raises(ValueError):
        smoke.setup(Store(), None, "https://api.invalid", tmp_path, {}, str(uuid4()))
    assert not calls
    assert not list(tmp_path.iterdir())


def test_discovery_reports_the_missing_dictionary_binding_without_creating_it():
    class Store:
        def rows(self, table, filters, **kwargs):
            assert table == "concepts"
            assert filters["metadata->>dictionary_entry_id"] == "not.is.null"
            return []
    with pytest.raises(ValueError, match='"candidates_with_dictionary_binding": 0'):
        smoke.content_preflight(Store(), {"language": "en", "support": "vi"})


def test_atomic_receipts_refuse_overwrite(tmp_path):
    path = tmp_path / "run.json"
    smoke.atomic_new(path, {"original": True})
    with pytest.raises(FileExistsError):
        smoke.atomic_new(path, {"original": False})
    assert json.loads(path.read_text()) == {"original": True}


def test_sanitized_evidence_has_chain_ids_but_no_private_payload():
    result = smoke.safe_readback({"attempts": [{"id": "a", "session_activity_id": "b", "raw_response": "private"}],
        "session_activities": [{"id": "b", "expected_response_payload": {"correct_option": 1}}]})
    assert result == {"attempts": [{"id": "a", "session_activity_id": "b"}], "session_activities": [{"id": "b"}]}


def test_first_schedule_proof_rejects_another_concept_mode_or_second_transition():
    state = {"concept_id": "expected", "review_mode": "concept_to_meaning", "version": 1}
    assert smoke.review_state_confirmed({"review_states": [state]}, "expected")
    for change in ({"concept_id": "other"}, {"review_mode": "meaning_to_concept"}, {"version": 2}):
        assert not smoke.review_state_confirmed({"review_states": [{**state, **change}]}, "expected")
    assert not smoke.review_state_confirmed({"review_states": []}, "expected")


def test_readback_queries_indirect_rows_after_parent_deleted():
    aid, sid, rid = (str(uuid4()) for _ in range(3))
    calls = []
    class Store:
        def rows(self, table, filters):
            calls.append((table, filters))
            return []
    previous = {"attempts": [{"id": aid}], "learning_sessions": [{"id": sid}], "review_states": [{"id": rid}]}
    smoke.readback(Store(), str(uuid4()), previous)
    assert not [table for table, _ in calls if table in ("assessments", "assessment_applications")]
    assert ("session_activities", {"session_id": f"in.({sid})"}) in calls
    assert ("review_events", {"review_state_id": f"in.({rid})"}) in calls


def test_readback_table_names_exist_in_migration_sources():
    migrations = "\n".join(p.read_text(encoding="utf-8") for p in (smoke.ROOT / "supabase/migrations").glob("*.sql"))
    for name in smoke.OWNED:
        assert "v3." + name in migrations, name


def test_cleanup_saves_evidence_first_reports_remaining_rows_and_preserves_credentials(tmp_path, monkeypatch):
    run_id, uid = str(uuid4()), str(uuid4())
    state_path = tmp_path / f"deeplingo-qr-{run_id}.json"
    state_path.write_text(json.dumps({"run": smoke.MARKER, "run_id": run_id,
        "supabase_url": "https://test.invalid", "email": "test@example.invalid"}))
    monkeypatch.setattr(smoke.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(smoke, "resolve_user", lambda *_: uid)
    snapshots = [dict.fromkeys(smoke.OWNED, []), dict.fromkeys(smoke.OWNED, [])]
    snapshots[1] = {**snapshots[1], "saved_concepts": [{"id": "still-here"}]}
    monkeypatch.setattr(smoke, "readback", lambda *_: copy.deepcopy(snapshots.pop(0)))
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(404)))
    store = smoke.Store(client, "https://test.invalid", "fake")
    mutations = []
    def remove(user):
        assert list(tmp_path.glob("run/cleanup-*/before-cleanup.json"))
        mutations.append(user)
    result = smoke.cleanup(store, state_path, tmp_path / "run", remove)
    assert result["status"] == "failed"
    assert result["remaining"]["saved_concepts"] == 1
    assert mutations == [uid]
    assert state_path.exists()


def test_cleanup_evidence_write_failure_prevents_delete(tmp_path, monkeypatch):
    run_id = str(uuid4())
    state_path = tmp_path / f"deeplingo-qr-{run_id}.json"
    state_path.write_text(json.dumps({"run": smoke.MARKER, "run_id": run_id, "supabase_url": "https://test.invalid"}))
    monkeypatch.setattr(smoke.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(smoke, "resolve_user", lambda *_: None)
    monkeypatch.setattr(smoke, "atomic_new", lambda *_: (_ for _ in ()).throw(OSError("disk full")))
    class Store:
        url = "https://test.invalid"
    with pytest.raises(OSError):
        smoke.cleanup(Store(), state_path, tmp_path / "run", lambda _: pytest.fail("must not delete"))


def test_setup_evidence_failure_prevents_auth_create(tmp_path, monkeypatch):
    monkeypatch.setattr(smoke, "content_preflight", lambda *_: {"concept_id": str(uuid4())})
    monkeypatch.setattr(smoke, "atomic_new", lambda *_: (_ for _ in ()).throw(OSError("disk full")))
    class Store:
        def auth(self, *args):
            pytest.fail("Auth must not be called before durable intent")
    with pytest.raises(OSError):
        smoke.setup(Store(), None, "https://api.invalid", tmp_path, {}, str(uuid4()))


def test_web_cleanup_rejects_user_whose_auth_marker_does_not_match(tmp_path, monkeypatch):
    uid = str(uuid4())
    state = tmp_path / "deeplingo-web-e2e-fake.json"
    state.write_text(json.dumps({"run": "WEB_PRODUCT_V1_E2E", "user_id": uid, "email": "disposable@example.invalid"}))
    monkeypatch.setattr(smoke.tempfile, "gettempdir", lambda: str(tmp_path))
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200,
        json={"id": uid, "email": "other@example.invalid", "user_metadata": {"display_name": "DEV_E2E_WEB_fake"}})))
    with pytest.raises(RuntimeError, match="identity_mismatch"):
        smoke.cleanup_web(smoke.Store(client, "https://test.invalid", "fake"), state, tmp_path / "run", str(uuid4()),
                          lambda _: pytest.fail("must not delete wrong owner"))


def test_full_setup_preserves_identity_before_unknown_auth_create_without_retry(tmp_path, monkeypatch):
    run_id = str(uuid4())
    monkeypatch.setattr(smoke.tempfile, "gettempdir", lambda: str(tmp_path))
    sends = []
    class Store:
        url = "https://test.invalid"
        def auth(self, method, path, body):
            intent = json.loads((tmp_path / "run/setup-intent.json").read_text())
            state = json.loads((tmp_path / f"deeplingo-web-e2e-{run_id}.json").read_text())
            assert intent["run_id"] == state["run_id"] == run_id
            assert state["email"] == body["email"]
            sends.append(path)
            raise TimeoutError("unknown create")
    with pytest.raises(TimeoutError):
        smoke.create_disposable(Store(), tmp_path / "run", run_id, full=True)
    assert sends == ["admin/users"]
    assert (tmp_path / f"deeplingo-web-e2e-{run_id}.json").exists()
    assert not (tmp_path / "run/learner.json").exists()


def test_full_setup_and_reused_run_id_do_not_seed_learning_state(tmp_path, monkeypatch):
    run_id, uid = str(uuid4()), str(uuid4())
    monkeypatch.setattr(smoke.tempfile, "gettempdir", lambda: str(tmp_path))
    sends = []
    class Store:
        url = "https://test.invalid"
        def auth(self, method, path, body):
            sends.append((method, path))
            return {"id": uid}
    result = smoke.create_disposable(Store(), tmp_path / "run", run_id, full=True)
    state = json.loads(Path(result["state_path"]).read_text())
    assert state["user_id"] == uid and state["run"] == "WEB_PRODUCT_V1_E2E"
    assert sends == [("POST", "admin/users")]
    with pytest.raises(FileExistsError):
        smoke.create_disposable(Store(), tmp_path / "run", run_id, full=True)
    assert len(sends) == 1
    smoke.remove_full_credentials(state)
    assert not list(tmp_path.glob("deeplingo-web-e2e-*.json"))
