"""Read-only stage 195 analysis. Only numeric aggregates leave the runner."""
import hashlib
import json
import os
from collections import Counter
from itertools import combinations
from pathlib import Path
import sys
from urllib import request, error

OUT = ("left","right","draw")
PANELS = {"historical":191000000,"fresh":195000000}


def require(ok):
    if not ok:
        raise ValueError("Inconsistent evaluation artifact")


def audit(panel, report, digest):
    rows, summary = report["rows"], report["summary"]
    require(report["checkpoint"] == digest and len(rows)==summary["pairs"]==5600)
    require(summary["invalid"]==0 and summary["promoted"] is False)
    require(len(set(report["test"]))==len(report["test"])==8)
    for n,(seed,a,b,c) in enumerate(rows):
        require(seed==PANELS[panel]+(n//200)*1000+(n//100%2)*200+n%100)
        require(all(x in OUT for x in (a,b,c)))
    totals = [{k:sum(r[j]==k for r in rows) for k in OUT} for j in (1,2,3)]
    require(totals==summary["outcomes"])
    result = {"outcomes":totals}
    for j,name in ((1,"planning"),(2,"parent")):
        ref = summary["versus_"+name]
        transitions = Counter((r[j],r[3]) for r in rows)
        edges = {a+"_to_"+b:transitions[a,b] for a in OUT for b in OUT if a!=b}
        require(ref["gains"]==sum(transitions[a,"left"] for a in OUT if a!="left"))
        require(ref["losses"]==sum(transitions["left",b] for b in OUT if b!="left"))
        require(ref["new_draws"]==sum(transitions[a,"draw"] for a in OUT if a!="draw"))
        require(ref["lost_draws"]==sum(transitions["draw",b] for b in OUT if b!="draw"))
        matches = []
        for i,(a,b) in enumerate(combinations(range(8),2)):
            block = rows[200*i:200*i+200]
            net = [sum((r[3]=="left")-(r[j]=="left") for r in side)
                   for side in (block[:100],block[100:])]
            matches.append(dict(pair=[a,b],net_by_side=net,pp=sum(net)/2,
                draws=sum(r[3]=="draw" for r in block),losses=sum(r[3]=="right" for r in block)))
        require([m["pp"] for m in matches]==ref["margins_pp"])
        by_deck = [sum(m["net_by_side"][m["pair"].index(d)] for m in matches if d in m["pair"])
                   for d in range(8)]
        result[name] = dict(transitions=edges,matches=matches,net_wins_by_pilot_deck=by_deck,
            bottom_pp=[[m["pair"],m["pp"]] for m in sorted(matches,key=lambda m:m["pp"])[:4]],
            draw_peak=max(m["draws"] for m in matches),
            worst=sorted(matches,key=lambda m:m["pp"])[:4],
            draws=sorted(matches,key=lambda m:-m["draws"])[:3],
            severe=sum(m["pp"]<=-2 for m in matches))
    return result


def analyze(folder):
    raw = (folder/"candidate195.json").read_bytes()
    model = json.loads(raw)
    require(model["games"]==700000 and len(set(model["train"]))==64)
    seen = set(model["train"])
    digest = hashlib.sha256(raw).hexdigest()
    results = {}
    for panel in PANELS:
        report = json.loads((folder/(panel+"195.json")).read_text())
        require(not seen.intersection(report["test"]))
        seen.update(report["test"])
        results[panel] = audit(panel,report,digest)
    return results


def compact(results):
    return {panel:{name:({k:v for k,v in data.items() if k not in ("matches","draws","worst")}
                         if name!="outcomes" else data)
                   for name,data in results[panel].items()} for panel in PANELS}


def review(data, key, opener=request.urlopen):
    from tools.groq_ci_diagnostic import MODEL, ENDPOINT
    require(MODEL=="openrouter/free" and ENDPOINT=="https://openrouter.ai/api/v1/chat/completions")
    if not key:
        return {"status":"missing_key"}
    prompt = ("Em português, até 150 palavras: compare os dois painéis. Priorize 2 hipóteses "
              "testáveis e a evidência que falta. Sem código, comandos ou recomendação de promoção. "
              "Não atribua causalidade. Não há histórico de jogadas. Cada painel tem 5600 pares. "
              "outcomes em ordem Planejadora, rede anterior, rede 700k. left=vitória, right=derrota, "
              "draw=empate. Transições da referência para rede 700k. pp é ganho em pontos percentuais "
              "por confronto, 100 jogos por lado. IDs locais, diferentes entre painéis. "
              "bottom_pp mostra as 4 piores duplas, draw_peak é o máximo em uma dupla. Dados: "+json.dumps(data,separators=(",",":")))
    payload = dict(model=MODEL,max_tokens=2048,reasoning={"enabled":False},stream=False,messages=[dict(role="user",content=prompt)])
    req = request.Request(ENDPOINT,data=json.dumps(payload).encode(),
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    try:
        with opener(req,timeout=90) as response:
            obj=json.loads(response.read(256000))
        answer=obj["choices"][0]["message"]["content"]
        if not isinstance(answer,str) or not answer.strip():
            return {"status":"empty"}
        return dict(status="ok",model=MODEL,analysis=answer.replace(key,"[redacted]")[:4000])
    except error.HTTPError as exc:
        return dict(status="provider_error",http=exc.code)
    except (ValueError,KeyError,IndexError,TypeError,OSError):
        return dict(status="format_or_network_error")


if __name__=="__main__":
    if sys.argv[1]=="audit":
        data=analyze(Path("reports"))
        Path("audit200.json").write_text(json.dumps(data,indent=2))
        print("AUDIT200",json.dumps(compact(data)))
    elif sys.argv[1]=="review":
        result=review(compact(analyze(Path("reports"))),os.getenv("OPENROUTER_API_KEY"))
        Path("review200.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
        print("REVIEW200",result["status"],result.get("http",""))
        if result["status"]=="ok":
            print("ADVISORY200",json.dumps(result["analysis"],ensure_ascii=False))
        else:
            raise SystemExit(1)
