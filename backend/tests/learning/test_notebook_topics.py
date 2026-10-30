from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.bootstrap.wiring.notebook_topics import get_notebook_topics_service
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.notebook_topics import NotebookTopicsService, TopicError, TopicGroup, TopicProposal, TopicSelection
from app.modules.learner.infrastructure.notebook_topics import NotebookTopicWords


@pytest.fixture
def setup():
    user = CurrentUser(id=uuid4())
    keys = [uuid4(), uuid4()]
    rows = [{"concept_id": str(key), "text": text, "meaning": meaning}
            for key, text, meaning in zip(keys, ["apple", "tea"], ["a fruit", "a drink"])]
    words = Mock()
    words.owned_words.side_effect = lambda uid, language, ids: rows if uid == user.id and language == "en" else []
    provider = Mock()
    provider.generate_structured.return_value = TopicProposal(groups=[TopicGroup(name="Ăn uống", concept_ids=keys)])
    profiles = SimpleNamespace(get_profile_for_user=lambda uid: SimpleNamespace(language_code="en", support_language_code="vi"))
    return user, keys, words, provider, NotebookTopicsService(profiles=profiles, words=words, provider=provider)


def test_proposal_reads_trusted_words_only_and_cannot_write(setup):
    user, keys, words, provider, service = setup
    result = service.propose(user, TopicSelection(concept_ids=keys))
    assert result.groups[0].name == "Ăn uống"
    words.apply.assert_not_called()
    prompt = provider.generate_structured.call_args.args[0]
    assert "a fruit" in prompt and str(user.id) not in prompt
    assert provider.generate_structured.call_args.kwargs["max_tokens"] == 2000


def test_missing_or_foreign_words_fail_before_any_provider_or_write(setup):
    user, keys, words, provider, service = setup
    for owner in [user, CurrentUser(id=uuid4())]:
        with pytest.raises(TopicError, match="saved_words_not_found"):
            service.propose(owner, TopicSelection(concept_ids=keys + [uuid4()]))
    provider.generate_structured.assert_not_called()
    words.apply.assert_not_called()


@pytest.mark.parametrize("defect", ["unknown", "omitted", "duplicate_name", "provider", "schema"])
def test_untrusted_model_failures_never_write_or_expose_raw_body(setup, defect):
    user, keys, words, provider, service = setup
    if defect == "provider":
        provider.generate_structured.side_effect = RuntimeError("PRIVATE_RAW_PROVIDER_BODY")
    elif defect == "schema":
        provider.generate_structured.return_value = {"groups": [], "user_id": "forged"}
    else:
        groups = [TopicGroup(name="Food", concept_ids=keys)]
        if defect == "unknown": groups = [TopicGroup(name="Food", concept_ids=keys + [uuid4()])]
        if defect == "omitted": groups = [TopicGroup(name="Food", concept_ids=keys[:1])]
        if defect == "duplicate_name": groups += [TopicGroup(name=" FOOD ", concept_ids=keys)]
        provider.generate_structured.return_value = TopicProposal(groups=groups)
    with pytest.raises(TopicError, match="topic_proposal_unavailable") as error:
        service.propose(user, TopicSelection(concept_ids=keys))
    assert "PRIVATE_RAW" not in str(error.value)
    words.apply.assert_not_called()


def test_confirmation_only_calls_owned_membership_rpc_and_never_model(setup):
    user, keys, words, provider, service = setup
    group = TopicGroup(name="  Food   and drinks ", concept_ids=keys)
    words.apply.return_value = {"group_id": str(uuid4()), "added_count": 2}
    assert service.apply(user, group)["added_count"] == 2
    words.apply.assert_called_once_with(user.id, "en", group)
    assert group.name == "Food and drinks"
    provider.generate_structured.assert_not_called()
    words.apply.return_value = {"error": "notebook_full"}
    with pytest.raises(TopicError, match="notebook_full"):
        service.apply(user, group)


@pytest.mark.parametrize("field", ["user_id", "language_code", "status", "rung", "is_confirmed"])
def test_request_does_not_accept_learning_or_user_authority_fields(field):
    with pytest.raises(ValidationError):
        TopicGroup.model_validate({"name": "Food", "concept_ids": [str(uuid4())], field: "forged"})


@pytest.mark.parametrize("ids", [[], [uuid4()] * 2, [uuid4() for _ in range(51)]])
def test_selection_is_explicit_bounded_and_distinct(ids):
    with pytest.raises(ValidationError):
        TopicSelection(concept_ids=ids)


def test_adapter_filters_owner_and_language_and_passes_only_existing_ids_to_rpc():
    client = Mock()
    query = client.schema.return_value.table.return_value
    query.select.return_value.eq.return_value.in_.return_value.eq.return_value.execute.return_value.data = [
        {"concept_id": "word", "language_code": "en", "concepts": {"canonical_text": "tea", "type": "vocabulary",
            "metadata": {"sense_gloss": "a drink", "private_raw": "not for model"}}}]
    adapter = NotebookTopicWords(client)
    uid, key = uuid4(), uuid4()
    assert adapter.owned_words(uid, "en", [key]) == [{"concept_id": "word", "text": "tea", "meaning": "a drink"}]
    query.select.return_value.eq.assert_called_once_with("user_id", str(uid))
    adapter.apply(uid, "en", TopicGroup(name="Food", concept_ids=[key]))
    client.schema.return_value.rpc.assert_called_once_with("apply_notebook_topic_proposal", {
        "p_user_id": str(uid), "p_language_code": "en", "p_name": "Food", "p_concept_ids": [str(key)]})


def test_http_routes_authenticate_and_never_apply_when_merely_proposing(setup):
    user, keys, words, provider, service = setup
    app.dependency_overrides[get_notebook_topics_service] = lambda: service
    try:
        client = TestClient(app)
        base = "/api/v1/v3/learner/me/lists/"
        assert client.post(base + "topic-proposals", json={"concept_ids": list(map(str, keys))}).status_code == 401
        app.dependency_overrides[require_authenticated_user] = lambda: user
        assert client.post(base + "topic-proposals", json={"concept_ids": list(map(str, keys))}).status_code == 200
        words.apply.assert_not_called()
        words.apply.return_value = {"group_id": str(uuid4()), "added_count": 2}
        assert client.post(base + "apply-topic-proposal", json={"name": "Food", "concept_ids": list(map(str, keys))}).status_code == 200
        words.apply.assert_called_once()
    finally:
        app.dependency_overrides.pop(get_notebook_topics_service, None)
        app.dependency_overrides.pop(require_authenticated_user, None)
