import gzip
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from tools.memory305 import (add,verified,manifest_at,write_manifest,ingest_paired,
                              paired_examples,terminal_batches,SCHEMA,BRANCH,REFERENCE,
                              safe,summary,check_paired_rows)
from tools.teach300 import compact
from test_teach300 import fixture

class TestMemory(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/"archive"
        self.root.mkdir()
        self.roster=[f"deck-{i}" for i in range(96)]
        self.m=dict(schema=SCHEMA,branch=BRANCH,promoted=False,files=[],terminal_runs=[],
                    paired_runs=[],paired_roster=self.roster,reserved_ranges=[[500,510]])
        self.source=Path(self.temp.name)/"source"
        self.source.mkdir()

    def sample(self,seed,baseline="right",outcome="left"):
        x=compact(fixture(),"attach",None,0)
        event=dict(kind="attach",selected=None,legal=[None,0],turn=4,subtype="standard")
        return dict(seed=seed,baseline=baseline,events={"attach":dict(event=event,eligible_calls=1,
                    tests=[dict(choice=0,outcome=outcome,x=x)])})

    def shard(self,seeds,name="teach-0.json"):
        p=self.source/name
        p.write_text(json.dumps(dict(reference=REFERENCE,train=self.roster,
            rows=[self.sample(s) for s in seeds])))
        return p

    def test_hash_and_path(self):
        p=self.shard([100])
        item=add(self.root,self.m,p,"training/paired-v1/1/a.json.gz","train_paired",300,run=1,compress=True)
        self.assertEqual(verified(self.root,item),p.read_bytes())
        with self.assertRaises(ValueError):safe(self.root,"training/../escape.json")
        with self.assertRaises(ValueError):
            add(self.root,self.m,p,item["path"],"train_paired",300,run=1,compress=True)
        (self.root/item["path"]).write_bytes(b"corrupt")
        with self.assertRaises(ValueError):verified(self.root,item)

    def test_append_and_preserve_split(self):
        p=self.shard([100,101])
        ingest_paired(self.root,self.m,[p],1,305,100,102,self.roster)
        p=self.shard([102,103],"teach-1.json")
        ingest_paired(self.root,self.m,[p],2,310,102,104,self.roster)
        write_manifest(self.root,self.m)
        a,b=paired_examples(self.root)
        self.assertEqual(len(a["attach"]),3)
        self.assertEqual(len(b["attach"]),1)
        self.assertEqual(summary(self.m)["paired_games"],4)
        self.assertEqual(summary(self.m)["paired_alternatives"],4)
        with self.assertRaisesRegex(ValueError,"Duplicate paired experience"):
            ingest_paired(self.root,self.m,[p],3,315,103,105,self.roster)
        with self.assertRaisesRegex(ValueError,"Duplicate paired source"):
            ingest_paired(self.root,self.m,[p],2,315,110,112,self.roster)

    def test_no_holdout_or_wrong_roster(self):
        p=self.shard([500])
        with self.assertRaisesRegex(ValueError,"overlap evaluation"):
            ingest_paired(self.root,self.m,[p],1,305,500,501,self.roster)
        with self.assertRaisesRegex(ValueError,"roster"):
            ingest_paired(self.root,self.m,[p],1,305,100,101,self.roster[::-1])
        p=self.shard([100])
        ingest_paired(self.root,self.m,[p],1,305,100,101,self.roster)
        self.m["files"][0]["role"]="evaluation_only"
        write_manifest(self.root,self.m)
        with self.assertRaisesRegex(ValueError,"Non-training asset"):paired_examples(self.root)

    def test_terminal_schema_isolated(self):
        p=self.source/"part-0.npz"
        data=np.zeros((2,67),dtype=np.float32)
        data[1,-1]=1
        np.savez_compressed(p,data=data,signature="sig",worker=0)
        add(self.root,self.m,p,"training/terminal-v1/195/part-000.npz","train_terminal",195)
        self.m["terminal_runs"]=[dict(stage=195,run=1,train_roster=self.roster,signature="sig",games=2,samples=2)]
        write_manifest(self.root,self.m)
        a,b=paired_examples(self.root)
        self.assertFalse(any(a.values()) or any(b.values()))
        result=list(terminal_batches(self.root,{195},self.roster))
        self.assertEqual(result[0][2].shape,(2,66))
        self.assertEqual(result[0][3].tolist(),[0,1])
        with self.assertRaisesRegex(ValueError,"roster"):list(terminal_batches(self.root,{195},[]))

    def test_missing_seed_rejected(self):
        p=self.shard([100,102])
        with self.assertRaisesRegex(ValueError,"seeds missing"):
            ingest_paired(self.root,self.m,[p],1,305,100,103,self.roster)

if __name__=="__main__":unittest.main()
