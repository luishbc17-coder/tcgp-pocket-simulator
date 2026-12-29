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
    data=json.loads(Path("metrics250.json").read_text())
    # Only numeric results, with fixed columns and labels.
    metrics=[[int(data["results"][group][k][i]) for k in ("wins","draws") for i in range(10)]
             for group in ("focus","crossA","crossB","mirrorA","mirrorB")]
    prompt=("Avalie em português, até 80 palavras. "+question+
            " Linhas: foco 1600, confronto A e B 3584 cada, espelho A e B 1920 cada. "
            "Cada linha: dez vitórias e depois dez empates, ordem neural, histórica parcial, "
            "seletor global, seletor completo, primeira decisão, ataque, preparo, defesa, controle, finalização. "
            "Os cinco últimos ajustam só uma estratégia sobre o global. Sem inferir significância. "+json.dumps(metrics))
    payload=dict(model=model,messages=[dict(role="user",content=prompt)],stream=False)
    if provider=="GROQ":
        payload.update(max_completion_tokens=900,reasoning_effort="low")
    else:
        payload.update(max_tokens=900)
    request=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={
        "Authorization":"Bearer "+key,"Content-Type":"application/json","User-Agent":"SimulationAudit/250"})
    try:
        with urllib.request.urlopen(request,timeout=60) as response:
            result=json.load(response)
        answer=result["choices"][0]["message"]["content"].strip()
        return dict(status="ok" if answer else "empty",analysis=answer.replace(key,"[redacted]")[:1500])
    except urllib.error.HTTPError as exc:
        return dict(status="HTTP "+str(exc.code))
    except Exception as exc:
        return dict(status=type(exc).__name__)


if __name__=="__main__":
    jobs=[("GROQ","https://api.groq.com/openai/v1/chat/completions","openai/gpt-oss-20b",
           "Onde o seletor completo piora?"),
          ("OPENROUTER","https://openrouter.ai/api/v1/chat/completions","openrouter/free",
           "Qual hipótese merece uma réplica?")]
    with ThreadPoolExecutor(2) as pool:
        summary={j[0]:r for j,r in zip(jobs,pool.map(review,jobs))}
    print("REVIEW250",{k:r["status"] for k,r in summary.items()})
    Path("reviews250.json").write_text(json.dumps(summary,ensure_ascii=False))
