"""Persistent, provenance-checked experience archive.

Data-only branch, not production. Training and evaluation namespaces are
deliberately incompatible. Paired advantage labels and historical terminal
value labels must NEVER be combined as if they had the same meaning.
"""
from collections import Counter
from pathlib import Path,PurePosixPath
import argparse
import gzip
import hashlib
import json
import numpy as np
from tools.analysis300 import (REFERENCE,TRAIN_START,VAL_START,VAL_N,
    train_jobs,observations)
from tools.teach300 import VERSION,TRAINABLE,THRESHOLD,fit

BRANCH="memory/experience-v1"
SCHEMA=1
RUNS={190:52375231201,195:52377587949,215:52404739514,260:52454327448,
      265:52477742207,270:52478329790,275:52518903434,280:52538029681,
      285:52544916964,290:52546194295,295:52554333644,300:52558470587}
LEGACY={195:35,215:65,260:225}
RESERVED=[(400_000_000,400_100_000),(452_000_000,452_040_000),(VAL_START,VAL_START+VAL_N)]
C260="b2ea869236d4d138172a98e1493d9891e5e1b2aa3fb25cb3b7f8442f8ade0f6b"


def sha(data):return hashlib.sha256(data).hexdigest()
def dump(obj):return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
def read_json(p):return json.loads(p.read_bytes())


def safe(root,relative):
    p=PurePosixPath(relative)
    if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] not in ("training","diagnostics","evaluation","models"):
        raise ValueError("Invalid archive path")
    path=root.joinpath(*p.parts)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Archive path escapes root")
    return path


def artifact(raw,stage,name,filename):
    p=raw/str(stage)/name/filename
    if not p.is_file():raise ValueError(f"Missing artifact {stage}/{name}/{filename}")
    return p


def add(root,manifest,source,relative,role,stage,run=None,compress=False,artifact_name=None,source_file=None):
    target=safe(root,relative)
    if target.exists() or any(x["path"]==relative for x in manifest["files"]):
        raise ValueError(f"Refusing to overwrite {relative}")
    data=source.read_bytes()
    stored=gzip.compress(data,compresslevel=6,mtime=0) if compress else data
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(stored)
    item=dict(path=relative,role=role,stage=stage,source_run=run or RUNS[stage],
              source_artifact=artifact_name or source.parent.name,source_file=source_file or source.name,
              raw_sha256=sha(data),sha256=sha(stored),bytes=len(stored),encoding="gzip" if compress else "raw")
    manifest["files"].append(item)
    return item


def verified(root,item,raw=True):
    data=safe(root,item["path"]).read_bytes()
    if len(data)!=item["bytes"] or sha(data)!=item["sha256"]:
        raise ValueError(f"Archive checksum mismatch: {item['path']}")
    if not raw:return data
    if item["encoding"]=="gzip":data=gzip.decompress(data)
    elif item["encoding"]!="raw":raise ValueError("Unknown encoding")
    if sha(data)!=item["raw_sha256"]:raise ValueError("Decoded checksum mismatch")
    return data


def manifest_at(root):
    d=read_json(root/"manifest.json")
    if d["schema"]!=SCHEMA or d["branch"]!=BRANCH or d["promoted"]:
        raise ValueError("Unsupported archive manifest")
    paths=[x["path"] for x in d["files"]]
    if len(paths)!=len(set(paths)):raise ValueError("Duplicate archive path")
    return d


def write_manifest(root,m):
    m["files"].sort(key=lambda x:x["path"])
    p=root/"manifest.json.tmp"
    p.write_bytes(dump(m))
    p.replace(root/"manifest.json")


def checkpoint(raw,root,m,stage,art,filename):
    p=artifact(raw,stage,art,filename)
    d=read_json(p)
    model=d.get("network")
    if stage in (195,215,260):
        arrays=[np.asarray(x,dtype=float) for x in model]
        if [a.shape for a in arrays]!=[(66,32),(32,),(32,),(1,)] or not all(np.isfinite(a).all() for a in arrays):
            raise ValueError(f"Invalid model {filename}")
    if d.get("promoted") is not False:raise ValueError("Checkpoint promotion not permitted")
    add(root,m,p,"models/"+filename,"checkpoint",stage)
    return d


