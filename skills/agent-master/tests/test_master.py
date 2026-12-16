from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent_master as master


class MasterTests(unittest.TestCase):
    def test_enabled_only_and_paths_are_private(self):
        entries = [{"name": n, "path": "/test/" + str(i), "enabled": i < 3}
                   for i, n in enumerate(["draft", "draft", "check", "check"])]
        rows = {"skills": entries}
        self.assertEqual(master.summarize(rows), {
            "enabled": 3, "disabled": 1, "discovered": 4, "distinct_names": 2,
            "discovery_errors": 0, "duplicates": [{"name": "draft", "entries": 2}]})
        self.assertEqual(master.summarize(rows, True)["duplicates"][0]["paths"], ["/test/0", "/test/1"])
        entries[1]["enabled"] = False
        self.assertEqual(master.summarize(rows)["duplicates"], [])

    def test_incomplete_records_are_not_a_clean_result(self):
        for bad in [{}, {"skills": [{}]}, {"skills": [{"name": "draft"}]}]:
            with self.assertRaises(ValueError):
                master.summarize(bad)
        with patch.object(master, "inventory", return_value={"skills": [], "errors": ["unavailable"]}):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(master.main(["skills"]), 1)

    def test_stdio(self):
        with tempfile.TemporaryDirectory() as directory:
            program = Path(directory) / "demo"
            program.write_text("""#!/usr/bin/env python3
import json, sys
for line in sys.stdin:
    msg=json.loads(line)
    if msg['method']=='initialized': continue
    assert msg['method'] in ('initialize','skills/list')
    print(json.dumps({'method':'progress'}),flush=True)
    print(json.dumps({'id':msg['id'],'result':{'data':[{'skills':[]}]}}),flush=True)
""")
            program.chmod(0o700)
            self.assertEqual(master.inventory(str(program), directory), {"skills": []})

    def test_project_install_finds_its_companion_before_global_copies(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve() / ".agents/skills"
            companion = root / master.BUTLER
            script = companion / "scripts/agent_storage_butler.py"
            script.parent.mkdir(parents=True)
            script.touch()
            (companion / "SKILL.md").write_text("---\nname: lov-agent-storage-butler\n---\n")
            with patch.object(master, "__file__", str(root / "lov-agent-master/scripts/agent_master.py")):
                self.assertEqual(master.storage_program(None), script)

    def test_explicit_root_does_not_fall_back_to_a_global_install(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "scripts").mkdir()
            (root / "scripts/agent_storage_butler.py").touch()
            (root / "SKILL.md").write_text("---\nname: wrong\n---\n")
            with self.assertRaises(ValueError):
                master.storage_program(root)

    def test_delegate_read_only(self):
        with patch.object(master, "storage_program", return_value="butler.py"), patch.object(master.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertEqual(master.main(["storage", "scan", "--root", "Demo files", "--limit", "0"]), 0)
            self.assertEqual(run.call_args.args[0][3:], ["scan", "--json", "--root=Demo files", "--limit=0"])
            master.main(["storage", "gui", "--root=--allow-trash"])
            self.assertEqual(run.call_args.args[0][3:], ["gui", "--root=--allow-trash"])
            for arg in ["trash", "--allow-trash", "--sessions", "--open"]:
                with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    master.main(["storage", arg])
            self.assertEqual(run.call_count, 2)
