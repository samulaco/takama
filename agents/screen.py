"""What a terminal shows right now, and whether it waits there for a person's choice.

``Screen`` follows the cursor moves and erasing that command lines use to draw. ``question`` reads its lines and finds a
menu, a yes or no, or "press enter". It knows no brand's words, so a new question of the same shape is found too.
"""
from __future__ import annotations

import codecs
import re
import unicodedata

TOKEN = re.compile(r"\x1b\[([?>=<!]?)([\d;:]*)[ -/]*([@-~])"      # a command with numbers: move, erase, color
                   r"|\x1b[\]PX^_][^\x07\x1b]*(?:\x07|\x1b\\)"       # a title, a link and other strings
                   r"|\x1b[ #%()*+][@-~]|\x1b([^\[\]PX^_ #%()*+])"   # a short command
                   r"|([\x00-\x1a\x1c-\x1f\x7f])|([^\x00-\x1f\x7f]+)")
UNFINISHED = 4096  # characters of a command still arriving; more is not a command

MARK = "›❯▶➤→●>*"
CHOSEN = re.compile(r"^([\s│┃|]*)[›❯▶➤→●>]\s+(\S.*)$")
OPTION = re.compile(r"^[\s│┃|]*([" + MARK + r"]?)\s*(\d)[.)]\s+(\S.*?)[\s│┃|]*$")
YES_NO = re.compile(r"[\[(]\s*y(?:es)?\s*/\s*n(?:o)?\s*[\])]\s*[?:>]?\s*$", re.I)
ENTER = re.compile(r"\b(?:press|hit) (?:enter|return|any key)\b|\benter (?:to )?(?:confirm|select|continue)\b"
                   r"|\buse (?:the )?arrow keys\b", re.I)
WRITING = re.compile(r"^[\s│┃|]*[›❯](?:\s|$)")  # where the person writes to the agent: below it nothing is asked
FRAME = re.compile(r"^[\s─━═╌╍┄┅╭╮╰╯┌┐└┘│┃|▔▁_-]*$")
TITLE_MAX = 140


