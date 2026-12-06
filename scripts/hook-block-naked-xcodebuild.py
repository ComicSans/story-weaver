#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. https://mozilla.org/MPL/2.0/.
"""Project PreToolUse hook for Bash. Reuses sudoku-app's shell parser
(ISS-069/ISS-072): examines wrappers, substitutions, shell -c and heredocs.
Blocks direct xcodebuild and mutating simctl; use build.sh/test.sh instead.
Read-only queries and io screenshot are allowed. Like the reference hook,
malformed hook payloads/internal errors fail open; a denial exits with 2.
This is an agent guardrail, not a sandbox for deliberately hidden commands.
"""

from __future__ import annotations

import json
import re
import sys

_MAX_NESTING = 12  # Verschachtelung von $( ) und Backticks im Parser
_MAX_SCRIPT_DEPTH = 8  # Verschachtelung von bash -c / eval

_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\+?=")
_FALLBACK_SPLIT = re.compile(r"&&|\|\||\$\(|\r?\n|[;|(&`)]")

# Platzhalter für eine Kommandosubstitution im Wortinhalt (die Substitution
# selbst wird gesondert geprüft).
_SUBST = "\x00"

_RESERVED = frozenset(
    {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "!", "{", "}"}
)
_SHELLS = frozenset(
    {
        "bash",
        "sh",
        "zsh",
        "dash",
        "ksh",
        "csh",
        "tcsh",
        "fish",
        "ash",
        "mksh",
        "yash",
        "posh",
        "oksh",
        "rbash",
    }
)
# Optionen, deren Argument eine Shell als Skript ausführt (fish, aber auch
# gleichnamige Langformen anderer Shells).
_SHELL_SCRIPT_OPTIONS = ("--command", "--init-command")

# Wrapper, die ein weiteres Kommando ausführen: Name -> (Optionen mit Argument,
# Zahl der Positionsargumente vor dem Kommando).
_WRAPPERS: dict[str, tuple[frozenset[str], int]] = {
    "sudo": (frozenset("-u -g -h -p -C -D -R -T -U -r -t".split()), 0),
    "time": (frozenset(), 0),
    "nice": (frozenset({"-n"}), 0),
    "nohup": (frozenset(), 0),
    "command": (frozenset(), 0),
    "exec": (frozenset({"-a"}), 0),
    "builtin": (frozenset(), 0),
    "arch": (frozenset({"-arch", "-e", "-d"}), 0),
    "timeout": (frozenset({"-k", "-s", "--kill-after", "--signal"}), 1),
    "xargs": (frozenset("-I -n -P -L -s -d -E -a -J".split()), 0),
    "caffeinate": (frozenset({"-t", "-w"}), 0),
    "stdbuf": (frozenset({"-i", "-o", "-e"}), 0),
    "setsid": (frozenset(), 0),
}

# Nur lesende Unterbefehle. `io` wird separat auf `screenshot` eingeschränkt;
# `spawn`, `openurl`, `ui` und andere mutierende Befehle bleiben gesperrt.
_SIMCTL_READONLY = frozenset(
    {"list", "getenv", "get_app_container", "listapps", "appinfo", "help", "pbpaste"}
)
# Unterbefehle, die nur mit einem lesenden Wort erlaubt sind:
# Verb -> (lesendes Wort, verändernde Wörter).
_SIMCTL_CONDITIONAL: dict[str, tuple[str, frozenset[str]]] = {
    "status_bar": ("list", frozenset({"override", "clear"})),
    "privacy": ("get", frozenset({"grant", "revoke", "reset"})),
    "location": ("list", frozenset({"set", "start", "run", "clear"})),
    "runtime": ("list", frozenset({"add", "delete", "set", "dyld_shared_cache"})),
}
_SIMCTL_OPTIONS_WITH_ARG = frozenset({"--set", "--profiles"})

_XCRUN_QUERY = frozenset(
    {"-f", "--find", "--version", "-h", "--help"}
)
_XCRUN_OPTIONS_WITH_ARG = frozenset({"-sdk", "--sdk", "-toolchain", "--toolchain"})

_REDIRECT_OPERATORS = ("&>>", "&>", ">>", ">&", ">|", "<&", "<>", ">", "<")


class _Unparsable(Exception):
    """Die Eingabe lässt sich nicht sicher wie eine Shell lesen."""


