"""One advisory request per provider. No code, gameplay traces or credentials in reports."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import urllib.request
import urllib.error


def review(job):
    provider,url,model,question=job
    key=os.environ.get(provider+"_API_KEY","")
    if not key:
        return dict(status="missing key")
    data=json.loads(Path("metrics265.json").read_text())
    # Only numeric results, with fixed columns and labels.
    metrics={k:[int(data["summary"][k]["n"]),*[int(data["summary"][k]["changes"][c])
                for c in ("WR","RW","WD","DW","DR","RD")]] for k in ("mirror","cross")}
    prompt=("Em português, até 100 palavras. "+question+
            " Mirror=mesmo deck, cross=distintos. Transições de 215 para 260, W vitória, "
            "R derrota, D empate (meio ponto). Colunas [n,WR,RW,WD,DW,DR,RD]. "
            "Não atribua causas sem evidência. "+json.dumps(metrics))
    payload=dict(model=model,messages=[dict(role="user",content=prompt)],stream=False)
    if provider=="GROQ":
        payload.update(max_completion_tokens=900,reasoning_effort="low")
    else:
        payload.update(max_tokens=1800,reasoning={"enabled":False})
    request=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={
        "Authorization":"Bearer "+key,"Content-Type":"application/json","User-Agent":"SimulationAudit/265"})
    try:
        with urllib.request.urlopen(request,timeout=60) as response:
            result=json.load(response)
        answer=result["choices"][0]["message"].get("content") or ""
        if not isinstance(answer,str):
            return dict(status="unexpected format")
        answer=answer.strip()
        return dict(status="ok" if answer else "empty",analysis=answer.replace(key,"[redacted]")[:1500])
    except urllib.error.HTTPError as exc:
        return dict(status="HTTP "+str(exc.code))
    except Exception as exc:
        return dict(status=type(exc).__name__)


if __name__=="__main__":
    jobs=[("GROQ","https://api.groq.com/openai/v1/chat/completions","openai/gpt-oss-20b",
           "Compare os padrões de perdas e ganhos líquidos por mil jogos."),
          ("OPENROUTER","https://openrouter.ai/api/v1/chat/completions","openrouter/free",
           "Proponha um teste pareado isolando energia e recuo para investigar as perdas.")]
    with ThreadPoolExecutor(2) as pool:
        summary={j[0]:r for j,r in zip(jobs,pool.map(review,jobs))}
    print("REVIEW265",{k:r["status"] for k,r in summary.items()})
    Path("reviews265.json").write_text(json.dumps(summary,ensure_ascii=False))
