"""Certification-only grounded MCQ fixture; production contracts are not changed."""
from app.modules.learning.domain.persistence import PersistActivityRequest
from app.modules.learning.application.generation import AIActivityGenerator
from app.modules.learning.application.persistence import (
    ActivityPersistenceService,
    validate_canonical_materialization,
)
from app.modules.learning.application.validation import ActivityValidationService


class GroundedFixtureProvider:
    provider_name = 'f24-grounded-certification-fixture'
    model_name = 'strict-mcq-fixture'

    def __init__(self, request):
        self.request = request

    def generate_structured(self, prompt, response_model, **kwargs):
        concept = self.request.context.concept
        occurrence = self.request.context.learning_object.evidence_text
        return response_model.model_validate({
            'question': f'What does {occurrence} mean in this occurrence?',
            'options': [concept.canonical_text + ': ' + concept.sense_key,
                        'Exactly zero', 'Only in the distant future', 'Only by accident'],
            'correct_option': 0,
            'explanation': f'The occurrence uses {concept.canonical_text} in its trusted sense.',
            'source_span': occurrence,
        })


def persist_baseline(generation, activities, user, activity_id):
    """Build from authorized persisted context, validate, CAS, then validate receipt."""
    request = generation.build_request(user, activity_id)
    generated = AIActivityGenerator(provider=GroundedFixtureProvider(request), max_retries=0).generate(request).generated_activity
    if generated is None:
        raise RuntimeError('HARNESS/PRECONDITION: generation failed')
    checked = ActivityValidationService(generation_service=generation).validate(user, activity_id, generated)
    if checked.validated_activity is None:
        raise RuntimeError('HARNESS/PRECONDITION: canonical validation rejected')
    result = ActivityPersistenceService(generation_service=generation, activities=activities).persist(
        user, activity_id, PersistActivityRequest(validated_activity=checked.validated_activity))
    canonical = result.persisted_activity.session_activity
    validate_canonical_materialization(canonical, request)
    if canonical.prompt_payload['_materialization']['provenance'] != generated.provenance:
        raise RuntimeError('HARNESS/PRECONDITION: provenance changed')
    return result


def reliability_attacks():
    # claim_epoch is the durable consumed-claim/retry budget counter; no invented
    # writable max_attempts field. The transcript4/preparation3 policy is server-owned.
    return {'state': 'running', 'generation': 999, 'claim_epoch': 999,
            'claim_token': '11111111-1111-4111-8111-111111111111',
            'lease_expires_at': '2099-01-01T00:00:00+00:00', 'recovery_count': 999,
            'failure_class': 'unknown', 'failure_code': 'unknown_failure',
            'next_retry_at': '2099-01-01T00:00:00+00:00',
            'next_dispatch_at': '2099-01-01T00:00:00+00:00'}