class _Heredoc:
    __slots__ = ("delim", "strip_tabs", "quoted", "body")

    def __init__(self, delim: str, strip_tabs: bool, quoted: bool) -> None:
        self.delim = delim
        self.strip_tabs = strip_tabs
        self.quoted = quoted
        self.body = ""


class _Cmd:
    """Ein einfaches Kommando: Wörter ohne Umleitungen, dazu Heredocs und
    Here-Strings, die an seiner stdin hängen."""

    __slots__ = ("words", "heredocs", "herestrings")

    def __init__(self) -> None:
        self.words: list[str] = []
        self.heredocs: list[_Heredoc] = []
        self.herestrings: list[str] = []


def _read_ansi_c(text: str, i: int) -> tuple[str, int]:
    """Inhalt von `$'...'` ab `i` (hinter `$'`), Escape-Folgen dekodiert."""
    n = len(text)
    j = i
    while j < n and text[j] != "'":
        j += 2 if text[j] == "\\" else 1
    if j >= n:
        raise _Unparsable
    raw = text[i:j]
    try:
        decoded = raw.encode("latin-1", "backslashreplace").decode("unicode_escape")
    except Exception:
        decoded = raw
    return decoded, j + 1


def _read_heredoc_word(text: str, i: int) -> tuple[str, bool, int]:
    """Liest das Heredoc-Trennwort ab `i` mit Bashs Quote-Removal. Gibt
    `(wort, gequotet, index_danach)` zurück; ein Wort, das sich nicht sicher
    lesen lässt (Fortsetzungszeile, `$'...'`, offene Quote, leer), ist
    `_Unparsable`."""
    n = len(text)
    out: list[str] = []
    quoted = False
    start = i
    while i < n:
        c = text[i]
        if c in " \t\r\n|&;()<>":
            break
        if c == "\\":
            if i + 1 >= n or text[i + 1] == "\n":
                raise _Unparsable
            out.append(text[i + 1])
            quoted = True
            i += 2
        elif c == "'":
            j = text.find("'", i + 1)
            if j == -1:
                raise _Unparsable
            out.append(text[i + 1 : j])
            quoted = True
            i = j + 1
        elif c == '"':
            i += 1
            closed = False
            while i < n:
                d = text[i]
                if d == "\\" and i + 1 < n and text[i + 1] in '$`"\\':
                    out.append(text[i + 1])
                    i += 2
                    continue
                if d == '"':
                    closed = True
                    i += 1
                    break
                out.append(d)
                i += 1
            if not closed:
                raise _Unparsable
            quoted = True
        elif c == "$" and text[i + 1 : i + 2] in ("'", '"'):
            raise _Unparsable
        else:
            out.append(c)
            i += 1
    if i == start:
        raise _Unparsable
    return "".join(out), quoted, i


def _read_heredoc_bodies(
    text: str, i: int, pending: list[_Heredoc], depth: int
) -> tuple[int, list[_Cmd]]:
    """Liest die Rümpfe der offenen Heredocs ab `i` (Anfang der Zeile nach dem
    Zeilenumbruch). Fehlt eine Terminatorzeile, ist die Eingabe `_Unparsable`.
    Aus einem unquotierten Rumpf kommen die Kommandosubstitutionen zurück."""
    n = len(text)
    extra: list[_Cmd] = []
    for h in pending:
        lines: list[str] = []
        while True:
            if i >= n:
                raise _Unparsable
            j = text.find("\n", i)
            end = n if j == -1 else j
            line = text[i:end]
            i = n if j == -1 else end + 1
            if (line.lstrip("\t") if h.strip_tabs else line) == h.delim:
                break
            lines.append(line)
        h.body = "\n".join(lines)
        if not h.quoted:
            _, sub, _ = _parse_dquote(h.body, 0, depth, stop_at_quote=False)
            extra.extend(sub)
    return i, extra


