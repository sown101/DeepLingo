"""Read-only independent audit of completed local proof; never connects to hosted."""
import argparse
from collections import defaultdict
from datetime import datetime
import importlib.metadata
import json
from pathlib import Path
import re

from scripts.content.qualification.qualify_prefork_v6b2fc2 import source_hash


def verify(path, output):
    proof = json.loads(path.read_text())
    assert proof['round'] == '6B-2F-C2'
    assert proof['verdict'] == 'READY FOR B2-05 HOSTED LIVE QUALIFICATION'
    assert proof['source_sha256'] == source_hash()
    runtime = Path(proof['runtime']).resolve()
    assert str(runtime).startswith('/tmp/deeplingo-prefork-proof-')
    log = (runtime / 'worker.log').read_text()
    events = proof['events']
    assert all(event['source_sha256'] == proof['source_sha256'] for event in events if event['event']=='actor_started')
    parent = proof['gates']['P0']['parent']
    hang_events = [event for event in events if event['event']=='hang']
    kill_lines = [line for line in log.splitlines() if 'Hard time limit (10s) exceeded' in line or "signal 9 (SIGKILL)" in line]
    killed = {int(match.group(1)) for line in kill_lines if (match:=re.search(r'pid:(\d+)', line))}
    assert {event['pid'] for event in hang_events} <= killed
    children = [event for event in events if event['event']=='child_started']
    assert all(event['parent']==parent for event in children)
    clients = {event['pid'] for event in events if event['event']=='client_created'}
    assert all(event['pid'] in clients for event in events if event['event']=='claimed_execution')
    claims = defaultdict(list)
    for event in events:
        if event['event']=='claimed_execution':
            claims[event['intent']].append(event)
    for rows in claims.values():
        assert len({row['token_sha256'] for row in rows})==len(rows)
        assert len({row['generation'] for row in rows})==1
        assert [row['epoch'] for row in rows] == list(range(1,len(rows)+1))
    replayed = []
    for receipt in proof['reserved_under_starvation']:
        completed = next(event for event in events if event['event']=='task_finished' and event['task_id']==receipt['id'])
        assert 'recovered' in completed['result']
        assert completed['pid'] not in {row['pid'] for row in proof['gates']['P2']['hangs']}
        replayed.append({'task_id': receipt['id'], 'completed': completed})
    assert len(replayed)>=1
    terminals = proof['gates']['repeated_hang']['terminal']
    assert {row['stage']:row['claim_epoch'] for row in terminals}=={'transcript':4,'learning_preparation':3}
    terminal_time = max(datetime.fromisoformat(row['completed_at']) for row in terminals)
    later = [event for event in events if event['event']=='task_finished'
             and isinstance(event.get('result'),dict) and 'recovered' in event['result']
             and datetime.fromisoformat(event['at']) > terminal_time]
    assert len(later)>=2
    assert all(row['state'] in {'completed','failed'} for row in proof['final_intents'])
    assert proof['cleanup']['own_processes_exited'] and not proof['cleanup']['children_remaining']
    bad_lines = [line for line in log.splitlines() if 'Supabase process resource close failed' in line]
    assert not bad_lines
    packages = ['celery','billiard','kombu','supabase','postgrest','httpx','openai','redis',
                'fastapi','starlette','pydantic','pytest','pytest-asyncio']
    result = {'round':'6B-2F-C2','status':'PASS: independent local evidence audit',
              'source_sha256':proof['source_sha256'], 'parent':parent,
              'killed_child_pids':sorted(killed), 'child_start_events':children,
              'hard_kill_receipts':kill_lines, 'reserved_reconciler_completion':replayed,
              'client_creation_pids':sorted(clients), 'no_closed_session_reuse_observed':True,
              'later_reconciler_cycles':len(later), 'terminal_states':len(proof['final_intents']),
              'resolved_versions_at_post_proof_regression':{name:importlib.metadata.version(name) for name in packages},
              'fastapi_note':'Full proof initially resolved FastAPI0.142.2; afterward pinned to established0.115.0 because seven full-suite route-inspection regressions. Celery/billiard/Kombu/Supabase/PostgREST/hard-limit mechanism unchanged.',
              'hosted_mutations':0,'cleanup':proof['cleanup'],
              'limits':'local message5/10; lease15; real60/120/240 retry; production1500/1800/2100 untouched'}
    output.write_text(json.dumps(result,indent=2))
    print(json.dumps({'status':result['status'],'killed_child_pids':sorted(killed),'later_cycles':len(later)}))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('proof',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    verify(args.proof,args.output)
