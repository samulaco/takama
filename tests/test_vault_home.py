"""Which folder is the owner's home."""
import tempfile
import unittest
from pathlib import Path

from core import vault_home


class Find(unittest.TestCase):
    def test_a_named_home_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(vault_home.find(environment={"TAKAMA_HOME": tmp}), Path(tmp).resolve())

    def test_inside_a_vault_the_vault_is_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp).resolve()
            code = vault / "Projects" / "TAKAMA" / "CODE" / "takama_aki"
            code.mkdir(parents=True)
            (vault / "AGENTS.md").write_text("# rules\n")
            self.assertEqual(vault_home.find(code / "host.py", {}), vault)

    def test_anywhere_else_the_home_folder_beside_the_code_is_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = Path(tmp).resolve() / "a" / "b" / "c" / "d" / "takama"
            code.mkdir(parents=True)
            self.assertEqual(vault_home.find(code / "host.py", {}), code / "home")


if __name__ == "__main__":
    unittest.main()