def legacy(raw,root,m,stage,model,stage_count):
    blocks={}
    # Each source artifact is isolated in its own directory by gh run download.
    for p in (raw/str(stage)).glob("*/part-*.npz"):
        if stage==260 and not p.parent.name.startswith("samples260-"):continue
        if stage!=260 and not p.parent.name.startswith("part-"):continue
        w=int(p.stem.split("-")[-1])
        if w in blocks:raise ValueError("Duplicate legacy worker")
        blocks[w]=p
    if set(blocks)!=set(range(stage_count)):raise ValueError(f"Incomplete legacy workers {stage}: {len(blocks)}/{stage_count}")
    total=0
    parents={}
    for w,p in sorted(blocks.items()):
        with np.load(p,allow_pickle=False) as a:
            data=a["data"]
            if (int(a["worker"])!=w or str(a["signature"])!=model["signature"] or
                data.ndim!=2 or data.shape[1]!=67 or not len(data) or not np.isfinite(data).all()
                or not np.isin(data[:,-1],[0,.5,1]).all()):
                raise ValueError(f"Invalid legacy samples {stage}/{w}")
            if stage==260:
                if a["scores"].shape!=(100,3) or not np.isfinite(a["scores"]).all():raise ValueError("Invalid legacy score table")
                start=max(k for k in (0,25,50,100,150,190) if k<=w)
                parent=str(a["parent"])
                if parents.setdefault(start,parent)!=parent:raise ValueError("Legacy parent mismatch")
                expected=read_json(root/"models"/("candidate215.json" if start==0 else f"candidate260-{start}.json"))
                if parent!=sha(json.dumps(expected,sort_keys=True).encode()):raise ValueError("Legacy parent checkpoint mismatch")
            elif int(a["games"])!=20000:raise ValueError("Legacy game count mismatch")
            total+=len(data)
        add(root,m,p,f"training/terminal-v1/{stage}/part-{w:03d}.npz","train_terminal",stage)
    expected=model["new_samples" if stage==260 else "samples"]
    if total!=expected:raise ValueError(f"Legacy sample count mismatch {stage}: {total}/{expected}")
    m["terminal_runs"].append(dict(stage=stage,run=RUNS[stage],schema="terminal-value-66-v1",
        games=stage_count*20000,samples=total,workers=stage_count,train_roster=model["train"],
        signature=model["signature"],label="terminal outcome of selected action, not paired advantage"))


def check_paired_rows(rows,lo,hi,roster,reference):
    if reference!=REFERENCE or len(roster)!=96 or len(set(roster))!=96:
        raise ValueError("Incompatible paired reference/roster")
    if [r["seed"] for r in rows]!=list(range(lo,hi)):
        raise ValueError("Paired seeds missing, duplicated or out of order")
    a,b,c=observations(rows)
    return dict(fit={k:len(v) for k,v in a.items()},development={k:len(v) for k,v in b.items()},
                families={k:dict(v) for k,v in c.items()},
                alternatives=sum(v["alternatives"] for v in c.values()))


def ingest_paired(root,m,paths,run,stage,lo,hi,expected_roster,initial=False):
    if any(x["run"]==run for x in m["paired_runs"]):raise ValueError("Duplicate paired source run")
    if any(max(lo,a)<min(hi,b) for a,b in m["reserved_ranges"]):
        raise ValueError("Training seeds overlap evaluation")
    if any(max(lo,x["seed_start"])<min(hi,x["seed_stop"]) for x in m["paired_runs"]):
        raise ValueError("Duplicate paired experience seed range")
    if expected_roster!=m["paired_roster"]:
        raise ValueError("Paired roster differs from frozen training roster")
    rows=[]
    for w,p in enumerate(paths):
        d=read_json(p)
        if d["reference"]!=REFERENCE or d["train"]!=expected_roster:
            raise ValueError("Ineligible paired training data")
        if initial:
            exp=[s for _,_,_,ss in train_jobs(w) for s in ss]
            if [r["seed"] for r in d["rows"]]!=exp:raise ValueError("Original paired shard mismatch")
        rows+=d["rows"]
    if initial and sum(r["plain_check"] for r in rows)!=240:
        raise ValueError("Missing uninstrumented reference comparisons")
    summary=check_paired_rows(rows,lo,hi,expected_roster,REFERENCE)
    files=[]
    for w,p in enumerate(paths):
        item=add(root,m,p,f"training/paired-v1/{run}/part-{w:03d}.json.gz",
                 "train_paired",stage,run=run,compress=True)
        files.append(item["path"])
    m["paired_runs"].append(dict(run=run,stage=stage,reference=REFERENCE,
        schema="paired-advantage-45x19-v1",seed_start=lo,seed_stop=hi,baseline_games=len(rows),
        partition_rule="seed % 5 == 0 is development-only",files=files,**summary))


