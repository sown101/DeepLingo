"""Read-only same-endpoint handshake timing; never records AUTH arguments."""
from datetime import UTC,datetime
import json
import socket
import ssl
import time
from urllib.parse import urlsplit
from redis import Redis
from redis.connection import Connection
from scripts.content.qualification.diagnose_broker_v6b2er import ROOT, config
from app.platform.config import settings


def main():
    result={'config':config('protocol_probe'),'started_at':datetime.now(UTC).isoformat(),'commands':[]}
    host,port=result['config']['hostname'],result['config']['port']
    start=time.monotonic()
    try:
        with socket.create_connection((host,port),timeout=5) as connection:
            connection.sendall(b'*1\r\n$4\r\nPING\r\n')
            answer=connection.recv(256)
            result['unauthenticated_ping']={'response_category':
                'NOAUTH' if b'NOAUTH' in answer else 'PONG' if answer.startswith(b'+PONG')
                else 'connection_closed' if not answer else 'other_redacted_response'}
    except Exception as exc:result['unauthenticated_ping']={'error_type':type(exc).__name__}
    result['unauthenticated_ping']['seconds']=round(time.monotonic()-start,3)
    start=time.monotonic()
    try:
        with socket.create_connection((host,port),timeout=5) as connection:
            with ssl.create_default_context().wrap_socket(connection,server_hostname=host) as secure:
                result['same_endpoint_tls_probe']={'ok':True,'version':secure.version(),'certificate_verified':True}
    except Exception as exc:result['same_endpoint_tls_probe']={'ok':False,'error_type':type(exc).__name__}
    result['same_endpoint_tls_probe']['seconds']=round(time.monotonic()-start,3)
    class Traced(Connection):
        def send_command(self,*args,**kwargs):
            command=args[0].decode() if isinstance(args[0],bytes) else str(args[0])
            result['commands'].append({'command':command,'at':datetime.now(UTC).isoformat()})
            return super().send_command(*args,**kwargs)
        def read_response(self,*args,**kwargs):
            start=time.monotonic()
            try:answer=super().read_response(*args,**kwargs)
            except Exception as exc:
                result['commands'].append({'read_error_type':type(exc).__name__,'seconds':round(time.monotonic()-start,3)})
                raise
            result['commands'].append({'read_returned':True,'seconds':round(time.monotonic()-start,3)})
            return answer
    try:
        broker=Redis.from_url(settings.REDIS_URL,connection_class=Traced,socket_timeout=5,socket_connect_timeout=5,retry_on_timeout=False)
        result['authenticated_ping']=broker.ping()
    except Exception as exc:result['authenticated_ping_error_type']=type(exc).__name__
    path=ROOT/'docs/architecture/backend/redis-handshake-v6b2er.json'
    path.write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)


if __name__=='__main__':main()