class Screen:
    """The visible lines of one terminal, kept up to date from its output."""

    def __init__(self, cols=120, rows=32):
        self.cols, self.rows = cols, rows
        self._decode = codecs.getincrementaldecoder("utf-8")("replace").decode
        self._rest = ""
        self._saved = (0, 0)
        self._clear()

    def _clear(self):
        self.grid = [[" "] * self.cols for _ in range(self.rows)]
        self.x = self.y = 0
        self.top, self.bottom = 0, self.rows - 1  # the part that scrolls

    def resize(self, cols, rows):
        """Keep what still fits. The program draws itself again after a resize."""
        old = self.grid[-rows:] if self.y >= rows else self.grid[:rows]
        self.y = min(self.y, rows - 1)
        self.x = min(self.x, cols - 1)
        self.cols, self.rows = cols, rows
        self.grid = [(line + [" "] * cols)[:cols] for line in old] + [[" "] * cols for _ in range(rows - len(old))]
        self.top, self.bottom = 0, rows - 1

    def lines(self):
        return ["".join(line).rstrip() for line in self.grid]

    def feed(self, data):
        text, at = self._rest + self._decode(data), 0
        self._rest = ""
        while at < len(text):
            found = TOKEN.match(text, at)
            if not found:
                if text[at] == "\x1b" and len(text) - at < UNFINISHED:
                    self._rest = text[at:]
                    return
                at += 1
                continue
            at = found.end()
            private, numbers, command, short, control, words = found.groups()
            if words:
                self._write(words)
            elif control:
                self._control(control)
            elif command:
                self._command(private, [int(n) if n.isdigit() else 0 for n in re.split("[;:]", numbers)], command)
            elif short:
                self._short(short)

    # -- drawing -----------------------------------------------------------------------------------

    def _write(self, words):
        for char in words:
            if unicodedata.combining(char) or char in "\ufe0f\u200d":
                continue
            wide = 2 if unicodedata.east_asian_width(char) in "WF" else 1
            if self.x + wide > self.cols:
                self.x = 0
                self._down()
            self.grid[self.y][self.x] = char
            if wide == 2 and self.x + 1 < self.cols:
                self.grid[self.y][self.x + 1] = ""
            self.x += wide

    def _down(self):
        if self.y == self.bottom:
            self._scroll(1)
        elif self.y < self.rows - 1:
            self.y += 1

    def _scroll(self, count, top=None):
        """Move the lines of the scrolling part up, or down when ``count`` is below zero."""
        top = self.top if top is None else top
        for _ in range(min(abs(count), self.bottom - top + 1)):
            if count > 0:
                del self.grid[top]
                self.grid.insert(self.bottom, [" "] * self.cols)
            else:
                del self.grid[self.bottom]
                self.grid.insert(top, [" "] * self.cols)

    def _control(self, char):
        if char == "\r":
            self.x = 0
        elif char in "\n\x0b\x0c":
            self._down()
        elif char == "\b":
            self.x = max(0, min(self.x, self.cols) - 1)
        elif char == "\t":
            self.x = min(self.cols - 1, (self.x // 8 + 1) * 8)

    def _short(self, char):
        if char == "7":
            self._saved = (self.x, self.y)
        elif char == "8":
            self.x, self.y = min(self._saved[0], self.cols - 1), min(self._saved[1], self.rows - 1)
        elif char == "c":
            self._clear()
        elif char in "DE":
            self.x = 0 if char == "E" else self.x
            self._down()
        elif char == "M":
            if self.y == self.top:
                self._scroll(-1)
            else:
                self.y = max(0, self.y - 1)

    def _command(self, private, numbers, command):
        if private:
            if private == "?" and command in "hl" and {47, 1047, 1049} & set(numbers):
                self._clear()  # the full-screen page opens or closes; the program draws the rest again
            return
        n = max(1, numbers[0])
        if command in "Hf":
            self.y = min(self.rows, n) - 1
            self.x = min(self.cols, max(1, numbers[1] if len(numbers) > 1 else 1)) - 1
        elif command in "AF":
            self.y = max(0, self.y - n)
        elif command in "BeE":
            self.y = min(self.rows - 1, self.y + n)
        elif command in "Ca":
            self.x = min(self.cols - 1, self.x + n)
        elif command == "D":
            self.x = max(0, min(self.x, self.cols - 1) - n)
        elif command in "G`":
            self.x = min(self.cols, n) - 1
        elif command == "d":
            self.y = min(self.rows, n) - 1
        elif command in "JK":
            self._erase(numbers[0], whole=command == "J")
        elif command == "X":
            self._blank(self.y, self.x, self.x + n)
        elif command == "P":
            line = self.grid[self.y]
            del line[self.x:self.x + n]
            line.extend([" "] * (self.cols - len(line)))
        elif command == "@":
            line = self.grid[self.y]
            line[self.x:self.x] = [" "] * n
            del line[self.cols:]
        elif command in "LM" and self.top <= self.y <= self.bottom:
            self._scroll(n if command == "M" else -n, top=self.y)
        elif command in "ST":
            self._scroll(n if command == "S" else -n)
        elif command == "r":
            last = numbers[1] if len(numbers) > 1 and numbers[1] else self.rows
            self.top, self.bottom = min(n, self.rows) - 1, min(last, self.rows) - 1
            if self.top >= self.bottom:
                self.top, self.bottom = 0, self.rows - 1
            self.x = self.y = 0
        elif command == "s":
            self._saved = (self.x, self.y)
        elif command == "u":
            self.x, self.y = min(self._saved[0], self.cols - 1), min(self._saved[1], self.rows - 1)
        if command in "EF":
            self.x = 0

    def _blank(self, y, start, end):
        end = min(end, self.cols)
        self.grid[y][start:end] = [" "] * max(0, end - start)

    def _erase(self, how, whole):
        """From the cursor on (0), up to it (1) or everything (2): of the line, or of the ``whole`` screen."""
        if how in (0, 2, 3) and whole:
            for y in range(self.y + 1, self.rows):
                self._blank(y, 0, self.cols)
        if how in (1, 2, 3) and whole:
            for y in range(self.y):
                self._blank(y, 0, self.cols)
        self._blank(self.y, 0 if how else self.x, self.cols if how != 1 else self.x + 1)


# -- the question ----------------------------------------------------------------------------------

def question(lines):
    """{"title", "options"} when these lines wait for a person's choice, else None. A numbered list counts as a menu only
    with a mark beside one of its lines, so an agent's own list is not taken for a question."""
    lines = [line.rstrip() for line in lines]
    while lines and FRAME.match(lines[-1]):
        lines.pop()
    menu = _menu(lines)
    if menu:
        first, options = menu
        return {"title": _title(lines[:first]) or "Choose one", "options": options}
    for at in range(len(lines) - 1, max(-1, len(lines) - 4), -1):
        if YES_NO.search(lines[at]):
            return {"title": _clean(lines[at])[:TITLE_MAX], "options": []} if at == len(lines) - 1 else None
        if ENTER.search(lines[at]):
            first, options = _list(lines[:at]) or (at, [])
            return {"title": _title(lines[:first]) or _clean(lines[at])[:TITLE_MAX], "options": options}
        if WRITING.match(lines[at]):
            return None
    return None


def _menu(lines):
    """(line of the first option, option texts) of the last marked menu, or None. Lines between options describe them."""
    found = [(at, *match.groups()) for at, match in ((i, OPTION.match(line)) for i, line in enumerate(lines)) if match]
    runs = []
    for item in found:
        if runs and int(item[2]) == int(runs[-1][-1][2]) + 1 and item[0] - runs[-1][-1][0] <= 5:
            runs[-1].append(item)
        elif item[2] == "1":
            runs.append([item])
    if not runs:
        return None
    run, below = runs[-1], lines[runs[-1][-1][0] + 1:]
    if len(run) < 2 or sum(1 for item in run if item[1]) != 1 or len(below) > 8 or any(WRITING.match(line) for line in below):
        return None
    return run[0][0], [_clean(item[3])[:90] for item in run]


def _list(lines):
    """(line of the first option, option texts) of a menu without numbers, above a line like "enter to continue": the marked
    line and those around it that stand further in than its mark. None without a marked line."""
    at = next((i for i in range(len(lines) - 1, -1, -1) if CHOSEN.match(lines[i])), None)
    if at is None:
        return None
    edge = len(CHOSEN.match(lines[at]).group(1))

    def belongs(i):
        text = re.sub(r"[│┃|]", " ", lines[i])
        return not FRAME.match(lines[i]) and len(text) - len(text.lstrip()) > edge
    first = last = at
    while first > 0 and belongs(first - 1):
        first -= 1
    while last + 1 < len(lines) and belongs(last + 1):
        last += 1
    options = [CHOSEN.match(lines[i]).group(2) if i == at else lines[i] for i in range(first, last + 1)]
    return first, [_clean(text).lstrip("✔✓ ")[:90] for text in options][:9]


def _clean(line):
    return re.sub(r"\s+", " ", re.sub(r"[│┃╭╮╰╯─━]", " ", line)).strip()


def _title(above):
    """What is asked, from the text above a menu: a line with a question or exclamation mark, else the first line of the
    last block, so not its details. Lines with a web address are left out."""
    blocks, block = [], []
    for line in above + [""]:
        text = "" if FRAME.match(line) else _clean(line)
        if text and "://" not in text:
            block.append(text)
        elif not text and block:
            blocks.append(block)
            block = []
    if not blocks:
        return ""
    asked = next((line for part in reversed(blocks[-3:]) for line in part if "?" in line or "!" in line), None)
    return (asked or blocks[-1][0])[:TITLE_MAX]
