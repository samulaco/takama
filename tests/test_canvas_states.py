"""Durable owner-named board snapshots, using only temporary synthetic boards."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
import shutil
import subprocess
from tables import spatial
from studio import studio
from core import threads
from core.coordination_store import CoordinationStore


def node(text):
    return {"id": "n", "kind": "note", "x": 0, "y": 0, "w": 200, "h": 100, "text": text}


class CanvasStateTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.open_store()
        self.s.add_world("w", self.root)

    def open_store(self):
        self.store = CoordinationStore(self.root / "state")
        self.addCleanup(self.store.close)
        self.s = studio.Studio(self.store, threads.ThreadBook(self.store), None, None, vault=self.root)

    def write(self, **body):
        return spatial.owner_write(self.s, {"world": "w", **body})

    def test_snapshot_outlives_pruning_and_restart_and_restores_both_versions(self):
        self.write(revision=0, nodes=[node("Original")])
        saved = self.write(revision=1, state={"save": "First"})
        identity = saved["states"][0]["id"]
        for revision in range(1, 155):
            self.write(revision=revision, nodes=[node(str(revision))])
        self.assertNotIn("w:1", self.store.tables["space_frames"])
        self.store.close()
        self.open_store()
        restored = self.write(revision=155, state={"restore": identity})
        self.assertEqual(restored["revision"], 156)
        self.assertEqual(restored["nodes"], [node("Original")])
        backup = next(item for item in restored["states"] if item["recovery"])
        brought_back = self.write(revision=156, state={"restore": backup["id"]})
        self.assertEqual(brought_back["revision"], 157)
        self.assertEqual(brought_back["nodes"], [node("154")])
        undone = self.write(revision=157, restore=156)
        self.assertEqual(undone["nodes"], [node("Original")])

    def test_guard_duplicate_and_no_overwrite(self):
        first = self.write(revision=0, state={"save": "Empty"})
        for action in ({"save": "Empty"}, {"save": "  "}, {"save": "x" * 81}, {"delete": "Empty"}):
            with self.assertRaises(studio.ToolError):
                self.write(revision=0, state=action)
        self.write(revision=0, nodes=[node("New")])
        before = self.store.sequence
        with self.assertRaises(studio.Conflict):
            self.write(revision=0, state={"restore": first["states"][0]["id"]})
        with self.assertRaises(studio.Conflict):
            self.write(revision=0, state={"save": "Stale"})
        self.assertEqual(before, self.store.sequence)

    def test_board_isolation(self):
        other = self.write(canvas={"name": "Other"})["board"]
        saved = self.write(revision=0, state={"save": "First"})
        with self.assertRaises(studio.ToolError):
            self.write(board=other, revision=0, state={"restore": saved["states"][0]["id"]})
        self.assertEqual(spatial.owner_read(self.s, "w", board=other)["states"], [])

    def test_named_save_does_not_change_nodes_or_revisions(self):
        result = self.write(revision=0, state={"save": "Empty"})
        self.assertEqual(result["revision"], 0)
        self.assertEqual(result["nodes"], [])
        self.assertNotIn("nodes", result["states"][0])


class CanvasStateJournalTests(TestCase):
    @skipUnless(shutil.which("node"), "Node unavailable")
    def test_named_save_flushes_and_uses_acknowledged_revision(self):
        script = r"""
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
let requests=[], space={world:'w',board:'w',revision:0,nodes:[],history:[],states:[]};
const api={saveSpace:async body=>{
  requests.push(body);
  if(body.nodes)space={...space,revision:space.revision+1,nodes:body.nodes};
  else space={...space,states:[{id:'one',name:body.state.save}]};
  return structuredClone(space);
}};
let sandbox={api,window:{addEventListener(){}},document:{addEventListener(){}},
  setTimeout,clearTimeout,structuredClone,toast:()=>{}};
let source=fs.readFileSync('ui/journal.js','utf8').replace(/^import .*\n/m,'').replace('export function journal','function journal');
vm.runInNewContext(source+';globalThis.makeJournal=journal',sandbox);
(async()=>{
  const store=sandbox.makeJournal(structuredClone(space),{classList:{toggle(){}},textContent:''},()=>{});
  store.change([{id:'n',text:'Work in progress'}]);
  await store.namedState({save:'First'});
  assert.equal(requests.length,2);
  assert.equal(requests[0].nodes[0].text,'Work in progress');
  assert.equal(requests[1].revision,1);
  assert.equal(requests[1].state.save,'First');
  assert.equal(store.data().states[0].name,'First');
  assert.equal(store.dirty(),false);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        result = subprocess.run([shutil.which("node"), "-e", script],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
