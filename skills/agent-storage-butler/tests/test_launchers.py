"""Check both Finder entry points without opening a browser or reading user files."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class LauncherTests(unittest.TestCase):
    def test_both_launchers_open_the_same_read_only_gallery(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "python3"
            stub.write_text('#!/bin/sh\nset -eu\ntest -f scripts/agent_storage_butler.py\nprintf "%s\\n" "$@"\n')
            stub.chmod(0o755)
            for name in ("Agent Storage Butler.command", "Agent Media.command"):
                with self.subTest(name=name):
                    result = subprocess.run(
                        ["/bin/sh", str(root / name)],
                        cwd=tmp,
                        env={"PATH": tmp + os.pathsep + os.defpath},
                        check=True,
                        text=True,
                        capture_output=True,
                    )
                    self.assertEqual(
                        result.stdout.splitlines(),
                        ["-B", "scripts/agent_storage_butler.py", "gui", "--open"],
                    )
