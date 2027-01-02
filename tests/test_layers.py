"""Each folder uses only the folders before it, and no modules import each other in a loop.

An import inside a function counts too.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import code_map  # noqa: E402


class Layers(unittest.TestCase):
    def setUp(self):
        self.paths = code_map.host_files()
        self.uses = {name: code_map.imports(path.read_text(encoding="utf-8"), set(self.paths)) - {name}
                     for name, path in self.paths.items()}

    def test_a_folder_uses_only_the_ones_before_it(self):
        order = {name: i for i, name in enumerate(code_map.LAYERS)}
        wrong = [layer + "/" + name + ".py uses " + code_map.layer(self.paths[other]) + "/" + other + ".py"
                 for name, path in self.paths.items() for layer in [code_map.layer(path)]
                 for other in sorted(self.uses[name]) if order[code_map.layer(self.paths[other])] > order[layer]]
        self.assertEqual(wrong, [], "move what both need into the lower folder")

    def test_no_modules_import_each_other_in_a_loop(self):
        done, loops = set(), []

        def follow(name, trail):
            for other in sorted(self.uses[name]):
                if other in trail:
                    loops.append(" -> ".join([*trail[trail.index(other):], other]))
                elif other not in done:
                    follow(other, [*trail, other])
            done.add(name)
        for name in self.paths:
            if name not in done:
                follow(name, [name])
        self.assertEqual(loops, [])


if __name__ == "__main__":
    unittest.main()
