"""Outer durable exit ledger: ONLY authorized remaining development B2-05."""
import argparse
import json
import os
import subprocess
import threading
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, ROOT, now, redact


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorized-development-remaining-b205',action='store_true',required=True)
    parser.parse_args()
    if os.name!='nt':raise SystemExit('Windows outer launcher required')
    run=Run.create(scope='authorized-development')
    linux_dir='/mnt/d/DeepLingo/backend/.qualification_runs/'+run.manifest['run_id']
    command=['wsl','-d','Ubuntu','--','env','B205_DURABLE_RUN='+linux_dir,
        '/var/tmp/deeplingo-prefork-v6b2fc2-env/bin/python','-m','scripts.content.qualification.qualify_hosted_prefork_v6b2f',
        'proof','--authorized-development','--remaining-only','--output',
        '/mnt/d/DeepLingo/backend/docs/architecture/backend/remaining-b205-hosted-live.json']
    paths={n:run.directory/f'wsl-launcher.{n}.log' for n in ['stdout','stderr']}
    child=subprocess.Popen(command,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    run.event('process_started',component='wsl-launcher',pid=child.pid,ppid=os.getpid(),start_time=now())
    def drain(name,pipe):
        written=0
        with paths[name].open('ab') as stream:
            for line in iter(pipe.readline,b''):
                safe=(now()+' '+redact(line.decode(errors='replace'))).encode()
                amount=min(len(safe),max(0,1024*1024-written))
                if amount:stream.write(safe[:amount]);stream.flush();os.fsync(stream.fileno());written+=amount
        pipe.close()
    threads=[threading.Thread(target=drain,args=(name,pipe)) for name,pipe in [('stdout',child.stdout),('stderr',child.stderr)]]
    for thread in threads:thread.start()
    code=child.wait()
    for thread in threads:thread.join()
    run.event('process_exited',component='wsl-launcher',pid=child.pid,exit_time=now(),exit_code=code,signal=None,expected=code==0)
    print(json.dumps({'run_id':run.manifest['run_id'],'exit_code':code,'private_directory':str(run.directory)}))
    raise SystemExit(code)


if __name__=='__main__':main()
