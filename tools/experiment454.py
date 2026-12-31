"""Use the verified archive schedule and unchanged simulator inputs."""
import json,sys
from pathlib import Path
from unittest.mock import patch
from tools import experiment434
from tools.profile444 import SEEDS
from tools.analysis434 import jobs,START
from tools.live454 import compare,INDICES

def run(path,index):
    if index not in INDICES:raise ValueError('Live diagnostic index')
    seed=SEEDS[index];w=(seed-START)//2;tasks=[t for t in jobs(w) if t[4]==seed]
    if len(tasks)!=1:raise ValueError('Schedule')
    with patch.object(experiment434,'jobs',lambda i:iter(tasks) if i==w else iter(())),patch.object(experiment434,'compare',compare):
        experiment434.run(path,str(w))
    src=Path(f'hybrid434-{w}.json');d=json.loads(src.read_text())
    if len(d['rows'])!=1 or d['rows'][0]['schedule']!=list(tasks[0]):raise ValueError('Provenance')
    src.rename(f'live454-{index}.json')
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]))
