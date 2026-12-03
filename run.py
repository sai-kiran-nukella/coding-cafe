"""Production: python run.py. Hot reload: npm ci --prefix web; python run.py --dev."""
import argparse,os,signal,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
 p=argparse.ArgumentParser();p.add_argument('--dev',action='store_true');p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=8001);p.add_argument('--frontend-port',type=int,default=3000);args=p.parse_args();os.chdir(ROOT)
 os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('OMP_NUM_THREADS','1')
 children=[]
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
 try:
  if args.dev:
   npm='npm.cmd' if os.name=='nt' else 'npm'
   if not (ROOT/'web/node_modules/vite').exists():p.error('Run npm ci --prefix web first.')
   os.environ['PRIC¸EWISE_BACKEND_URL']=f'http://127.0.0.1:{args.port}'
   children.append(subprocess.Popen([npm,'run','dev','--','--port',str(args.frontend_port)],cwd=ROOT/'web',start_new_session=os.name!='nt'))
  elif not (ROOT/'web/dist/index.html').exists():p.error('Build first: npm ci --prefix web && npm run build --prefix web')
  command=[sys.executable,'-m','uvicorn','backend.app:app','--host',args.host,'--port',str(args.port)]
  if args.dev:command+=['--reload']
  backend=subprocess.Popen(command);children.append(backend)
  while True:
   try:return backend.wait(timeout=.5)
   except subprocess.TimeoutExpired:
    if args.dev and children[0].poll() is not None:return children[0].returncode or 1
 except KeyboardInterrupt:return 0
 finally:
  for child in reversed(children):
   if child.poll() is None:
    if args.dev and os.name!='nt' and child is children[0]:os.killpg(child.pid,signal.SIGTERM)
    else:child.terminate()
  for child in reversed(children):
   try:child.wait(timeout=8)
   except subprocess.TimeoutExpired:child.kill();child.wait()
if __name__=='__main__':raise SystemExit(main())
