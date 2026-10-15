from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.bootstrap.wiring.learner import get_mastery_summary_service
from app.main import app
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.mastery_summary import (
    CONCEPT_BATCH,
    MasterySummaryError,
    MasterySummaryService,
)
from app.modules.learner.domain.models import ConceptMastery, MasteryState

USER_A = UUID("00000000-0000-0000-0000-00000000000a")
PREFIX = "/api/v1/v3"


def _mastery(concept_id, state, overall, samples):
    return ConceptMastery(
        user_id=USER_A, concept_id=concept_id, recognition=0, comprehension=0, listening=0, recall=0,
        production=0, speaking=0, overall=overall, confidence=0, state=state, sample_count=samples,
    )


class _Mastery:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def list_for_user(self, *, user_id):
        self.calls.append(user_id)
        return self.rows


class _Concepts:
    def __init__(self, by_id):
        self.by_id = by_id
        self.batches = []

    def list_by_ids(self, concept_ids):
        self.batches.append(len(concept_ids))
        return [self.by_id[cid] for cid in concept_ids if cid in self.by_id]


def _concept(cid, text, lang="zh"):
    return SimpleNamespace(id=cid, canonical_text=text, language_code=lang)


def test_counts_stored_states_and_ranks_assessed_concepts():
    a, b, c, d = uuid4(), uuid4(), uuid4(), uuid4()
    rows = [
        _mastery(a, MasteryState.MASTERED, 0.9, 5),
        _mastery(b, MasteryState.FAMILIAR, 0.5, 2),
        _mastery(c, MasteryState.INTRODUCED, 0.0, 0),  # exposure only: never ranked
        _mastery(d, MasteryState.FAMILIAR, 0.7, 3),
    ]
    concepts = _Concepts({a: _concept(a, "你好"), b: _concept(b, "茶"), c: _concept(c, "杯"), d: _concept(d, "谢谢")})
    view = MasterySummaryService(concept_mastery=_Mastery(rows), concepts=concepts).summary(
        CurrentUser(id=USER_A), strongest_limit=2
    )

    assert view.total_concepts == 4
    assert view.assessed_concepts == 3
    assert [(item.state, item.count) for item in view.by_state] == [
        (MasteryState.INTRODUCED, 1),
        (MasteryState.FAMILIAR, 2),
        (MasteryState.MASTERED, 1),
    ]
    assert [item.text for item in view.strongest] == ["你好", "谢谢"]


def test_language_filter_uses_the_concept_language():
    a, b = uuid4(), uuid4()
    rows = [_mastery(a, MasteryState.MASTERED, 0.9, 5), _mastery(b, MasteryState.MASTERED, 0.8, 5)]
    concepts = _Concepts({a: _concept(a, "hello", "en"), b: _concept(b, "你好", "zh")})
    view = MasterySummaryService(concept_mastery=_Mastery(rows), concepts=concepts).summary(
        CurrentUser(id=USER_A), strongest_limit=5, language_code="zh"
    )
    assert view.total_concepts == 1
    assert [item.text for item in view.strongest] == ["你好"]


def test_concept_lookups_are_batched_and_owner_scoped():
    ids = [uuid4() for _ in range(CONCEPT_BATCH + 5)]
    mastery = _Mastery([_mastery(cid, MasteryState.FAMILIAR, 0.5, 1) for cid in ids])
    concepts = _Concepts({cid: _concept(cid, "x") for cid in ids})
    MasterySummaryService(concept_mastery=mastery, concepts=concepts).summary(CurrentUser(id=USER_A), strongest_limit=1)

    assert mastery.calls == [USER_A]
    assert concepts.batches == [CONCEPT_BATCH, 5]


def test_rejects_out_of_range_limit():
    with pytest.raises(MasterySummaryError):
        MasterySummaryService(concept_mastery=_Mastery([]), concepts=_Concepts({})).summary(
            CurrentUser(id=USER_A), strongest_limit=99
        )


class _Verifier:
    def verify(self, token: str) -> CurrentUser:
        return CurrentUser(id=USER_A)


def test_route_requires_authentication():
    assert TestClient(app).get(f"{PREFIX}/learner/me/mastery-summary").status_code == 401


def test_route_returns_summary_shape():
    mastery = _Mastery([])
    app.dependency_overrides[get_jwt_verifier] = lambda: _Verifier()
    app.dependency_overrides[get_mastery_summary_service] = lambda: MasterySummaryService(
        concept_mastery=mastery, concepts=_Concepts({})
    )
    try:
        client = TestClient(app)
        headers = {"Authorization": "Bearer a.b.c"}
        response = client.get(f"{PREFIX}/learner/me/mastery-summary?strongest=3", headers=headers)
        assert response.status_code == 200
        assert response.json() == {"total_concepts": 0, "assessed_concepts": 0, "by_state": [], "strongest": []}
        assert mastery.calls == [USER_A]
        assert client.get(f"{PREFIX}/learner/me/mastery-summary?strongest=50", headers=headers).status_code == 422
    finally:
        app.dependency_overrides.clear()