def paired_examples(root):
    """Load only eligible paired data. Returns independent fit/dev sets."""
    m=manifest_at(root)
    items={x["path"]:x for x in m["files"]}
    fitrows={k:[] for k in TRAINABLE}
    devrows={k:[] for k in TRAINABLE}
    seen=set()
    for run in m["paired_runs"]:
        rows=[]
        if run["reference"]!=REFERENCE or run["schema"]!="paired-advantage-45x19-v1":
            raise ValueError("Incompatible paired run")
        for rel in run["files"]:
            item=items[rel]
            if item["role"]!="train_paired" or not rel.startswith("training/paired-v1/") or item["source_run"]!=run["run"]:
                raise ValueError("Non-training asset in paired loader")
            block=json.loads(verified(root,item))
            if block["reference"]!=REFERENCE or block["train"]!=m["paired_roster"]:
                raise ValueError("Paired dataset contamination")
            rows+=block["rows"]
        seeds={r["seed"] for r in rows}
        if seen&seeds:raise ValueError("Duplicate paired seed")
        if any(max(run["seed_start"],a)<min(run["seed_stop"],b) for a,b in m["reserved_ranges"]):
            raise ValueError("Reserved seeds in training memory")
        seen|=seeds
        summary=check_paired_rows(rows,run["seed_start"],run["seed_stop"],m["paired_roster"],REFERENCE)
        if any(run[k]!=v for k,v in summary.items()):raise ValueError("Paired summary mismatch")
        a,b,_=observations(rows)
        for k in TRAINABLE:
            fitrows[k].extend(a[k]);devrows[k].extend(b[k])
    return fitrows,devrows


def terminal_batches(root,stages,allowed_roster):
    """Stream historical 66-input terminal samples, never paired or evaluation."""
    import io
    m=manifest_at(root)
    for d in m["terminal_runs"]:
        if d["stage"] not in stages:continue
        if not set(d["train_roster"])<=set(allowed_roster):
            raise ValueError("Legacy deck roster is not authorized for this fit")
        for item in m["files"]:
            if item["stage"]!=d["stage"] or item["role"]!="train_terminal":continue
            if not item["path"].startswith("training/terminal-v1/"):raise ValueError("Invalid terminal path")
            with np.load(io.BytesIO(verified(root,item)),allow_pickle=False) as a:
                data=a["data"]
                if str(a["signature"])!=d["signature"] or data.ndim!=2 or data.shape[1]!=67 or not np.isfinite(data).all() or not np.isin(data[:,-1],[0,.5,1]).all():
                    raise ValueError("Invalid terminal shard")
                yield d["stage"],int(a["worker"]),data[:,:-1],data[:,-1]


def copy_audit(raw,root,m,stage,prefixes,role,expected=None):
    group=raw/str(stage)
    dirs=sorted(p for p in group.iterdir() if p.is_dir() and any(p.name.startswith(pre) for pre in prefixes))
    if expected is not None and len(dirs)!=expected:raise ValueError(f"Incomplete {stage} {role}: {len(dirs)}/{expected}")
    for art in dirs:
        files=sorted(p for p in art.rglob("*") if p.is_file())
        if not files:raise ValueError("Empty diagnostic artifact")
        for p in files:
            # Do not archive unrelated inputs/catalog files.
            if p.suffix not in (".json",".jsonl",".npz",".txt",".gz",".md",".csv"):
                raise ValueError(f"Unexpected archive file type {p.name}")
            folder="evaluation" if role=="evaluation_only" else "diagnostics"
            rel=f"{folder}/{stage}/{art.name}/{p.relative_to(art).as_posix()}"
            compress=p.suffix in (".json",".jsonl",".txt",".csv")
            add(root,m,p,rel+(".gz" if compress else ""),role,stage,compress=compress,
                artifact_name=art.name,source_file=p.relative_to(art).as_posix())


