#!/usr/bin/env python3
"""Fail closed if an ADR cites a requirement ID that docs/srs.md does not define.

Every ADR under docs/adr/, including subfolders, is a Markdown file whose
basename matches NNNN-slug.md (four digits, a hyphen, and a non-empty
slug), the same pattern as 0001-stack-react-flask-postgresql.md.
Each ADR must have exactly one line starting with "Related requirements:".
The value is either the single word "none" or a comma-separated list of
official IDs such as "FR-9, NFR-5". Each ID must exist as a **FR-n:** /
**NFR-n:** freeze entry in docs/srs.md. A "Related requirements:" line
inside a fenced code block does not count.

Recognized non-ADR Markdown (README.md, index.md, template.md, and
_-prefixed drafts) is skipped. Any other *.md file under docs/adr/ fails
closed, so a misnamed ADR is not silently skipped.

Fail closed: a missing or unparsable docs/srs.md, a missing docs/adr/
directory, no NNNN-slug.md ADR, a stray Markdown file, an ADR without
the line, an unknown ID (FR-19, NFR-10, ...), or a token that is not an
ID all exit non-zero. Do not invent IDs. Keep this sensor; do not delete
it to go green.
"""

from __future__ import annotations

import io
import re
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRS_PATH = Path("docs") / "srs.md"
ADR_DIR = Path("docs") / "adr"
INDEX_NAME = "README.md"
# Existing ADRs are 0001-stack-react-flask-postgresql.md .. 0007-...
ADR_FILENAME = re.compile(r"^[0-9]{4}-.+\.md$")
# Basename allowlist for non-ADR Markdown (templates, indexes). Drafts
# use a leading underscore instead of a fixed name.
NON_ADR_NAMES = frozenset({INDEX_NAME, "index.md", "template.md"})

PREFIX = "Related requirements:"
# Freeze entries are written as **FR-n:** / **NFR-n:** (same marker CI's
# srs-present job requires). Substring matches like "FR-1..FR-18" do not count.
SRS_ENTRY = re.compile(r"\*\*((?:FR|NFR)-[1-9][0-9]*):\*\*")
ID_TOKEN = re.compile(r"^(?:FR|NFR)-[1-9][0-9]*$")


class CheckError(Exception):
    """A fail-closed finding."""


def srs_ids_from_text(text: str) -> set[str]:
    ids = set(SRS_ENTRY.findall(text))
    has_fr = any(i.startswith("FR-") for i in ids)
    has_nfr = any(i.startswith("NFR-") for i in ids)
    if not (has_fr and has_nfr):
        raise CheckError(
            "docs/srs.md has no **FR-n:** and **NFR-n:** freeze entries. "
            "Fail closed: cannot verify ADR requirement IDs."
        )
    return ids


# CommonMark-style fence opener/closer: 0-3 spaces, then 3+ backticks or tildes.
_FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})")


def related_lines(text: str) -> list[str]:
    """Return Related requirements: lines that sit outside fenced code blocks."""
    found: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for line in text.splitlines():
        match = _FENCE.match(line)
        if match:
            marker = match.group(2)
            char, length = marker[0], len(marker)
            if not in_fence:
                in_fence = True
                fence_char = char
                fence_len = length
                continue
            # Closing fence: same character, at least as long, no info string.
            rest = line[match.end() :].strip()
            if char == fence_char and length >= fence_len and rest == "":
                in_fence = False
                fence_char = ""
                fence_len = 0
            continue
        if in_fence:
            continue
        if line.startswith(PREFIX):
            found.append(line)
    return found


def parse_related(line: str) -> list[str]:
    """Return cited IDs; [] for "none". Raise CheckError on bad syntax."""
    value = line[len(PREFIX) :].strip()
    if not value:
        raise CheckError("empty 'Related requirements:' value (write 'none' if none apply)")
    if value == "none":
        return []
    tokens = [t.strip() for t in value.split(",")]
    bad = [t for t in tokens if not ID_TOKEN.match(t)]
    if bad:
        raise CheckError(
            "not an official ID token: "
            + ", ".join(repr(t) for t in bad)
            + " (use e.g. 'FR-9, NFR-5' or 'none')"
        )
    return tokens


