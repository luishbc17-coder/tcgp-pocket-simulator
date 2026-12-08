"""Bounded, resumable action-lab execution. Parent alone writes durable local results.
Worker processes receive only compiled cards and small task chunks, never the memory.
Portable checkpoints contain JSON data, not executable pickle or database files.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import monotonic
import gzip, io, json, math, os, sqlite3, subprocess, sys, tempfile
from queue import Queue, Empty
from threading import Thread

VERSION='0.9.23.2'
CHECKPOINT_SCHEMA=1
CASE_CHUNK=16
BENCH_CHUNK=64
MAX_CHECKPOINT_BYTES=160_000_000

class Paused(Exception):
    """An intentional return to the interface, with completed chunks committed."""


def _read(path):
    try:return Path(path).read_text().strip()
    except (OSError,ValueError):return ''


def resources():
    cpu=os.cpu_count() or 1
    if hasattr(os,'sched_getaffinity'):cpu=min(cpu,len(os.sched_getaffinity(0)))
    raw=_read('/sys/fs/cgroup/cpu.max').split()
    try:
        if len(raw)==2 and raw[0]!='max':cpu=min(cpu,max(1,int(int(raw[0])/int(raw[1]))))
        elif _read('/sys/fs/cgroup/cpu/cpu.cfs_quota_us'):
            q=int(_read('/sys/fs/cgroup/cpu/cpu.cfs_quota_us'));period=int(_read('/sys/fs/cgroup/cpu/cpu.cfs_period_us'))
            if q>0:cpu=min(cpu,max(1,q//period))
    except (ValueError,ZeroDivisionError):pass
    limit=None;used=None
    for root,lf,uf in [('/sys/fs/cgroup/','memory.max','memory.current'),('/sys/fs/cgroup/memory/','memory.limit_in_bytes','memory.usage_in_bytes')]:
        try:
            n=int(_read(root+lf));u=int(_read(root+uf))
            if 0<n<2**60:limit=n;used=u;break
        except ValueError:pass
    # Conservative worker reservation; not a promise against OOM. A worker
    # only loads decks and the engine, but the parent also needs RAM for export.
    available=max(0,limit-used) if limit is not None else None
    cap=min(8,cpu)
    if available is not None:cap=min(cap,max(1,int((available-256*2**20)//(192*2**20))))
    return dict(cpu=cpu,memory_limit=limit,memory_used=used,worker_cap=max(1,cap))


def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def fingerprint(memory):
    # Avoid a second enormous string/bytes allocation for 100,000 observations.
    h=sha256()
    for k,v in sorted(memory.items()):
        h.update(canonical(k).encode()+b':')
        if isinstance(v,list):
            h.update(b'[')
            for x in v:h.update(canonical(x).encode()+b'\n')
            h.update(b']')
        else:h.update(canonical(v).encode())
        h.update(b'\n')
    return h.hexdigest()


def worker_context(compiled,line,pool):
    return dict(compiled={k:[asdict(c) for c in cards] for k,cards in compiled.items()},line=line,zones={k:d['energy_types'] for k,d in pool.items()})


def make_manifest(memory,config,context):
    return dict(schema=CHECKPOINT_SCHEMA,version=VERSION,memory_sha256=fingerprint(memory),config=config,catalog_sha256=sha256(canonical(context).encode()).hexdigest())


class Store:
    def __init__(self,path=None):
        if path is None:
            fd,path=tempfile.mkstemp(prefix='tcg_action_',suffix='.sqlite3');os.close(fd)
        self.path=str(path)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS manifest (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, result TEXT NOT NULL, seconds REAL NOT NULL)')
    def connect(self):
        # Connection context commits; explicitly close in callers via wrapper below.
        return _Connection(self.path)
    def manifest(self):
        with self.connect() as db:r=db.execute('SELECT data FROM manifest WHERE id=1').fetchone()
        return json.loads(r[0]) if r else None
    def bind(self,manifest):
        old=self.manifest()
        if old is not None and old!=manifest:raise ValueError('Checkpoint incompatível: memória original, listas, sementes, catálogo ou configuração foram alterados. Importe a memória original e restaure a configuração.')
        if old is None:
            with self.connect() as db:db.execute('INSERT INTO manifest VALUES (1,?)',(canonical(manifest),))
    def get(self,key):
        with self.connect() as db:r=db.execute('SELECT result FROM tasks WHERE id=?',(key,)).fetchone()
        return json.loads(r[0]) if r else None
    def put(self,key,result,seconds):
        with self.connect() as db:db.execute('INSERT INTO tasks VALUES (?,?,?)',(key,canonical(result),float(seconds)))
    def stats(self):
        with self.connect() as db:
            rows=db.execute('SELECT id,seconds FROM tasks').fetchall()
        return dict(chunks=len(rows),sum_chunk_seconds=round(sum(r[1] for r in rows),3),by_stage={s:sum(k.startswith(s+':') for k,_ in rows) for s in ('collect','fit','holdout','champion','selection')})
    def export(self):
        manifest=self.manifest()
        if manifest is None:raise ValueError('Nenhum experimento iniciado')
        buf=io.BytesIO()
        with gzip.GzipFile(fileobj=buf,mode='wb',compresslevel=4,mtime=0) as gz:
            gz.write(b'{"kind":"action_checkpoint","manifest":');gz.write(canonical(manifest).encode());gz.write(b',"tasks":[')
            with self.connect() as db:
                for i,(k,r,s) in enumerate(db.execute('SELECT id,result,seconds FROM tasks ORDER BY id')):
                    if i:gz.write(b',')
                    gz.write(b'['+canonical(k).encode()+b','+r.encode()+b','+canonical(s).encode()+b']')
            gz.write(b']}')
        return buf.getvalue()
    @classmethod
    def restore(cls,data):
        # No pickle/SQL from uploads. Import own trusted checkpoint only;
        # it is not a signed proof that results were actually simulated.
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as gz:raw=gz.read(MAX_CHECKPOINT_BYTES+1)
        if len(raw)>MAX_CHECKPOINT_BYTES:raise ValueError('Checkpoint excede limite de 160 MB descomprimidos')
        obj=json.loads(raw);del raw
        m=obj.get('manifest',{});tasks=obj.get('tasks')
        if obj.get('kind')!='action_checkpoint' or m.get('schema')!=CHECKPOINT_SCHEMA or m.get('version')!=VERSION or not isinstance(m.get('config'),dict) or not isinstance(tasks,list) or len(tasks)>20_000:raise ValueError('Checkpoint incompatível')
        st=cls()
        try:
            st.bind(m)
            with st.connect() as db:
                for row in tasks:
                    if not isinstance(row,list) or len(row)!=3:raise ValueError('Registro de checkpoint inválido')
                    k,r,s=row
                    if not isinstance(k,str) or len(k)>120 or k.split(':')[0] not in ('collect','fit','holdout','champion','selection') or not isinstance(r,(dict,list)) or type(s) not in (int,float) or not math.isfinite(s) or s<0:raise ValueError('Registro de checkpoint inválido')
                    db.execute('INSERT INTO tasks VALUES (?,?,?)',(k,canonical(r),s))
            return st
        except BaseException:
            st.delete();raise
    def delete(self):
        Path(self.path).unlink(missing_ok=True)


class _Connection:
    def __init__(self,path):self.db=sqlite3.connect(path,timeout=30)
    def __enter__(self):self.db.execute('PRAGMA synchronous=FULL');return self.db
    def __exit__(self,*exc):
        try:return self.db.__exit__(*exc)
        finally:self.db.close()


class Worker:
    """Reusable isolated interpreter; stdout is a newline-delimited JSON protocol."""
    def __init__(self):
        path=Path(__file__).resolve().parent
        self.proc=subprocess.Popen([sys.executable,'-u','-m','action_worker'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=None,cwd=path,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1'})
        self.responses=Queue()
        def read():
            try:
                for line in self.proc.stdout:self.responses.put(line)
            finally:self.responses.put(None)
        self.reader=Thread(target=read,daemon=True);self.reader.start()
    def task(self,stage,context,task):
        start=monotonic()
        try:
            self.proc.stdin.write(canonical(dict(stage=stage,context=context,task=task)).encode()+b'\n');self.proc.stdin.flush()
            raw=self.responses.get(timeout=180)
        except Empty:
            self.close();raise RuntimeError('Processo excedeu 180 s em um lote; retome com o checkpoint.')
        if raw is None:raise RuntimeError(f'Processo de simulação interrompido (código {self.proc.poll()}).')
        r=json.loads(raw)
        if 'error' in r:raise RuntimeError(r['error'])
        return r['result'],monotonic()-start
    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
        self.reader.join(timeout=1)
        self.proc.stdin.close();self.proc.stdout.close()


class Execution:
    def __init__(self,store,workers=1,seconds=None,max_chunks=None):
        self.store=store;self.workers=max(1,min(int(workers),resources()['worker_cap']));self.seconds=seconds;self.max_chunks=max_chunks
        self.started=monotonic();self.new_chunks=0;self.cached_chunks=0;self.new_games=0;self.cached_games=0;self.pool=[]
    def close(self):
        for w in self.pool:w.close()
        self.pool=[]
    def _check(self):
        if self.new_chunks and ((self.seconds is not None and monotonic()-self.started>=self.seconds) or (self.max_chunks is not None and self.new_chunks>=self.max_chunks)):raise Paused('Lote concluído; checkpoint disponível.')
    @staticmethod
    def games(stage,result):
        return sum(r['runs_attempted'] for r in result) if stage=='collect' else result['attempted'] if stage in ('holdout','champion','selection') else 0
    def _key(self,stage,task):return stage+':'+sha256(canonical(task).encode()).hexdigest()
    def value(self,stage,task,fn):
        key=self._key(stage,task);r=self.store.get(key)
        if r is not None:self.cached_chunks+=1;return r
        self._check();start=monotonic();r=fn();self.store.put(key,r,monotonic()-start);self.new_chunks+=1;return r
    def run(self,stage,context,tasks):
        """Commit each finished chunk, yield in original order; bounded in-flight work."""
        from action_worker import execute
        i=0
        while i<len(tasks):
            key=self._key(stage,tasks[i]);cached=self.store.get(key)
            if cached is not None:
                self.cached_chunks+=1;self.cached_games+=self.games(stage,cached);i+=1;yield cached;continue
            self._check()
            width=self.workers
            if self.max_chunks is not None:width=min(width,self.max_chunks-self.new_chunks)
            group=[]
            for j in range(i,min(i+width,len(tasks))):
                k=self._key(stage,tasks[j])
                if self.store.get(k) is not None:break
                group.append((k,tasks[j]))
            results={}
            if len(group)==1:
                k,t=group[0];start=monotonic();r=execute(stage,context,t);self.store.put(k,r,monotonic()-start);self.new_chunks+=1;self.new_games+=self.games(stage,r);results[k]=r
            else:
                # Threads only orchestrate external CPU processes, never simulate.
                while len(self.pool)<len(group):self.pool.append(Worker())
                with ThreadPoolExecutor(max_workers=len(group)) as ex:
                    fs={ex.submit(w.task,stage,context,t):k for w,(k,t) in zip(self.pool,group)};failure=None
                    for f in as_completed(fs):
                        k=fs[f]
                        try:r,sec=f.result();self.store.put(k,r,sec);self.new_chunks+=1;self.new_games+=self.games(stage,r);results[k]=r
                        except Exception as e:failure=e
                    if failure:raise failure
            for k,_ in group:i+=1;yield results[k]
    def stats(self):
        elapsed=monotonic()-self.started
        return dict(self.store.stats(),workers=self.workers,new_chunks=self.new_chunks,cached_chunks=self.cached_chunks,new_games=self.new_games,cached_games=self.cached_games,slice_seconds=round(elapsed,3),new_games_per_second=round(self.new_games/max(elapsed,.001),2))
