"""Read-only layered diagnosis of the configured development broker, redacted."""
import argparse
from datetime import UTC,datetime
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import time
from urllib.parse import urlsplit

from app.platform.config import settings
from app.bootstrap.worker import celery_app

ROOT=Path(__file__).resolve().parents[3]


def config(role):
    assert settings.ENVIRONMENT=='development'
    assert urlsplit(settings.SUPABASE_URL).hostname=='sqlcckgdfxyrepqawahn.supabase.co'
    if role=='fastapi': __import__('app.modules.content.api.library')
    from dotenv import dotenv_values
    url=urlsplit(settings.REDIS_URL)
    fingerprint=lambda v:hashlib.sha256(v.encode()).hexdigest() if v else None
    return {'role':role,'environment':settings.ENVIRONMENT,'hostname':url.hostname,
            'port':url.port or 6379,'scheme':url.scheme,'tls_required':url.scheme=='rediss',
            'broker_sha256':fingerprint(settings.REDIS_URL),
            'celery_sha256':fingerprint(celery_app.conf.broker_url),
            'shell_sha256':fingerprint(os.environ.get('REDIS_URL')),
            'dotenv_sha256':fingerprint(dotenv_values(ROOT/'.env').get('REDIS_URL'))}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['config','layers','celery'])
    parser.add_argument('--role',default='harness');args=parser.parse_args()
    result=config(args.role)
    if args.mode=='config':print(json.dumps(result),flush=True);return
    result['started_at']=datetime.now(UTC).isoformat()
    def measure(name,call):
        start=time.monotonic()
        try:result[name]={'ok':True,'result':call()}
        except Exception as exc:
            result[name]={'ok':False,'error_type':type(exc).__name__,'errno':getattr(exc,'errno',None),
                          'cause_type':type(exc.__cause__).__name__ if exc.__cause__ else None}
        result[name]['seconds']=round(time.monotonic()-start,3)
        print(json.dumps({'layer':name,**result[name]}),flush=True)
    if args.mode=='celery':
        print(json.dumps({'config':result,'connection_started':True}),flush=True)
        def connect():
            with celery_app.connection_for_write() as connection:
                connection.ensure_connection(max_retries=0,timeout=6)
                return connection.connected
        measure('celery_connection',connect)
        return
    host,port=result['hostname'],result['port']
    measure('dns',lambda:sorted({r[4][0] for r in socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)}))
    def tcp():
        with socket.create_connection((host,port),timeout=5) as connection:return True
    measure('tcp',tcp)
    if result['tls_required']:
        def tls():
            with socket.create_connection((host,port),timeout=5) as connection:
                with ssl.create_default_context().wrap_socket(connection,server_hostname=host) as secure:
                    return {'version':secure.version(),'certificate_verified':True}
        measure('tls',tls)
    else:result['tls']={'required':False,'tested':False}
    from redis import Redis
    broker=Redis.from_url(settings.REDIS_URL,socket_connect_timeout=5,socket_timeout=5,retry_on_timeout=False)
    measure('redis_ping',broker.ping)
    result['versions']={p:version(p) for p in ['celery','kombu','redis','httpx','supabase']}
    from kombu.transport.redis import Channel
    result['producer_policy']={k:celery_app.conf.get(k) for k in ['broker_connection_timeout',
        'broker_connection_retry','broker_connection_retry_on_startup','broker_connection_max_retries',
        'task_publish_retry','task_publish_retry_policy','broker_transport_options','broker_pool_limit']}
    result['transport_defaults']={k:getattr(Channel,k,None) for k in ['socket_timeout','socket_connect_timeout','retry_on_timeout']}
    roles=[]
    for role in ['fastapi','worker','beat','harness']:
        child=subprocess.run([sys.executable,'-m','scripts.content.qualification.diagnose_broker_v6b2er','config','--role',role],
            cwd=ROOT,capture_output=True,text=True,timeout=20)
        assert child.returncode==0
        roles.append(json.loads(child.stdout))
    result['configuration_probes']=roles
    result['configuration_equal']=len({r['broker_sha256'] for r in roles})==1
    result['finished_at']=datetime.now(UTC).isoformat()
    path=ROOT/'docs/architecture/backend/broker-diagnosis-v6b2er.json'
    path.write_text(json.dumps(result,indent=2))
    print(json.dumps({'evidence':str(path),'redis_ping':result['redis_ping']}),flush=True)


if __name__=='__main__':main()