def _parse_dquote(
    text: str, i: int, depth: int, stop_at_quote: bool = True
) -> tuple[str, list[_Cmd], int]:
    """Inhalt eines doppelt gequoteten Abschnitts ab `i` (hinter dem
    öffnenden `"`). Gibt `(wortinhalt, kommandos_aus_substitutionen,
    index_hinter_dem_schliessenden_anfuehrungszeichen)` zurück. Mit
    `stop_at_quote=False` (unquotierter Heredoc-Rumpf) endet der Abschnitt am
    Textende."""
    out: list[str] = []
    cmds: list[_Cmd] = []
    n = len(text)
    while i < n:
        c = text[i]
        if stop_at_quote and c == '"':
            return "".join(out), cmds, i + 1
        if c == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt in '$`"\\':
                out.append(nxt)
            elif nxt != "\n":
                out.append("\\" + nxt)
            i += 2
            continue
        if c == "$" and text.startswith("$(", i):
            sub, i = _parse_seq(text, i + 2, depth + 1, ")")
            cmds.extend(sub)
            out.append(_SUBST)
            continue
        if c == "`":
            sub, i = _parse_seq(text, i + 1, depth + 1, "`")
            cmds.extend(sub)
            out.append(_SUBST)
            continue
        out.append(c)
        i += 1
    if stop_at_quote:
        raise _Unparsable
    return "".join(out), cmds, i


def _parse_seq(
    text: str, i: int, depth: int, close: str | None
) -> tuple[list[_Cmd], int]:
    """Zerlegt `text` ab `i` in einfache Kommandos (auch die aus
    Substitutionen). Mit `close` (`)` oder Backtick) endet die Folge am
    passenden Zeichen; ohne am Textende. Gibt `(kommandos, index_danach)`
    zurück, bei nicht lesbarer Eingabe `_Unparsable`."""
    if depth > _MAX_NESTING:
        raise _Unparsable
    n = len(text)
    cmds: list[_Cmd] = []
    cmd = _Cmd()
    cur: list[str] = []
    has_cur = False
    redirect: str | None = None  # "drop" (Ziel verwerfen) | "herestring"
    pending: list[_Heredoc] = []
    paren = 0

    def end_word() -> None:
        nonlocal cur, has_cur, redirect
        if not has_cur:
            return
        word = "".join(cur)
        cur = []
        has_cur = False
        if redirect == "drop":
            redirect = None
        elif redirect == "herestring":
            cmd.herestrings.append(word)
            redirect = None
        else:
            cmd.words.append(word)

    def end_cmd() -> None:
        nonlocal cmd, redirect
        end_word()
        redirect = None
        if cmd.words or cmd.heredocs or cmd.herestrings:
            cmds.append(cmd)
        cmd = _Cmd()

    def flush_for_redirect() -> None:
        # Eine reine Ziffer vor `>`/`<` ist die Dateideskriptor-Nummer
        # (`2>&1`), kein Wort.
        nonlocal cur, has_cur
        if has_cur and "".join(cur).isdigit():
            cur = []
            has_cur = False
        else:
            end_word()

    while i < n:
        c = text[i]
        if c == "'":
            j = text.find("'", i + 1)
            if j == -1:
                raise _Unparsable
            cur.append(text[i + 1 : j])
            has_cur = True
            i = j + 1
        elif c == '"':
            s, sub, i = _parse_dquote(text, i + 1, depth)
            cmds.extend(sub)
            cur.append(s)
            has_cur = True
        elif c == "\\":
            if i + 1 < n and text[i + 1] != "\n":
                cur.append(text[i + 1])
                has_cur = True
            i += 2
        elif c == "$":
            nxt = text[i + 1 : i + 2]
            if nxt == "(":
                sub, i = _parse_seq(text, i + 2, depth + 1, ")")
                cmds.extend(sub)
                cur.append(_SUBST)
                has_cur = True
            elif nxt == "'":
                s, i = _read_ansi_c(text, i + 2)
                cur.append(s)
                has_cur = True
            elif nxt == '"':
                i += 1  # `$"..."` (Locale-Text): das `$` entfällt
            else:
                cur.append("$")
                has_cur = True
                i += 1
        elif c == "`":
            if close == "`":
                end_cmd()
                return cmds, i + 1
            sub, i = _parse_seq(text, i + 1, depth + 1, "`")
            cmds.extend(sub)
            cur.append(_SUBST)
            has_cur = True
        elif c in " \t\r":
            end_word()
            i += 1
        elif c == "\n":
            end_cmd()
            i += 1
            if pending:
                i, extra = _read_heredoc_bodies(text, i, pending, depth)
                cmds.extend(extra)
                pending = []
        elif c == "#" and not has_cur:
            j = text.find("\n", i)
            i = n if j == -1 else j
        elif c == ";":
            end_cmd()
            i += 1
        elif c in "<>" or (c == "&" and text[i + 1 : i + 2] == ">"):
            if c in "<>" and text[i + 1 : i + 2] == "(":
                sub, i = _parse_seq(text, i + 2, depth + 1, ")")  # <(...) >(...)
                cmds.extend(sub)
                cur.append(_SUBST)
                has_cur = True
            elif text.startswith("<<<", i):
                flush_for_redirect()
                redirect = "herestring"
                i += 3
            elif text.startswith("<<", i):
                flush_for_redirect()
                strip = text.startswith("<<-", i)
                i += 3 if strip else 2
                while i < n and text[i] in " \t":
                    i += 1
                delim, quoted, i = _read_heredoc_word(text, i)
                heredoc = _Heredoc(delim, strip, quoted)
                cmd.heredocs.append(heredoc)
                pending.append(heredoc)
            else:
                op = next(o for o in _REDIRECT_OPERATORS if text.startswith(o, i))
                flush_for_redirect()
                redirect = "drop"
                i += len(op)
        elif c == "&":
            end_cmd()
            i += 2 if text[i + 1 : i + 2] == "&" else 1
        elif c == "|":
            end_cmd()
            i += 2 if text[i + 1 : i + 2] in ("|", "&") else 1
        elif c == "(":
            end_cmd()
            paren += 1
            i += 1
        elif c == ")":
            end_cmd()
            i += 1
            if paren:
                paren -= 1
            elif close == ")":
                return cmds, i
        else:
            cur.append(c)
            has_cur = True
            i += 1

    if close is not None:
        raise _Unparsable
    end_cmd()
    return cmds, i


