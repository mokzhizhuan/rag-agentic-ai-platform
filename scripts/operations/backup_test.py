"""What the backup refuses. No Docker, no gpg: a pretend stack that records every command."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("backup", Path(__file__).with_name("backup.py"))
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


class Stack:
    def __init__(self, running="db", tables="0", files=""):
        self.running, self.tables, self.files, self.said = running, tables, files, []

    def words(self, *words):
        return list(words)

    def __call__(self, *words, check=True):
        self.said.append(" ".join(words))
        return "\n".join(self.running.split()) if words[0] == "ps" else self.files if "find" in str(words) else ""

    def sql(self, database, query):
        return self.tables


class RefusalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "copy"; self.folder.mkdir()
        for name in backup.FILES:
            (self.folder / name).write_bytes(name.encode())
        (self.folder / "manifest.json").write_text(json.dumps(dict(taken="x", rows={}, media_files=0, sha256={n: backup.digest(self.folder / n) for n in backup.FILES})))
        self.loaded = []
        for target, value in (("pipe", lambda *a: self.loaded.append(a)), ("counts", lambda stack: {})):
            p = patch.object(backup, target, value); p.start(); self.addCleanup(p.stop)
        p = patch.object(backup.subprocess, "run", return_value=type("Done", (), dict(returncode=0))()); p.start(); self.addCleanup(p.stop)

    def refused(self, stack, word):
        with self.assertRaises(backup.Problem) as caught:
            backup.restore(self.folder, "pass", "home", stack)
        self.assertIn(word, str(caught.exception)); self.assertEqual(self.loaded, [])

    def test_a_stack_in_use_or_with_data_is_never_restored_into(self):
        self.refused(Stack(running="db backend"), "backend"); self.refused(Stack(tables="54"), "not empty"); self.refused(Stack(files="/var/lib/rag/media/a"), "private files")

    def test_a_damaged_or_incomplete_backup_stops_before_the_stack_is_touched(self):
        stack = Stack(); (self.folder / "ragdb.dump.gpg").write_bytes(b"changed")
        self.refused(stack, "damaged"); self.assertEqual(stack.said, [])
        (self.folder / "manifest.json").unlink(); self.refused(stack, "not a complete backup"); self.assertEqual(stack.said, [])

    def test_an_empty_stack_gets_everything_and_stored_roles_are_forgotten(self):
        stack = Stack(); backup.restore(self.folder, "pass", "home", stack)
        self.assertEqual(len(self.loaded), 3); self.assertTrue(any("--forget-all" in s for s in stack.said)); self.assertFalse(any("drop" in s.lower() for s in stack.said))

    def test_an_error_while_saving_starts_the_services_again(self):
        stack = Stack(running="db backend keycloak")
        with patch.object(backup, "pipe", side_effect=backup.Problem("disk full")), self.assertRaises(backup.Problem):
            backup.create(self.folder.with_name("new"), "pass", "home", stack)
        self.assertIn("stop backend keycloak", stack.said); self.assertTrue(stack.said[-1].startswith("up -d")); self.assertIn("keycloak backend", stack.said[-1])
        with self.assertRaises(backup.Problem):
            backup.create(self.folder, "pass", "home", stack)     # An existing folder.


if __name__ == "__main__":
    unittest.main()
