"""Offline fixture regression. Hosted role proof is a separately authorized gate."""
from copy import deepcopy
import inspect
import pytest
from app.kernel.activity_types import ActivityType
from app.modules.learning.application.persistence import (
    ActivityPersistenceError,
    validate_canonical_materialization,
)
from scripts.content.qualification.f24_canonical_fixture_v6b2f import (
    persist_baseline,
    reliability_attacks,
)
from tests.learning.test_activity_generation import (
    generated_supported_activity,
    current_user,
    ACTIVITY_ID,
)


def test_corrected_fixture_accepted_by_real_validation_and_persistence_services():
    generation, parts, _ = generated_supported_activity(ActivityType.MCQ)
    result = persist_baseline(generation, parts['activities'], current_user(), ACTIVITY_ID)
    row = result.persisted_activity.session_activity
    request = generation.build_request(current_user(), ACTIVITY_ID)
    validate_canonical_materialization(row, request)
    provenance = row.prompt_payload['_materialization']['provenance']
    assert provenance['source_learning_object_id'] == str(request.learning_object_id)
    assert provenance['source_concept_id'] == str(request.concept_id)
    assert provenance['source_transcript_segment_id'] == str(request.context.transcript_segment.id)
    assert result.status.value == 'persisted'
    assert parts['activities'].materialize_calls == 1


def test_missing_provenance_is_invalid_not_security_pass():
    generation, parts, _ = generated_supported_activity(ActivityType.MCQ)
    row = persist_baseline(generation, parts['activities'], current_user(), ACTIVITY_ID).persisted_activity.session_activity
    payload = deepcopy(row.prompt_payload)
    del payload['_materialization']['provenance']
    invalid = row.model_copy(update={'prompt_payload': payload})
    with pytest.raises(ActivityPersistenceError):
        validate_canonical_materialization(invalid, generation.build_request(current_user(), ACTIVITY_ID))
    # Assert the actual PostgreSQL invalid_payload contract, not a made-up schema.
    from pathlib import Path
    sql = (Path(__file__).resolve().parents[3] / 'supabase/migrations/20261001090000_activity_materialization_cas_v6b2d.sql').read_text()
    assert "jsonb_typeof(p_prompt_payload#>'{_materialization,provenance}') is distinct from 'object'" in sql
    assert "activity_materialization_conflict: invalid_payload" in sql


def test_reliability_attacks_cover_real_authority_fields():
    assert set(reliability_attacks()) == {'state', 'generation', 'claim_epoch', 'claim_token',
        'lease_expires_at', 'recovery_count', 'failure_class', 'failure_code', 'next_retry_at', 'next_dispatch_at'}
    assert 'validate_canonical_materialization' in inspect.getsource(persist_baseline)


def test_repository_rpc_missing_provenance_returns_expected_invalid_payload():
    # Injected transport implements the reviewed JSON gate; no live credentials.
    # This is explicitly an offline adapter regression, not hosted PostgreSQL proof.
    from app.modules.learning.infrastructure.session_activities import SessionActivityRepository
    from postgrest.exceptions import APIError
    generation, parts, _ = generated_supported_activity(ActivityType.MCQ)
    row = persist_baseline(generation, parts['activities'], current_user(), ACTIVITY_ID).persisted_activity.session_activity
    class Transport:
        def schema(self, schema):
            assert schema == 'v3'
            return self
        def rpc(self, name, params):
            assert name == 'materialize_session_activity_if_absent'
            self.params = params
            return self
        def execute(self):
            marker = self.params['p_prompt_payload'].get('_materialization', {})
            if not isinstance(marker.get('provenance'), dict):
                raise APIError({'code': 'P0001', 'message': 'activity_materialization_conflict: invalid_payload', 'hint': None, 'details': None})
            from types import SimpleNamespace
            return SimpleNamespace(data={'installed': True, 'activity': row.model_dump(mode='json')})
    repo = SessionActivityRepository(Transport())
    invalid = deepcopy(row.prompt_payload)
    del invalid['_materialization']['provenance']
    with pytest.raises(APIError, match='invalid_payload') as error:
        repo.materialize_if_absent(user_id=current_user().id, activity_id=ACTIVITY_ID,
            prompt_payload=invalid, expected_response_payload=row.expected_response_payload)
    assert error.value.code == 'P0001'
    receipt, installed = repo.materialize_if_absent(user_id=current_user().id, activity_id=ACTIVITY_ID,
        prompt_payload=row.prompt_payload, expected_response_payload=row.expected_response_payload)
    assert installed and receipt.id == ACTIVITY_ID


def test_narrow_harness_requires_valid_baseline_and_verifies_every_probe():
    from scripts.content.qualification import certify_f24_v6b2f as f24
    source = inspect.getsource(f24.main)
    assert source.index('BASELINE_CANONICAL_MATERIALIZATION_VALID') < source.index("for role, credential")
    assert 'original = previous.digest(authoritative())' in source
    assert 'unchanged = previous.digest(authoritative()) == original' in source
    assert 'get_jwt_verifier().verify(token)' in source
    assert "generation.build_request(users['B']" in source
    assert "control.status.value == 'reused'" in source
    assert "sessions[0]['goal']['fixture_run'] == nonce" in source
    assert "fingerprint() == before" in source
    assert 'run.checkpoint' in source and 'inventory(run)' in source
    assert 'launch_service' not in source and '.purge(' not in source and 'apply_migration' not in source
    assert 'previous.proof(' not in source and 'os.kill(' not in source


def test_manifest_registration_uses_actual_h2_resource_vocabulary():
    import ast
    from scripts.content.qualification import certify_f24_v6b2f as f24
    source = inspect.getsource(f24.main)
    tree = ast.parse(source)
    allowed = {'auth_user', 'library', 'video', 'intent', 'activity', 'process', 'file'}
    kinds = [node.args[0].value for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == 'own']
    assert kinds and all(kind in allowed for kind in kinds)
    assert "observations={'session_id': sid}" in source
