"""What a terminal shows, and whether it waits for a choice: agents/screen.py."""
import unittest

from agents.screen import Screen, question

# As Codex 0.180.0 draws it.
UPDATE = ("\x1b[?1049h\x1b[2J\x1b[H\r\n  \x1b[1mUpdate available\x1b[0m \u00b7 0.177.4 \u2192 0.180.0\r\n\r\n"
          "  Release notes: https://github.com/openai/codex/releases/latest\r\n\r\n"
          "\x1b[36m\u203a 1. Update now (runs the installer)\x1b[39m\r\n  2. Skip\r\n  3. Skip until next version\r\n\r\n"
          "  enter continue \u00b7 esc skip\r\n")
ALLOW = ("\u256d" + "\u2500" * 40 + "\u256e\r\n\u2502 Bash command\r\n\u2502\r\n\u2502   rm -r build\r\n\u2502\r\n"
         "\u2502 Do you want to proceed?\r\n\u2502 \u276f 1. Yes\r\n\u2502   2. Yes, and don't ask again\r\n\u2502   3. No\r\n"
         "\u2570" + "\u2500" * 40 + "\u256f\r\n")


def shown(text, cols=120, rows=32):
    screen = Screen(cols, rows)
    screen.feed(text.encode() if isinstance(text, str) else text)
    return screen.lines()


class Screens(unittest.TestCase):
    def test_text_goes_where_the_cursor_is(self):
        self.assertEqual(shown("one\r\ntwo\x1b[1;5Hthere\x1b[2;1Hsix\x1b[K")[:2], ["one there", "six"])
        self.assertEqual(shown("abcdef\x1b[3D\x1b[K\x1b[2J\x1b[Hnew")[0], "new")
        self.assertEqual(shown("loading\rready\x1b[K")[0], "ready")

    def test_long_output_scrolls_and_only_the_last_lines_stay(self):
        self.assertEqual(shown("\r\n".join(str(n) for n in range(9)), rows=3), ["6", "7", "8"])
        self.assertEqual(shown("\x1b[2;3r\x1b[1;1Htop\x1b[2;1Ha\r\nb\r\nc", rows=4), ["top", "b", "c", ""])

    def test_a_command_or_letter_cut_in_two_is_put_together(self):
        for text in ("\x1b[31mred\x1b[0m caf\u00e9 \x1b]0;title\x07end", UPDATE):
            data, whole = text.encode(), shown(text)
            for cut in range(1, len(data)):
                screen = Screen()
                screen.feed(data[:cut])
                screen.feed(data[cut:])
                self.assertEqual(screen.lines(), whole)

    def test_a_resize_keeps_what_fits(self):
        screen = Screen(20, 5)
        screen.feed(b"hello there\r\nsecond")
        screen.resize(5, 3)
        self.assertEqual(screen.lines(), ["hello", "secon", ""])
        screen.feed(b"\x1b[9;9Hx")
        self.assertEqual(screen.lines()[2], "    x")

    def test_nothing_a_program_prints_breaks_it(self):
        import random
        dice = random.Random(4)
        screen = Screen(30, 6)
        for _ in range(4000):
            screen.feed(bytes(dice.choice(b"\x1b\x1b[[;?0123459HJKLMPSTXr@ABCDdGsu78cMm\r\n\b\tab\xe2\x94\x82") for _ in range(9)))
            self.assertEqual((len(screen.grid), {len(line) for line in screen.grid}), (6, {30}))
            self.assertTrue(0 <= screen.y < 6 and 0 <= screen.x <= 30)


class Questions(unittest.TestCase):
    def test_a_menu_is_a_question_with_its_options(self):
        self.assertEqual(question(shown(UPDATE)), {"title": "Update available \u00b7 0.177.4 \u2192 0.180.0", "options": [
            "Update now (runs the installer)", "Skip", "Skip until next version"]})
        self.assertEqual(question(shown(ALLOW)), {"title": "Do you want to proceed?", "options": [
            "Yes", "Yes, and don't ask again", "No"]})

    def test_options_with_a_line_that_describes_them(self):
        lines = ["  Choose how you want to use Codex.", "", "> 1. Sign in with ChatGPT", "     Usage included with your plan", "",
                 "  2. Sign in with Device Code", "     From another device", "", "  Press enter to continue"]
        self.assertEqual(question(lines), {"title": "Choose how you want to use Codex.",
                                           "options": ["Sign in with ChatGPT", "Sign in with Device Code"]})

    def test_a_menu_without_numbers(self):
        lines = [" Choose the text style", " Change it later with /theme", "", "   \u2714 Auto", " \u276f Dark mode", "   Light mode", " " + "\u254c" * 30,
                 "  1  greet()", " " + "\u254c" * 30, " \u2191/\u2193 to navigate \u00b7 enter to continue"]
        self.assertEqual(question(lines), {"title": "Choose the text style", "options": ["Auto", "Dark mode", "Light mode"]})
        self.assertEqual(question(["Pick a model:", "> small", "  large", "", "(Use arrow keys)"]),
                         {"title": "Pick a model:", "options": ["small", "large"]})

    def test_a_yes_or_no_and_press_enter(self):
        self.assertEqual(question(["Overwrite notes.md? [y/N] "]), {"title": "Overwrite notes.md? [y/N]", "options": []})
        self.assertEqual(question(["Signed in.", "", "Press Enter to continue"]), {"title": "Signed in.", "options": []})

    def test_an_agent_at_work_or_at_rest_asks_nothing(self):
        for lines in ([], ["", ""], ["\u203a Ask Codex to do anything", "", "  ? for shortcuts"],
                      ["Here is the plan:", "1. Draw the ferry", "2. Write the title", "", "\u203a "],
                      ["Overwrite? [y/N] y", "Done.", "$ "], ["\u203a 1. Draw it", "  2. Then send it", "", "\u203a Ask Codex", "", "  gpt"],
                      ["  Press enter to see the ferry.", "", "\u203a Ask Codex to do anything"], ["\u2022 Working (12s \u2022 esc to interrupt)"]):
            self.assertIsNone(question(lines), lines)

    def test_a_menu_answered_long_ago_is_not_a_question(self):
        self.assertIsNone(question(["\u203a 1. Yes", "  2. No"] + ["working on it"] * 9))


if __name__ == "__main__":
    unittest.main()
