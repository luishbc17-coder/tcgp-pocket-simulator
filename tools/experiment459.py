"""Fresh fixed eight-case schedule using frozen verified inputs."""
import json,sys
from pathlib import Path
from unittest.mock import patch
from tools import experiment434
from tools.replicate459 import schedule,compare,N

def run(path,index):
    if not 0<=index<N:raise ValueError('Replication index')
    task=schedule()[index]
    with patch.object(experiment434,'jobs',lambda i:iter([task]) if i==index else iter(())),patch.object(experiment434,'compare',compare):
        experiment434.run(path,str(index))
    src=Path(f'hybrid434-{index}.json');d=json.loads(src.read_text())
    if len(d['rows'])!=1 or d['rows'][0]['schedule']!=list(task):raise ValueError('Replication schedule')
    src.rename(f'replicate459-{index}.json')
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]))
