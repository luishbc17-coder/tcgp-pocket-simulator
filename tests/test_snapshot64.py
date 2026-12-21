from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile
from hashlib import sha256

import snapshot64 as s


class SnapshotTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root/'backup.zip'
        self.dest = self.root/'restored'
        self.spec = dict(inputs={}, sources={})
        for role,name in s.FILES.items():
            raw = role.encode()
            self.spec['inputs'][role] = sha256(raw).hexdigest()
            (self.root/name).write_bytes(raw)
        s.create(self.archive,self.root,self.spec)

    def test_roundtrip_and_no_overwrite(self):
        s.restore(self.archive,self.dest,self.spec)
        for name in s.FILES.values():
            self.assertEqual((self.root/name).read_bytes(), (self.dest/name).read_bytes())
        with self.assertRaises(FileExistsError):
            s.restore(self.archive,self.dest,self.spec)
        with self.assertRaises(FileExistsError):
            s.create(self.archive,self.root,self.spec)

    def test_changed_input(self):
        (self.root/s.FILES['memory']).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            s.create(self.root/'other.zip',self.root,self.spec)

    def test_wrong_version(self):
        with self.assertRaises(ValueError):
            s.restore(self.archive,self.dest,dict(self.spec,sources={'x':'y'}))
        self.assertFalse(self.dest.exists())

    def test_extra_entry(self):
        with ZipFile(self.archive,'a') as archive:
            archive.writestr('../unexpected',b'x')
        with self.assertRaises(ValueError):
            s.restore(self.archive,self.dest,self.spec)
        self.assertFalse(self.dest.exists())

    def test_exact_pre_pairing_snapshot_still_valid(self):
        new=dict(self.spec,sources={'evolution_statistics.py':'new'},
                 pre_pairing={})
        old=dict(self.spec,sources={'evolution_statistics.py':'old'})
        archive=self.root/'old.zip'
        s.create(archive,self.root,old)
        with self.assertRaises(ValueError):
            s.verify(archive,new)
        new['pre_pairing']={'evolution_statistics.py':'old'}
        self.assertEqual(len(s.verify(archive,new)),len(s.FILES))

    def test_changed_payload(self):
        other = self.root/'other.zip'
        with ZipFile(self.archive) as src, ZipFile(other,'x') as dest:
            for name in src.namelist():
                dest.writestr(name,b'changed' if name==s.FILES['memory'] else src.read(name))
        with self.assertRaises(ValueError):
            s.restore(other,self.dest,self.spec)
        self.assertFalse(self.dest.exists())