def archive(raw,root):
    if root.exists() and any(root.iterdir()):raise ValueError("Archive destination must be empty")
    root.mkdir(parents=True,exist_ok=True)
    m=dict(schema=SCHEMA,branch=BRANCH,promoted=False,files=[],terminal_runs=[],paired_runs=[],
           reserved_ranges=RESERVED,paired_roster=[],model_status={"reference215":"frozen research reference",
             "190":"historical checkpoint","195":"historical checkpoint","260":"not promoted","300":"not promoted; negative validation"})
    models={}
    checkpoint(raw,root,m,190,"selfplay-190","candidate190.json")
    for stage,art in ((195,"model-195"),(215,"model-215")):
        models[stage]=checkpoint(raw,root,m,stage,art,f"candidate{stage}.json")
    if sha((root/"models/candidate215.json").read_bytes())!=REFERENCE:
        raise ValueError("Reference checkpoint mismatch")
    m["paired_roster"]=models[215]["train"]
    for n in (25,50,100,150,190,225):
        models[260]=checkpoint(raw,root,m,260,f"checkpoint260-{n}",f"candidate260-{n}.json")
        if models[260]["additional_games"]!=n*20000:raise ValueError("260 milestone mismatch")
    if sha((root/"models/candidate260-225.json").read_bytes())!=C260:raise ValueError("Legacy 260 checkpoint mismatch")
    c=checkpoint(raw,root,m,300,"candidate300","candidate300.json")
    if c["reference"]!=REFERENCE or c["train"]!=m["paired_roster"] or c["holdout_fit"]:
        raise ValueError("Paired model provenance mismatch")
    for stage,n in LEGACY.items():legacy(raw,root,m,stage,models[stage],n)
    paths=[artifact(raw,300,f"teach300-{w}",f"teach-{w}.json") for w in range(20)]
    ingest_paired(root,m,paths,RUNS[300],300,TRAIN_START,TRAIN_START+4800,m["paired_roster"],initial=True)
    # Historical material contains no compatible pair labels; retain for audit,
    # never expose these paths to either training loader.
    copy_audit(raw,root,m,190,("part-","selfplay-190"),"diagnostic_only",8)
    copy_audit(raw,root,m,195,("results-",),"evaluation_only",2)
    copy_audit(raw,root,m,215,("results-",),"evaluation_only",3)
    copy_audit(raw,root,m,260,("eval260-","metrics260","reviews260"),"evaluation_only",22)
    for stage,prefixes,role,n in (
        (265,("metrics265","reviews265"),"diagnostic_only",2),
        (270,("paired270-","metrics270","reviews270"),"evaluation_only",22),
        (275,("replicate275-","metrics275"),"evaluation_only",21),
        (280,("boundary280-","metrics280"),"diagnostic_only",21),
        (285,("gate285-","metrics285"),"evaluation_only",21),
        (290,("validate290-","metrics290"),"evaluation_only",21),
        (295,("oracle295-","metrics295"),"diagnostic_only",21),
        (300,("teachval300-","metrics300"),"evaluation_only",21)):
        copy_audit(raw,root,m,stage,prefixes,role,n)
    write_manifest(root,m)
    validate(root)
    rebuild(root,verify_original=True)
    (root/"README.md").write_text("""# Memória cumulativa da IA (experimental)

Dados versionados e preservados no Git, em branch separada do aplicativo.
`manifest.json` registra a origem, hashes SHA-256, contagens e esquemas.

- `training/paired-v1`: comparações de ações legais (lote 300 em diante);
  somente fit de desenvolvimento, com a divisão por seed preservada.
- `training/terminal-v1`: exemplos históricos 195/215/260 de valor terminal;
  esquema e rótulo distintos, não misturar com vantagem pareada.
- `diagnostics` e `evaluation`: auditoria e holdouts, nunca treinamento automático.
- `models`: checkpoints de referência/experimentais, nenhuma promoção.

Para validar e reconstruir, use `tools.memory305` no ramo de código.
Não são transcrições integrais de partidas; são os exemplos realmente
retidos pelos workflows. Dados anteriores não localizados não são inventados.
""",encoding="utf-8")
    print("MEMORY305",json.dumps(summary(m)))


