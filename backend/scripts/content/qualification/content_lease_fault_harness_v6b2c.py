"""Opt-in worker/Beat actors for the separately authorized 6B-2C live runbook.

Does NOT provision fixtures, apply SQL, publish manually, or authorize live use.
The owner must authorize first; a controller provisions/audits/cleans exclusive
fixtures and owns these PIDs. Default queue must be inspected/drained first.
Example: python scripts/content/qualification/content_lease_fault_harness_v6b2c.py worker A config.json
"""
import argparse
from datetime import UTC, datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
import time
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['worker', 'beat'])
    parser.add_argument('role', choices=['A', 'B'])
    parser.add_argument('config', type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8'))
    from app.platform.config import settings
    from urllib.parse import urlparse
    if (settings.ENVIRONMENT != 'development'
            or urlparse(settings.SUPABASE_URL).hostname != 'sqlcckgdfxyrepqawahn.supabase.co'
            or config.get('project_ref') != 'sqlcckgdfxyrepqawahn'
            or config.get('authorized_round') != '6B-2C'
            or not settings.CONTENT_WORK_SHORT_LEASE_PROOF
            or settings.CONTENT_WORK_LEASE_SECONDS != config.get('lease_seconds')
            or not settings.REDIS_URL
            or hashlib.sha256(settings.REDIS_URL.encode()).hexdigest() != config.get('broker_fingerprint')):
        raise SystemExit('6B-2C exclusive development proof configuration required')
    # Config contains IDs/fixture text only; never credentials or raw claim tokens.
    video_id, intent_id = UUID(config['video_id']), UUID(config['intent_id'])
    nonce = str(UUID(config['fixture_nonce']))
    from app.platform.supabase import supabase_service
    from app.modules.content.infrastructure.repositories.videos import VideoRepository
    if supabase_service is None:
        raise SystemExit('Service client unavailable')
    fixture_video = VideoRepository(supabase_service).get_by_id(video_id)
    if (fixture_video is None or fixture_video.metadata.get('fixture_round') != '6B-2C'
            or fixture_video.metadata.get('fixture_nonce') != nonce):
        raise SystemExit('Exclusive persisted fixture marker mismatch')
    directory = args.config.resolve().parent
    word = config['word']
    if not word.isalpha() or not 12 <= len(word) <= 64:
        raise SystemExit('Unique alphabetic fixture word required')
    fault = config.get('fault')
    if fault not in {'after_claim_death', 'external_death', 'before_write_death',
                     'before_write_pause', 'late_failure_pause', 'retry_once'}:
        raise SystemExit('Unknown fault')

    def event(kind, **data):
        with (directory / f'events-{args.role}.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(at=datetime.now(UTC).isoformat(), kind=kind,
                                         role=args.role, pid=os.getpid(), **data)) + '\n')

    injected = False

    def inject(point):
        nonlocal injected
        if injected or args.role != 'A' or point != fault.split('_death')[0].split('_pause')[0]:
            return
        injected = True
        event('fault_reached', point=point)
        if fault.endswith('_death'):
            os._exit(86)  # real process death, not an in-memory reconstructed object
        deadline = time.monotonic() + 600
        while not (directory / 'release-A').exists():
            if time.monotonic() >= deadline:
                raise RuntimeError('Proof release deadline exceeded')
            time.sleep(0.2)
        event('resumed')
        if fault == 'late_failure_pause':
            raise RuntimeError('Guarded stale fixture failure')

    from app.modules.content.domain.ingestion import SourceTranscriptTrack, SourceTranscriptSegment
    from app.modules.content.domain.extraction import LLMCandidateResponse
    from app.modules.content.domain.knowledge import LLMLearningObjectEnrichment
    from app.modules.content.domain.work_claims import StaleContentClaim
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.infrastructure.repositories import content_claims
    from app.modules.content.worker import tasks as worker
    from app.bootstrap.worker import celery_app
    original_claim = VideoWorkIntentRepository.claim

    def acquire(repo, requested, **kwargs):
        # Ignore downstream stage on the SAME exclusive Video; B must be able
        # to finish the normal atomic handoff. Other fixture IDs are not admitted.
        intent = repo.get(requested)
        if intent is not None and intent.video_id != video_id:
            raise RuntimeError('Message outside exclusive 6B-2C fixture')
        result = original_claim(repo, requested, **kwargs)
        if result is not None:
            event('claim', intent_id=str(requested), epoch=result.epoch,
                  token_fingerprint=hashlib.sha256(result.token.bytes).hexdigest()[:16],
                  lease_expires_at=result.lease_expires_at.isoformat())
            if requested == intent_id:
                inject('after_claim')
        return result

    VideoWorkIntentRepository.claim = acquire
    original_rpc = content_claims.fenced_rpc

    def rpc(client, name, owner, **parameters):
        target_rpc = config.get('fault_rpc')
        if owner.intent_id == intent_id and name != 'fail_claimed_content_work' and (not target_rpc or target_rpc == name):
            inject('before_write')
            inject('late_failure')
        try:
            value = original_rpc(client, name, owner, **parameters)
        except StaleContentClaim:
            event('stale_write_rejected', rpc=name, intent_id=str(owner.intent_id), epoch=owner.epoch)
            # Exercise every stage-owned write surface with the actual stale
            # identity still held by A. Guard must reject before payload parsing.
            surfaces = ({
                'write_claimed_transcript_track': {'p_track': {}},
                'write_claimed_transcript_segments': {'p_segments': []},
                'write_claimed_segment_romanizations': {'p_romanizations': []},
                'complete_claimed_transcript': {},
            } if owner.stage == 'transcript' else {
                'resolve_claimed_concept': {'p_concept': {}},
                'resolve_claimed_occurrence': {'p_occurrence': {}},
                'enrich_claimed_occurrence': {'p_learning_object_id': str(video_id), 'p_enrichment': {}},
                'link_claimed_concept_reference': {'p_concept_id': str(video_id),
                    'p_dictionary_entry_id': str(video_id), 'p_relation_type': 'fixture'},
                'complete_claimed_preparation': {'p_status': 'ready', 'p_usable_count': 1,
                    'p_support_language_code': 'vi', 'p_failure_code': None},
            })
            surfaces['fail_claimed_content_work'] = {'p_failure_code': 'processing_failed',
                'p_retryable': False, 'p_retry_delay': None}
            for surface, payload in surfaces.items():
                try:
                    original_rpc(client, surface, owner, **payload)
                except StaleContentClaim:
                    event('stale_surface_rejected', rpc=surface, epoch=owner.epoch)
                else:
                    raise RuntimeError('Stale execution surface unexpectedly accepted')
            raise
        event('fenced_commit', rpc=name, intent_id=str(owner.intent_id), epoch=owner.epoch)
        return value

    content_claims.fenced_rpc = rpc
    # The intent adapter imported the callable directly; scope it too.
    import app.modules.content.infrastructure.repositories.video_work_intents as intent_module
    intent_module.fenced_rpc = rpc
    original_ingestion = worker.build_content_ingestion_service
    original_preparation = worker.build_learning_content_preparation_service
    text = f'{word} identifies worker {args.role} in trusted fixture content.'

    class Source:
        def get_original_transcript(self, external_video_id, language_code):
            nonlocal injected
            if args.role == 'A' and fault == 'retry_once' and not injected:
                injected = True
                event('retry_fault')
                raise RuntimeError('Guarded disposable retry fault')
            inject('external')
            return SourceTranscriptTrack(language_code=language_code, is_original=True,
                provider_metadata={'fixture_owner': args.role}, segments=[SourceTranscriptSegment(
                    sequence_number=1, start_seconds=0, duration_seconds=3, text=text)])

    class Candidates:
        provider_name, model_name = 'guarded_6b2c_fixture', 'deterministic'

        def generate_structured(self, prompt, **kwargs):
            inject('external')
            assert word in prompt
            return LLMCandidateResponse.model_validate({'candidates': [{
                'surface_form': word, 'normalized_form': word, 'sense_gloss': 'disposable worker lease token',
                'sense_evidence': word, 'candidate_type': 'WORD',
                'surface_occurrence_index': 1, 'confidence': 1.0}]})

    class Enrichment:
        provider_name, model_name = 'guarded_6b2c_fixture', 'deterministic'

        def enrich(self, prompt):
            assert word in prompt
            return LLMLearningObjectEnrichment.model_validate({
                'contextual_meaning': f'Disposable fixture meaning from worker {args.role}.',
                'explanation': 'Exact source names the exclusive test token.',
                'difficulty': {'framework': 'CEFR', 'level': 'A1', 'score': 0.1, 'confidence': 1.0},
                'learning_value': {'score': 0.5, 'confidence': 1.0}, 'confidence': 1.0})

    def ingestion(client, *, claim):
        if claim.video_id != video_id:
            raise RuntimeError('Source outside exclusive fixture')
        service = original_ingestion(client, claim=claim)
        service.transcript_provider = Source()
        return service

    def preparation(client, *, claim):
        if claim.video_id != video_id:
            raise RuntimeError('Provider outside exclusive fixture')
        service = original_preparation(client, claim=claim)
        service.resolution.extraction.extraction.provider = Candidates()
        service.enrichment.provider = Enrichment()
        return service

    worker.build_content_ingestion_service = ingestion
    worker.build_learning_content_preparation_service = preparation
    from celery.signals import task_prerun, task_postrun

    @task_prerun.connect(weak=False)
    def task_started(task_id=None, task=None, **kwargs):
        event('task_started', task_id=task_id, task=task.name,
              retries=task.request.retries)

    @task_postrun.connect(weak=False)
    def task_finished(task_id=None, task=None, retval=None, state=None, **kwargs):
        event('task_finished', task_id=task_id, task=task.name, state=state,
              result=retval if isinstance(retval, dict) else None)
    logging.getLogger('httpx').setLevel(logging.WARNING)
    event('actor_started', lease_seconds=settings.CONTENT_WORK_LEASE_SECONDS, mode=args.mode)
    if args.mode == 'worker':
        celery_app.worker_main(['worker', '--pool=solo', '--concurrency=1',
                               f'--hostname=v6b2c-{args.role}@%h', '--loglevel=INFO'])
    else:
        celery_app.Beat(loglevel='INFO', schedule=str(directory / 'beat-schedule')).run()


if __name__ == '__main__':
    main()
