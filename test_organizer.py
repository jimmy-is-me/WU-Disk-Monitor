import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import core
import organizer


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Downloads"
        self.root.mkdir()
        home = patch.object(core, "HOME", self.root.parent / "history")
        home.start()
        self.addCleanup(home.stop)
        self.file = self.root / "測試.pdf"
        self.file.write_bytes(b"original")

    def test_preview(self):
        (self.root / "skip.part").touch()
        (self.root / "文件").mkdir()
        (self.root / "文件" / self.file.name).touch()
        moves, skipped = organizer.preview(self.root, 2)
        self.assertEqual(skipped, 2)
        self.assertEqual(moves[0].target.name, "測試 (2).pdf")
        self.assertTrue(self.file.exists())
        self.assertFalse(moves[0].target.exists())
        with self.assertRaises(ValueError):
            organizer.preview(self.root, 4, "../bad")

    @unittest.skipUnless(core.WIN, "Windows rename semantics")
    def test_conflicts(self):
        moves, _ = organizer.preview(self.root, 2)
        target = moves[0].target
        target.parent.mkdir()
        target.write_bytes(b"new")
        self.assertEqual(organizer.execute(moves)[0], 0)
        self.assertEqual(target.read_bytes(), b"new")
        moves, _ = organizer.preview(self.root, 2)
        self.file.write_bytes(b"changed-size")
        self.assertEqual(organizer.execute(moves)[0], 0)
        moves, _ = organizer.preview(self.root, 2)
        self.assertEqual(organizer.execute(moves)[0], 1)
        self.file.write_bytes(b"other")
        self.assertEqual(organizer.undo(organizer.latest())[0], 0)
        self.assertEqual(self.file.read_bytes(), b"other")
        self.assertEqual(moves[0].target.read_bytes(), b"changed-size")