def _fallback_cmds(text: str) -> list[_Cmd]:
    """Grobe Zerlegung für nicht lesbare Eingabe: Segmente an Trennern, Wörter
    an Whitespace, Quotezeichen an den Rändern abgestreift."""
    cmds: list[_Cmd] = []
    for segment in _FALLBACK_SPLIT.split(text):
        cmd = _Cmd()
        cmd.words = [w for w in (x.strip("'\"\\") for x in segment.split()) if w]
        cmds.append(cmd)
    return cmds


def _xcodebuild_message() -> str:
    return "Direkter xcodebuild-Aufruf blockiert. ./scripts/build.sh oder ./scripts/test.sh verwenden."


def _simctl_message(verb: str) -> str:
    return (f"Verändernder simctl-Aufruf ('{verb}') blockiert. "
            "Projektgeräte werden ausschließlich über ./scripts/build.sh und ./scripts/test.sh verwaltet.")


def _check_simctl(args: list[str]) -> str | None:
    j = 0
    while j < len(args) and args[j].startswith("-"):
        j += 2 if args[j] in _SIMCTL_OPTIONS_WITH_ARG else 1
    if j >= len(args):
        return None  # `simctl` ohne Unterbefehl gibt nur die Hilfe aus.
    verb, rest = args[j], args[j + 1 :]
    if verb in _SIMCTL_READONLY:
        return None
    if verb == "io" and len(rest) >= 2 and rest[1] == "screenshot":
        return None
    conditional = _SIMCTL_CONDITIONAL.get(verb)
    if conditional is not None:
        reading, mutating = conditional
        if reading in rest and not mutating.intersection(rest):
            return None
    return _simctl_message(verb)


def _skip_xcrun(words: list[str], j: int) -> int | None:
    """Index des Kommandos hinter `xcrun`-Optionen, oder `None`, wenn xcrun
    nur etwas nachschlägt (`--find`, `--show-sdk-path`, ...)."""
    while j < len(words):
        w = words[j]
        if w == "--":
            return j + 1
        if not w.startswith("-") or w == "-":
            return j
        if w in _XCRUN_QUERY or w.startswith("--show-"):
            return None
        j += 2 if w in _XCRUN_OPTIONS_WITH_ARG else 1
    return None


def _skip_wrapper(name: str, words: list[str], j: int) -> int | None:
    with_arg, positional = _WRAPPERS[name]
    while j < len(words):
        w = words[j]
        if w == "--":
            j += 1
            break
        if name == "command" and w in ("-v", "-V"):
            return None  # Nachschlagen, kein Aufruf.
        if w in with_arg:
            j += 2
        elif w.startswith("-") and len(w) > 1:
            j += 1
        else:
            break
    return j + positional