def validate(root):
    m=manifest_at(root)
    for item in m["files"]:verified(root,item)
    a,b=paired_examples(root)
    count=Counter()
    for stage,worker,x,y in terminal_batches(root,set(LEGACY),set().union(*(set(r["train_roster"]) for r in m["terminal_runs"]))):
        count[stage]+=len(y)
    if any(count[d["stage"]]!=d["samples"] for d in m["terminal_runs"]):raise ValueError("Legacy counts differ")
    print("VALIDATED305",json.dumps({"terminal":dict(count),"fit":{k:len(v) for k,v in a.items()},"dev":{k:len(v) for k,v in b.items()}}))
    return m


def rebuild(root,verify_original=False,out=None):
    a,b=paired_examples(root)
    models={k:fit(a[k]) for k in TRAINABLE}
    if verify_original:
        old=read_json(root/"models/candidate300.json")
        for k in TRAINABLE:
            for field in ("scale","coef"):
                if not np.allclose(models[k][field],old["models"][k][field],rtol=1e-7,atol=1e-9):
                    raise ValueError("Archived pair data do not reconstruct the original model")
    result=dict(version=VERSION,threshold=THRESHOLD,reference=REFERENCE,models=models,
                fit_examples={k:len(v) for k,v in a.items()},development_examples={k:len(v) for k,v in b.items()},
                source_manifest=sha((root/"manifest.json").read_bytes()),holdout_fit=False,promoted=False)
    if out:Path(out).write_bytes(dump(result))
    print("REBUILT305",json.dumps({k:v for k,v in result.items() if k!="models"}))
    return result


def summary(m):
    return dict(files=len(m["files"]),bytes=sum(x["bytes"] for x in m["files"]),
       terminal_games=sum(x["games"] for x in m["terminal_runs"]),terminal_samples=sum(x["samples"] for x in m["terminal_runs"]),
       paired_games=sum(x["baseline_games"] for x in m["paired_runs"]),
       paired_alternatives=sum(x["alternatives"] for x in m["paired_runs"]),checkpoint_count=sum(x["role"]=="checkpoint" for x in m["files"]),
       training_runs=[x["run"] for x in m["paired_runs"]],promoted=False)


def append(root,source,run,stage,start,count):
    m=manifest_at(root)
    paths=sorted(source.glob("teach-*.json"),key=lambda p:int(p.stem.split("-")[-1]))
    if not paths or count<=0:raise ValueError("No complete training data to import")
    ingest_paired(root,m,paths,run,stage,start,start+count,m["paired_roster"])
    write_manifest(root,m)
    validate(root)
    print("APPEND305",json.dumps(summary(m)))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("archive");p.add_argument("raw",type=Path);p.add_argument("root",type=Path)
    p=sub.add_parser("validate");p.add_argument("root",type=Path)
    p=sub.add_parser("rebuild");p.add_argument("root",type=Path);p.add_argument("--out");p.add_argument("--verify-original",action="store_true")
    p=sub.add_parser("append-paired");p.add_argument("root",type=Path);p.add_argument("source",type=Path);p.add_argument("--run",type=int,required=True);p.add_argument("--stage",type=int,required=True);p.add_argument("--start",type=int,required=True);p.add_argument("--count",type=int,required=True)
    args=parser.parse_args()
    if args.command=="archive":archive(args.raw,args.root)
    elif args.command=="validate":validate(args.root)
    elif args.command=="rebuild":rebuild(args.root,args.verify_original,args.out)
    else:append(args.root,args.source,args.run,args.stage,args.start,args.count)
