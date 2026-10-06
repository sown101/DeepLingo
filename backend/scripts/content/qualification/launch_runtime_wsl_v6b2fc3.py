"""Windows-owned outer exit ledger. Local C3 only; cannot launch hosted gates."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import threading
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, ROOT, now, redact


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local-only',action='store_true',required=True)
    parser.add_argument('--pg-runtime',required=True)
    parser.add_argument('--redis-binary',required=True)
    args=parser.parse_args()
    if os.name!='nt':raise SystemExit('Use Windows outer launcher')
    if not args.pg_runtime.startswith('/tmp/deeplingo-2ec-pg.') or not args.redis_binary.startswith('/tmp/deeplingo-prefork-redis.'):
        raise SystemExit('Local fixture runtime required')
    run=Run.create()
    linux_dir='/mnt/d/DeepLingo/backend/.qualification_runs/'+run.manifest['run_id']
    # No host/service changes or user-session settings. Outer process survives
    # Linux VM exit and flushes WSL returncode even when Linux cannot journal.
    command=['wsl','-d','Ubuntu','--','/var/tmp/deeplingo-prefork-v6b2fc2-env/bin/python',
        '-m','scripts.content.qualification.qualify_runtime_v6b2fc3','proof',linux_dir,
        '--pg-runtime',args.pg_runtime,'--redis-binary',args.redis_binary]
    paths={n:run.directory/f'wsl-launcher.{n}.log' for n in ['stdout','stderr']}
    child=subprocess.Popen(command,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    run.own('process',child.pid,component='wsl-launcher',identity={'pid':child.pid,'ppid':os.getpid()})
    run.event('process_started',component='wsl-launcher',pid=child.pid,ppid=os.getpid(),start_time=now(),
              stdout=str(paths['stdout']),stderr=str(paths['stderr']))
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
    run.event('process_exited',component='wsl-launcher',pid=child.pid,exit_time=now(),exit_code=code,
              signal=None,expected=code==0,stdout=str(paths['stdout']),stderr=str(paths['stderr']))
    print(json.dumps({'exit_code':code,'run_id':run.manifest['run_id'],'persistent_directory':str(run.directory)}))
    raise SystemExit(code)


if __name__=='__main__':main()
