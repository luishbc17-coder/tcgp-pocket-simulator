"""Bounded, stratified memory and compressed portable JSON (not executable)."""
from collections import Counter, defaultdict
from hashlib import sha256
import gzip, heapq, json, io

MAX_SITUATIONS=100_000
MAX_JSON_BYTES=400_000_000

def read_json(data):
    if data[:2]==b'\x1f\x8b':
        import io
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f: data=f.read(MAX_JSON_BYTES+1)
    if len(data)>MAX_JSON_BYTES: raise ValueError('Arquivo descomprimido excede 400 MB')
    return json.loads(data)

def compressed(obj):
    # Serialize one record at a time to avoid simultaneous full-size JSON str/bytes.
    buf=io.BytesIO()
    def encode(x):return json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()
    with gzip.GzipFile(fileobj=buf,mode='wb',compresslevel=5,mtime=0) as f:
        if not isinstance(obj,dict):f.write(encode(obj))
        else:
            f.write(b'{')
            for i,(k,v) in enumerate(obj.items()):
                if i:f.write(b',')
                f.write(encode(k)+b':')
                if isinstance(v,list):
                    f.write(b'[')
                    for j,x in enumerate(v):
                        if j:f.write(b',')
                        f.write(encode(x))
                    f.write(b']')
                else:f.write(encode(v))
            f.write(b'}')
    return buf.getvalue()

def valid_record(s):
    return isinstance(s,dict) and isinstance(s.get('id'),str) and isinstance(s.get('state'),dict) and isinstance(s.get('alternatives'),list)

def group(s):
    return (str(s.get('session', 'historico')), str(s.get('generation','desconhecida')), str(s.get('deck','?')),str(s.get('decision','?')))

def rank(s):
    # Multi-option decisions outrank single-option records; deterministic random
    # priority within that class. Neither final win nor loss labels action quality.
    n=s.get('alternatives_total',len(s['alternatives']))
    actionable=int(isinstance(n,int) and n>1)
    return (actionable,int(sha256(s['id'].encode()).hexdigest()[:16],16),s['id'])

class BalancedMemory:
    """Online bounded reservoir: protect underrepresented strata, then keep
    higher-priority examples within each stratum. No first-arrival cutoff.
    Group size balancing is approximate, not uniform sampling of all states.
    """
    def __init__(self,limit,records=()):
        self.limit=limit; self.records={};self.groups=defaultdict(list); self.observed=0;self.evicted=0
        for s in records:self.add(s)
    def __len__(self):return len(self.records)
    def add(self,s):
        if not valid_record(s):return False
        self.observed+=1
        if not self.limit or s['id'] in self.records:return False
        g=group(s); h=self.groups[g]; key=rank(s)
        if len(self.records)>=self.limit:
            # Balance counts; replace locally on ties. New strata compete for
            # capacity even if all imported records filled the buffer.
            largest=max(self.groups,key=lambda k:(len(self.groups[k]),k))
            victim=self.groups[largest]
            if len(h)<len(victim)-1 or not h:
                if not victim:return False
            else:
                victim=h;largest=g
                if not victim or key<=victim[0]:return False
            old=heapq.heappop(victim)[2];del self.records[old];self.evicted+=1
            if not victim and largest!=g:del self.groups[largest]
        heapq.heappush(h,key);self.records[s['id']]=s
        return True
    def values(self):return list(self.records.values())
    def summary(self):
        return dict(saved=len(self),evicted=self.evicted,observed=self.observed,
                    by_decision=dict(Counter(str(s.get('decision','?')) for s in self.records.values())),
                    by_session_generation=dict(Counter(f'{s.get("session","historico")} / {s.get("generation","?")}' for s in self.records.values())),
                    by_deck=dict(Counter(str(s.get('deck','?')) for s in self.records.values())),
                    multi_option=sum(rank(s)[0] for s in self.records.values()))