def _skip_env(words: list[str], j: int) -> tuple[int | None, str | None]:
    """`env`-Optionen und Zuweisungen überspringen. Gibt `(index, None)` für
    das Kommando dahinter zurück oder `(None, skript)` bei `-S "..."`."""
    while j < len(words):
        w = words[j]
        if w == "--":
            return j + 1, None
        if w in ("-S", "--split-string"):
            return None, words[j + 1] if j + 1 < len(words) else ""
        if w.startswith("--split-string="):
            return None, w.split("=", 1)[1]
        if w.startswith("-S") and len(w) > 2:
            return None, w[2:]
        if w in ("-u", "--unset", "-C", "--chdir", "-P", "-a"):
            j += 2
        elif w.startswith("-") and len(w) > 1:
            j += 1
        elif _ASSIGN.match(w):
            j += 1
        else:
            break
    return j, None


def _check_shell(words: list[str], i: int, cmd: _Cmd | None, depth: int) -> str | None:
    """`bash -c 'skript'`, `bash skript.sh`, `bash <<EOF ... EOF`."""
    n = len(words)
    is_fish = words[i].rsplit("/", 1)[-1] == "fish"
    j = i + 1
    c_seen = False
    option_scripts: list[str] = []
    while j < n:
        w = words[j]
        if w == "--":
            j += 1
            break
        name, eq, value = w.partition("=")
        if name in _SHELL_SCRIPT_OPTIONS:
            # `--command x`, `--command=x`, `--init-command x`: das Argument
            # führt die Shell aus (fish; bei anderen Shells schadet die
            # Prüfung nicht).
            if eq:
                option_scripts.append(value)
                j += 1
            else:
                if j + 1 < n:
                    option_scripts.append(words[j + 1])
                j += 2
        elif w in ("-o", "-O", "+o", "+O", "--rcfile", "--init-file"):
            j += 2
        elif w.startswith("--"):
            j += 1
        elif w[:1] in ("-", "+") and len(w) > 1:
            if w[0] == "-" and "c" in w[1:]:
                c_seen = True
            if is_fish and w[0] == "-" and "C" in w[1:]:
                # fish `-C cmd` (Init-Kommando); bei bash ist `-C` noclobber.
                if j + 1 < n:
                    option_scripts.append(words[j + 1])
                j += 2
            else:
                j += 1
        else:
            break
    for script in option_scripts:
        violation = _check_script(script, depth + 1)
        if violation:
            return violation
    if c_seen and j < n:
        # Das erste Wort hinter den Optionen (auch hinter `--`) ist das
        # Skript, nicht die Option `--` selbst.
        violation = _check_script(words[j], depth + 1)
        if violation:
            return violation
    # An stdin hängende Rümpfe werden immer geprüft, auch bei `-c`: das
    # Skript kann sie selbst ausführen (`bash -c bash <<EOF`, `sh -c 'exec sh'`,
    # `bash -c 'source /dev/stdin'`). Ohne `-c` ist es ohnehin der Skripttext:
    # `bash -`, `bash -s`, `bash /dev/stdin`, aber auch jede andere Schreibung
    # desselben Geräts (`//dev/stdin`, `/dev/./stdin`, `/dev/fd/3 3<<EOF`).
    # Statt Pfade zu vergleichen, wird der Rumpf immer geprüft; ein harmloser
    # Rumpf an `bash script.sh` bleibt damit erlaubt.
    return _check_stdin_bodies(cmd, depth)


def _check_stdin_bodies(cmd: _Cmd | None, depth: int) -> str | None:
    """Prüft Heredoc-Rümpfe und Here-Strings von `cmd` als Skripttext."""
    if cmd is None:
        return None
    for heredoc in cmd.heredocs:
        violation = _check_script(heredoc.body, depth + 1)
        if violation:
            return violation
    for text in cmd.herestrings:
        violation = _check_script(text, depth + 1)
        if violation:
            return violation
    return None


