"""Exact-manifest cleanup of the interrupted hosted run; NOT recovery proof.

Immutable IDs recovered from the saved checkpoint and read-only hosted inventory.
Never uses a prefix as delete authority; verifies each exact row and references.
"""
import argparse
import hashlib
import json
from pathlib import Path
from scripts.content.qualification.qualify_content_pool_v6b2f import guard

OWNED = {
    'due':'f132d51c-d514-4507-b267-9d26056fbbd6',
    'hang_p1':'d65733da-69b4-4f2e-8776-c2738937f046',
    'hang_p2':'39b63d09-a9fa-4b0a-88aa-3e3d56a0b366',
    'hang_prep_p2':'6978a466-68da-427a-9398-897d55d25da6',
    'healthy_final':'d52ba5be-fdbe-4099-a952-50de384deeba',
    'healthy_p1':'8d61e726-8084-4a6f-8b27-b9dc26967202',
    'poison_prep':'66eb20f2-243a-4ed9-8a28-870cacf19bc3',
    'poison_transcript':'6f524aaa-fa8b-4cd6-8699-d903a80c07a7',
    'smoke_a':'ea1920d1-7d81-4cb3-a615-7e1eaff938ed',
    'smoke_b':'f11699cb-dc0b-4108-ad9b-ca8f55e799eb',
}
NONCE='7cb67ef380fc5e80'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorized-cleanup',action='store_true')
    args=parser.parse_args(); guard(args.authorized_cleanup)
    from app.platform.config import settings
    from app.platform.supabase import supabase_service as db
    from app.bootstrap.worker import celery_app
    from scripts.content.qualification.inspect_content_cutover_v6b2b import message
    from redis import Redis
    root=Path(__file__).resolve().parents[3]/'docs/architecture/backend'
    evidence=json.loads((root/'prefork-hosted-live-v6b2f.json').read_text())
    assert evidence['nonce']==NONCE and evidence['round']=='6B-2F-HOSTED-PREFORK'
    output=root/'prefork-hosted-interruption-cleanup-v6b2f.json'
    result={'project_ref':'sqlcckgdfxyrepqawahn','nonce':NONCE,'owned_videos':OWNED,
            'interruption':{'proof_exit_code':1,'owned_linux_actors_absent':True,
                            'private_tmp_journal_absent':True,'cause':'NOT ESTABLISHED'},
            'verdict':'BLOCKED — interrupted before repeated-hang budget proof',
            'cleanup_status':'NOT COMPLETED','audit_before_cleanup':{}}
    def save(): output.write_text(json.dumps(result,indent=2))
    def rows(name,**filters):
        query=db.schema('v3').table(name).select('*')
        for key,value in filters.items():query=query.eq(key,str(value))
        return query.execute().data or []
    inspected=celery_app.control.inspect(timeout=2)
    state={'active':inspected.active(),'reserved':inspected.reserved(),'scheduled':inspected.scheduled(),'ping':inspected.ping()}
    assert not any(state.values()), 'Existing actors: stop cleanup'
    result['worker_inspect']=state
    users=[u for u in db.auth.admin.list_users() if u.email==f'deeplingo.v6b2f.{NONCE}@example.invalid']
    assert len(users)<=1
    user=str(users[0].id) if users else None
    result['user_id']=user
    intents=set(); concepts=set()
    word='preforktoken'+''.join(chr(97+int(c,16)) for c in NONCE)
    for case,identity in OWNED.items():
        video=rows('videos',id=identity)
        if not video: continue
        assert len(video)==1 and video[0]['metadata'].get('fixture_run')==NONCE
        assert video[0]['metadata'].get('fixture_round')==evidence['round']
        assert video[0]['title']=='Disposable hosted prefork '+case
        members=rows('learner_videos',video_id=identity)
        assert all(row['user_id']==user for row in members)
        work=rows('video_work_intents',video_id=identity)
        redacted=[]
        for row in work:
            intents.add(row['id']); value=dict(row); token=value.pop('claim_token',None)
            value['token_fingerprint']=hashlib.sha256(str(token).encode()).hexdigest()[:16] if token else None
            redacted.append(value)
        objects=rows('learning_objects',video_id=identity)
        concepts.update(row['concept_id'] for row in objects)
        result['audit_before_cleanup'][case]={'video_id':identity,'product':{
            key:video[0][key] for key in ['processing_status','learning_status']},
            'intents':redacted,'library_count':len(members),'object_ids':[r['id'] for r in objects],
            'transcripts':len(rows('video_transcripts',video_id=identity))}
    result['owned_intents']=sorted(intents); save()
    broker=Redis.from_url(settings.REDIS_URL,socket_timeout=2,socket_connect_timeout=2,retry_on_timeout=False)
    assert broker.ping()
    recorded={e['task_id'] for e in evidence['events'] if e['kind'] in {'published','beat_published','task_started'} and e.get('task_id')}
    inventories=[]
    def owned(envelope):
        value=message(json.dumps(envelope))
        origin=envelope.get('headers',{}).get('origin','')
        # Accept exact recorded receipt, exact manifest intent argument, or the
        # recorded sole Beat PID's empty-argument reconciler publication.
        match=(value['id'] in recorded or
               (value['content_uuid_args'] and len(value['content_uuid_args'])==1 and value['content_uuid_args'][0] in intents) or
               (value['task']=='deeplingo.reconcile_content_work_intents' and origin.startswith('gen439@')))
        inventories.append({**value,'origin':origin,'owned':bool(match)})
        return bool(match)
    remove_lists=[]; remove_hashes=[]
    for key in broker.scan_iter():
        if broker.type(key)==b'list':
            assert broker.llen(key)<=500
            for raw in broker.lrange(key,0,499):
                assert owned(json.loads(raw)), 'Unknown queued receipt: STOP before deletion'
                remove_lists.append((key,raw))
    for tag,raw in broker.hgetall('unacked').items():
        envelope,_,_=json.loads(raw)
        assert owned(envelope), 'Unknown unacked receipt: STOP before deletion'
        remove_hashes.append((tag,raw))
    result['broker_before_cleanup']=inventories; save()
    # All destructive targets resolved and validated above, before any deletion.
    for identity in OWNED.values():
        db.schema('v3').table('learning_objects').delete().eq('video_id',identity).execute()
        db.schema('v3').table('videos').delete().eq('id',identity).execute()
    for identity in concepts:
        assert not rows('learning_objects',concept_id=identity)
        assert rows('concepts',id=identity)[0]['normalized_text']==word
        db.schema('v3').table('concepts').delete().eq('id',identity).execute()
    if user:
        # No access token survived the lost private journal. Revoke by session
        # IDs obtained from the owned user's server-side session list, if SDK
        # cannot offer per-user global signout. User deletion does NOT itself
        # invalidate bearer tokens; record that limitation instead of claiming it.
        assert db.auth.admin.get_user_by_id(user).user.email==f'deeplingo.v6b2f.{NONCE}@example.invalid'
        db.auth.admin.delete_user(user)
        result['auth_token_revocation']='Original token lost; deletion alone is NOT bearer-token invalidation. Owned user no longer exists.'
    removed=[]
    for key,raw in remove_lists:
        removed.append({'id':message(raw)['id'],'count':broker.lrem(key,1,raw)})
    for tag,raw in remove_hashes:
        assert broker.hget('unacked',tag)==raw
        envelope,_,_=json.loads(raw)
        broker.hdel('unacked',tag); broker.zrem('unacked_index',tag)
        removed.append({'id':envelope['headers']['id'],'unacked_removed':True})
    assert not any(rows('videos',id=i) or rows('video_work_intents',video_id=i) for i in OWNED.values())
    assert not any(u.email==f'deeplingo.v6b2f.{NONCE}@example.invalid' for u in db.auth.admin.list_users())
    fingerprints={}
    for name in evidence['fingerprints_before']:
        fingerprints[name]=hashlib.sha256(json.dumps(sorted(rows(name),key=lambda r:r['id']),sort_keys=True).encode()).hexdigest()
    assert fingerprints==evidence['fingerprints_before'], 'Shared fingerprints changed'
    queued=sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k)==b'list')
    assert queued==broker.hlen('unacked')==broker.zcard('unacked_index')==0
    result['cleanup']={'db_residue':0,'auth_residue':0,'queued':0,'unacked':0,'unacked_index':0,
                       'removed_receipts':removed,'shared_fingerprints_unchanged':True,'fingerprints':fingerprints,
                       'no_purge':True,'no_process_killed_by_cleanup':True}
    result['cleanup_status']='PASS'; save(); broker.close()
    print(json.dumps({'cleanup':'PASS','removed_videos':len(OWNED),'removed_concepts':len(concepts),
                      'removed_users':len(users),'removed_receipts':len(removed),'evidence':str(output)}))


if __name__=='__main__':main()
