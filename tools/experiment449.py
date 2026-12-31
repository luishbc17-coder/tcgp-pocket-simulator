"""Reuse verified archived schedule; change only the profiled execution function."""
import json,sys
from pathlib import Path
from unittest.mock import patch
from tools import experiment434
from tools.profile444 import SEEDS
from tools.analysis434 import jobs,START
from tools.checkpoint449 import case

def run(path,index):
    seed=SEEDS[index];w=(seed-START)//2;tasks=[t for t in jobs(w) if t[4]==seed]
    if len(tasks)!=1:raise ValueError('Checkpoint schedule')
    with patch.object(experiment434,'jobs',lambda i: iter(tasks) if i==w else iter(())),patch.object(experiment434,'compare',case):
        experiment434.run(path,str(w))
    src=Path(f'hybrid434-{w}.json');d=json.loads(src.read_text())
    if len(d['rows'])!=1 or d['rows'][0]['schedule']!=list(tasks[0]):raise ValueError('Checkpoint seed')
    src.rename(f'checkpoint449-{index}.json')
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]))