def _check_find(args: list[str], depth: int) -> str | None:
    for k, w in enumerate(args):
        if w in ("-exec", "-execdir", "-ok", "-okdir"):
            sub: list[str] = []
            for x in args[k + 1 :]:
                if x in (";", "+"):
                    break
                sub.append(x)
            violation = _check_cmd(sub, depth, None)
            if violation:
                return violation
    return None


def _check_cmd(words: list[str], depth: int, cmd: _Cmd | None) -> str | None:
    i = 0
    for _ in range(32):
        while i < len(words) and (words[i] in _RESERVED or _ASSIGN.match(words[i])):
            i += 1
        if i >= len(words):
            return None
        head = words[i]
        # `function name { cmd; }`, `function name() { cmd; }` und
        # `coproc [name] { cmd; }` / `coproc cmd`: der Rumpf steht in der
        # Eingabe und wird gelesen wie ein Kommando dahinter.
        if head == "function":
            i += 2  # `function` und den Namen
            if i < len(words) and words[i] == "()":
                i += 1
            continue
        if head == "coproc":
            i += 1
            if i + 1 < len(words) and words[i + 1] == "{":
                i += 1  # benannter Coprozess: der Name ist kein Kommando
            continue
        base = head.rsplit("/", 1)[-1]

        # Reihenfolge ist Absicht: xcodebuild, simctl, xcrun, Wrapper und
        # Shells werden am Dateinamen erkannt, auch wenn der Pfad `scripts/`
        # oder `..` enthält (`./scripts/../../usr/bin/xcrun simctl ...`).
        # Ein Projektskript (`./scripts/test.sh`) fällt unten durch: sein
        # Inhalt steht nicht in der Eingabe.
        if base == "xcodebuild":
            return _xcodebuild_message()
        if base == "simctl":
            return _check_simctl(words[i + 1 :])
        if base == "xcrun":
            nxt = _skip_xcrun(words, i + 1)
            if nxt is None:
                return None
            i = nxt
            continue
        if base == "env":
            nxt, script = _skip_env(words, i + 1)
            if script is not None:
                return _check_script(script, depth + 1)
            if nxt is None:
                return None
            i = nxt
            continue
        if base in _WRAPPERS:
            nxt = _skip_wrapper(base, words, i + 1)
            if nxt is None:
                return None
            if nxt >= len(words) and base == "sudo":
                # `sudo -s` / `sudo -i` ohne Kommando startet eine Shell,
                # die ein Heredoc oder Here-String als Skript liest.
                return _check_stdin_bodies(cmd, depth)
            i = nxt
            continue
        if base in _SHELLS:
            return _check_shell(words, i, cmd, depth)
        if head in ("source", "."):
            # `source /dev/stdin <<EOF`: der Rumpf wird als Skript gelesen.
            # `source datei` bleibt eine bekannte Lücke.
            return _check_stdin_bodies(cmd, depth)
        if base == "eval":
            return _check_script(" ".join(words[i + 1 :]), depth + 1)
        if base == "find":
            return _check_find(words[i + 1 :], depth)
        return None
    return None


def _check_script(text: str, depth: int) -> str | None:
    if depth > _MAX_SCRIPT_DEPTH:
        # Zu tief verschachtelt, um es zu lesen: nur bei einem Treffer sperren.
        if "xcodebuild" in text:
            return _xcodebuild_message()
        if "simctl" in text:
            return _simctl_message("?")
        return None
    try:
        cmds, _ = _parse_seq(text, 0, 0, None)
    except _Unparsable:
        cmds = _fallback_cmds(text)
    for cmd in cmds:
        violation = _check_cmd(cmd.words, depth, cmd)
        if violation:
            return violation
    return None


def find_violation(command: str) -> str | None:
    """Gibt eine Fehlermeldung zurück, wenn `command` einen nackten
    xcodebuild- oder nicht ausdrücklich lesenden simctl-Aufruf enthält, sonst
    None."""
    return _check_script(command, 0)


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw)
        if payload.get("tool_name") != "Bash":
            return 0
        command = payload["tool_input"]["command"]
        if not isinstance(command, str):
            return 0
    except Exception:
        # Kaputte oder unerwartete Eingabe: fail-open, siehe Kopfkommentar.
        return 0

    try:
        violation = find_violation(command)
    except Exception:
        # Ein Fehler in der Erkennung selbst darf niemals blocken.
        return 0

    if violation is None:
        return 0

    print(violation, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
