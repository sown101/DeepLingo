"""Read-only Supabase transport/proxy timings, no keys or response bodies."""
import json
import os
import socket
import ssl
import time
from urllib.parse import urlsplit
import httpx
from app.platform.config import settings
from scripts.content.qualification.diagnose_broker_v6b2er import ROOT, config


def main():
    config('http_probe')
    host=urlsplit(settings.SUPABASE_URL).hostname
    result={'hostname':host,'proxies':[],'probes':[]}
    for key in ['HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','http_proxy','https_proxy','all_proxy']:
        value=os.environ.get(key)
        if value:
            parsed=urlsplit(value)
            result['proxies'].append({'name':key,'hostname':parsed.hostname,'port':parsed.port,'scheme':parsed.scheme})
    result['no_proxy_present']=bool(os.environ.get('NO_PROXY') or os.environ.get('no_proxy'))
    for trust in [True,False]:
        start=time.monotonic();probe={'trust_env':trust}
        try:
            response=httpx.get(settings.SUPABASE_URL+'/auth/v1/health',headers={'apikey':settings.SUPABASE_KEY},timeout=5,trust_env=trust)
            probe['status']=response.status_code
        except Exception as exc:probe['error_type']=type(exc).__name__
        probe['seconds']=round(time.monotonic()-start,3);result['probes'].append(probe)
    path=ROOT/'docs/architecture/backend/http-network-v6b2er.json'
    path.write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)


if __name__=='__main__':main()