def adr_name(root: Path, path: Path) -> str:
    """Stable path label relative to the repo root, using POSIX separators."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def check_adr_text(name: str, text: str, srs_ids: set[str]) -> list[str]:
    """Return a list of problems for one ADR (empty list = OK)."""
    lines = related_lines(text)
    if not lines:
        return [f"{name}: missing a line starting with '{PREFIX}'"]
    if len(lines) > 1:
        return [f"{name}: {len(lines)} '{PREFIX}' lines; keep exactly one"]
    try:
        cited = parse_related(lines[0])
    except CheckError as exc:
        return [f"{name}: {exc}"]
    unknown = [i for i in cited if i not in srs_ids]
    if unknown:
        return [
            f"{name}: ID(s) not defined in docs/srs.md: "
            + ", ".join(unknown)
            + ". Do not invent FR/NFR IDs."
        ]
    return []


def load_srs_ids(root: Path) -> set[str]:
    path = root / SRS_PATH
    if not path.is_file():
        raise CheckError("docs/srs.md is missing. Fail closed: no ID freeze, no ADR check.")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CheckError(f"docs/srs.md is unreadable ({exc}). Fail closed.") from exc
    return srs_ids_from_text(text)


def is_recognized_non_adr(name: str) -> bool:
    """Return True for an index, template, or _-prefixed draft Markdown file."""
    if name in NON_ADR_NAMES:
        return True
    return name.startswith("_") and name.endswith(".md")


def adr_files(root: Path) -> list[Path]:
    directory = root / ADR_DIR
    if not directory.is_dir():
        raise CheckError("docs/adr/ is missing. Fail closed: ADRs are required (#227).")
    markdown = sorted(directory.rglob("*.md"))
    files = [p for p in markdown if ADR_FILENAME.match(p.name)]
    stray = [
        adr_name(root, p)
        for p in markdown
        if not ADR_FILENAME.match(p.name) and not is_recognized_non_adr(p.name)
    ]
    if stray:
        raise CheckError(
            "docs/adr/ has Markdown file(s) that are not NNNN-slug.md ADRs "
            "and not a recognized index, template, or _-prefixed draft: "
            + ", ".join(stray)
            + ". Rename ADRs to NNNN-slug.md (e.g. 0008-example.md), or use "
            "README.md, index.md, template.md, or an _-prefixed draft."
        )
    if not files:
        raise CheckError("docs/adr/ has no ADR files. Fail closed.")
    return files


def run(root: Path) -> int:
    try:
        srs_ids = load_srs_ids(root)
        files = adr_files(root)
    except CheckError as exc:
        print(str(exc))
        return 1
    problems: list[str] = []
    cited_total: set[str] = set()
    for path in files:
        name = adr_name(root, path)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"{name}: unreadable ({exc})")
            continue
        found = check_adr_text(name, text, srs_ids)
        problems.extend(found)
        if not found:
            cited_total.update(parse_related(related_lines(text)[0]))
            print(f"{name}: {related_lines(text)[0]}")
    if problems:
        for problem in problems:
            print(problem)
        print(f"ADR requirement check FAILED ({len(problems)} problem(s)).")
        return 1
    print(
        f"adrs={len(files)} srs_ids={len(srs_ids)} cited_ids={len(cited_total)}; "
        "every Related requirements ID exists in docs/srs.md"
    )
    return 0


def _expect_error(fn, *args) -> str:
    try:
        fn(*args)
    except CheckError as exc:
        return str(exc)
    raise AssertionError(f"expected CheckError from {fn.__name__}{args!r}")


def _run_quiet(root: Path) -> int:
    with redirect_stdout(io.StringIO()):
        return run(root)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def self_test() -> None:
    srs = "- **FR-1:** a\n- **FR-9:** b\n- **NFR-5:** c\nRange FR-1..FR-18 and FR-19 prose.\n"
    ids = srs_ids_from_text(srs)
    assert ids == {"FR-1", "FR-9", "NFR-5"}, ids
    # Range or prose mentions are not freeze entries; FR-19 is not defined.
    assert "FR-19" not in ids
    assert "freeze entries" in _expect_error(srs_ids_from_text, "no entries, FR-1..FR-18")
    assert "freeze entries" in _expect_error(srs_ids_from_text, "- **FR-1:** only FR\n")

    assert parse_related("Related requirements: FR-9, NFR-5") == ["FR-9", "NFR-5"]
    assert parse_related("Related requirements: none") == []
    assert parse_related("Related requirements:FR-1") == ["FR-1"]
    assert "empty" in _expect_error(parse_related, "Related requirements:   ")
    assert "not an official ID" in _expect_error(parse_related, "Related requirements: FR9")
    assert "not an official ID" in _expect_error(parse_related, "Related requirements: FR-1 and FR-9")
    assert "not an official ID" in _expect_error(parse_related, "Related requirements: none, FR-1")
    assert "not an official ID" in _expect_error(parse_related, "Related requirements: FR-01")
    assert "not an official ID" in _expect_error(parse_related, "Related requirements: FR-1,")

    ok = "# ADR\n\nRelated requirements: FR-1, NFR-5\n"
    assert check_adr_text("a.md", ok, ids) == []
    assert check_adr_text("b.md", "Related requirements: none\n", ids) == []
    invented = check_adr_text("c.md", "Related requirements: FR-19, NFR-10\n", ids)
    assert invented and "FR-19" in invented[0] and "NFR-10" in invented[0], invented
    missing = check_adr_text("d.md", "# ADR\n**Related requirements:** FR-1\n", ids)
    assert missing and "missing" in missing[0], missing
    indented = check_adr_text("e.md", "  Related requirements: FR-1\n", ids)
    assert indented and "missing" in indented[0], indented
    twice = check_adr_text("f.md", "Related requirements: FR-1\nRelated requirements: FR-9\n", ids)
    assert twice and "exactly one" in twice[0], twice

    # Fenced-code lines are not real Related requirements fields (issue #242).
    # A fenced invented ID and no real field must be "missing", not a fail on FR-19.
    fenced_only = "# ADR\n\n```\nRelated requirements: FR-19\n```\n"
    fenced_missing = check_adr_text("g.md", fenced_only, ids)
    assert fenced_missing and "missing" in fenced_missing[0], fenced_missing
    # A fenced valid line must not satisfy the field on its own.
    fenced_valid = "# ADR\n\n```\nRelated requirements: FR-1\n```\n"
    fenced_valid_missing = check_adr_text("h.md", fenced_valid, ids)
    assert fenced_valid_missing and "missing" in fenced_valid_missing[0], fenced_valid_missing
    # A real field plus a fenced example is still exactly one line (not a false fail).
    real_plus_fenced = "Related requirements: FR-1\n\n```\nRelated requirements: FR-19\n```\n"
    assert check_adr_text("i.md", real_plus_fenced, ids) == []
    # Tilde fences and an unclosed fence are also ignored.
    tilde = "Related requirements: FR-1\n\n~~~\nRelated requirements: FR-19\n~~~\n"
    assert check_adr_text("j.md", tilde, ids) == []
    unclosed = "# ADR\n\n```\nRelated requirements: FR-19\n"
    unclosed_missing = check_adr_text("k.md", unclosed, ids)
    assert unclosed_missing and "missing" in unclosed_missing[0], unclosed_missing

    # Fail closed on a repo root with no docs/srs.md or no docs/adr/.
    empty_root = Path(__file__).resolve().parent / "__adr_self_test_no_such_dir__"
    assert "missing" in _expect_error(load_srs_ids, empty_root)
    assert "missing" in _expect_error(adr_files, empty_root)

    # Nested ADR files must be scanned (issue #241).
    # A valid top-level ADR plus a nested invented ID must fail;
    # Path.glob("*.md") would skip the nested file and pass.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write(root / "docs" / "srs.md", "- **FR-1:** a\n- **NFR-5:** c\n")
        _write(root / "docs" / "adr" / "README.md", "# Index\n")
        _write(root / "docs" / "adr" / "0001-top.md", "Related requirements: FR-1\n")
        _write(
            root / "docs" / "adr" / "nested" / "0002-nested.md",
            "Related requirements: FR-19\n",
        )
        names = [adr_name(root, p) for p in adr_files(root)]
        assert names == [
            "docs/adr/0001-top.md",
            "docs/adr/nested/0002-nested.md",
        ], names
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = run(root)
        assert code == 1, (code, buf.getvalue())
        assert "docs/adr/nested/0002-nested.md" in buf.getvalue()
        assert "FR-19" in buf.getvalue()

    # A valid ADR only in a subfolder is enough (no silent empty top-level).
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write(root / "docs" / "srs.md", "- **FR-1:** a\n- **NFR-5:** c\n")
        _write(root / "docs" / "adr" / "README.md", "# Index\n")
        _write(
            root / "docs" / "adr" / "nested" / "0001-only.md",
            "Related requirements: FR-1\n",
        )
        names = [adr_name(root, p) for p in adr_files(root)]
        assert names == ["docs/adr/nested/0001-only.md"], names
        assert _run_quiet(root) == 0

    # Non-ADR Markdown is skipped by name (issue #248).
    # A subfolder template, an index, and a _-prefixed draft are not ADRs.
    # A valid nested NNNN-slug.md ADR is still checked and can pass.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write(root / "docs" / "srs.md", "- **FR-1:** a\n- **NFR-5:** c\n")
        _write(root / "docs" / "adr" / "README.md", "# Index\n")
        _write(root / "docs" / "adr" / "nested" / "index.md", "# Nested index\n")
        _write(
            root / "docs" / "adr" / "nested" / "template.md",
            "Related requirements: FR-19\n",
        )
        _write(
            root / "docs" / "adr" / "nested" / "_draft.md",
            "Related requirements: FR-19\n",
        )
        _write(
            root / "docs" / "adr" / "nested" / "0001-only.md",
            "Related requirements: FR-1\n",
        )
        names = [adr_name(root, p) for p in adr_files(root)]
        assert names == ["docs/adr/nested/0001-only.md"], names
        assert _run_quiet(root) == 0

    # A nested invented-ID ADR still fails, even with a template and index beside it.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write(root / "docs" / "srs.md", "- **FR-1:** a\n- **NFR-5:** c\n")
        _write(root / "docs" / "adr" / "nested" / "index.md", "# Index\n")
        _write(
            root / "docs" / "adr" / "nested" / "template.md",
            "Related requirements: FR-19\n",
        )
        _write(
            root / "docs" / "adr" / "nested" / "0002-nested.md",
            "Related requirements: FR-19\n",
        )
        names = [adr_name(root, p) for p in adr_files(root)]
        assert names == ["docs/adr/nested/0002-nested.md"], names
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = run(root)
        assert code == 1, (code, buf.getvalue())
        out = buf.getvalue()
        assert "docs/adr/nested/0002-nested.md" in out
        assert "FR-19" in out
        assert "template.md" not in out
        assert "index.md" not in out

    # A Markdown file that is not NNNN-slug.md and not a recognized
    # index/template/draft fails closed (no silent skip).
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write(root / "docs" / "srs.md", "- **FR-1:** a\n- **NFR-5:** c\n")
        _write(root / "docs" / "adr" / "0001-top.md", "Related requirements: FR-1\n")
        _write(root / "docs" / "adr" / "nested" / "notes.md", "# Notes\n")
        err = _expect_error(adr_files, root)
        assert "docs/adr/nested/notes.md" in err, err
        assert _run_quiet(root) == 1

    # A misnamed ADR (wrong pattern) also fails closed, not a silent skip.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write(root / "docs" / "srs.md", "- **FR-1:** a\n- **NFR-5:** c\n")
        _write(root / "docs" / "adr" / "8-short.md", "Related requirements: FR-1\n")
        err = _expect_error(adr_files, root)
        assert "docs/adr/8-short.md" in err, err
        assert _run_quiet(root) == 1


def main() -> int:
    if "--self-test" in sys.argv:
        self_test()
        print("self-test OK")
        return 0
    return run(REPO_ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
