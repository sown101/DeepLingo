"""Exact-manifest duplicate receipt before a durable retry is due (development)."""
import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import time
from uuid import UUID

from scripts.content.qualification import smoke_content_retry_v6b2e as proof
from app.modules.content.infrastructure.repositories.video_work_intents import (
    VideoWorkIntentRepository,
)
from app.modules.content.worker.tasks import prepare_video_learning_content


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--runtime',type=Path,required=True)
    args=parser.parse_args()
    proof.guard()
    proof.DIRECTORY=args.runtime
    proof.RUN=json.loads((args.runtime/'fixture.json').read_text())
    identity=proof.RUN['videos']['prep_transient']['id']
    deadline=time.monotonic()+900
    original=None
    while time.monotonic()<deadline:
        values=proof.rows('video_work_intents',video_id=identity)
        original=next((v for v in values if v['stage']=='learning_preparation' and v['claim_epoch']==1
                       and v['state']=='pending' and v['next_retry_at']
                       and datetime.fromisoformat(v['next_retry_at'])>datetime.now(UTC)),None)
        if original:break
        time.sleep(1)
    assert original,'No not-yet-due manifest retry observed'
    repo=VideoWorkIntentRepository(proof.supabase_service)
    assert repo.claim(UUID(original['id'])) is None
    receipt=prepare_video_learning_content.apply_async(args=[original['id']])
    deadline=time.monotonic()+30
    finished=None
    while time.monotonic()<deadline:
        finished=next((e for e in proof.events() if e['kind']=='task_finished' and e['task_id']==receipt.id),None)
        if finished:break
        time.sleep(.5)
    assert finished and finished['result']['status']=='not_claimed'
    persisted=proof.rows('video_work_intents',id=original['id'])[0]
    assert persisted['claim_epoch']==1 and persisted['generation']==original['generation']
    assert persisted['next_retry_at']==original['next_retry_at']
    output={'project_ref':'sqlcckgdfxyrepqawahn','run':proof.RUN['nonce'],'verdict':'PASS',
            'task_id':receipt.id,'before':proof.redacted_intent(original),
            'after':proof.redacted_intent(persisted),'receipt_result':finished['result']}
    path=proof.ROOT/'docs/architecture/backend/content-retry-not-due-v6b2e.json'
    path.write_text(json.dumps(output,indent=2))
    print(json.dumps({'verdict':'PASS','evidence':str(path)}),flush=True)


if __name__=='__main__':main()
