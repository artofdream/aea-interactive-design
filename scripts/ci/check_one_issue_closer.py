#!/usr/bin/env python3
"""Fail closed unless a pull-request body closes exactly one GitHub issue.

One issue → one branch → one PR. A multi-item issue must be split first.
Zero closers fails (a PR must name the issue it closes). Two or more fails.
Keep this sensor; do not delete it to go green.

Match GitHub closing keywords immediately followed by a reference:
close/closes/closed, fix/fixes/fixed, resolve/resolves/resolved, then
#N, owner/repo#N, or an http(s) GitHub issues/pull URL (optional colon
after the keyword). Do not treat every #N on a line that merely contains
those words. Only issue and pull URLs count, not commits or other paths.
A same-repo URL is treated as local #N when GITHUB_REPOSITORY is set.
"""

from __future__ import annotations

import os
import re
import sys

# Official GitHub forms: keyword (optional colon) immediately then a ref.
# Extra refs after one keyword may be joined with "," or "and" (Fixes #1, #2).
KEYWORD = re.compile(
    r"(?i)\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\b:?"
)
# owner/repo#N before bare #N so the shorthand is not only partly matched
# when scanned from the start of the token. http and https are both accepted.
# Only /issues/, /pull/, and /pulls/ paths count as closers.
REF = re.compile(
    r"""
    (?:
        (?P<shorthand_repo>[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)
        \#(?P<shorthand_num>\d+)
        |
        https?://github\.com/
        (?P<url_repo>[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)
        /(?:issues|pulls?)/(?P<url_num>\d+)
        |
        \#(?P<local_num>\d+)
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)
# "," or the whole word "and". A token that only begins with "and"
# (andanother/repo#2, android/repo#3) is not another closer.
MORE_REFS = re.compile(r"\s*(?:,|\band\b)\s*")


def _closer_from_match(match: re.Match[str]) -> str:
    if match.group("local_num"):
        repo, number = None, int(match.group("local_num"))
    elif match.group("shorthand_num"):
        repo, number = match.group("shorthand_repo"), int(match.group("shorthand_num"))
    else:
        repo, number = match.group("url_repo"), int(match.group("url_num"))
    this = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not repo or (this and repo.lower() == this.lower()):
        return f"#{number}"
    return f"{repo}#{number}"


def closers_from_body(body: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for keyword in KEYWORD.finditer(body):
        after = body[keyword.end() :]
        space = re.match(r"\s+", after)
        if space is None:
            continue
        cursor = space.end()
        first = REF.match(after, cursor)
        if first is None:
            continue
        while first is not None:
            closer = _closer_from_match(first)
            key = closer.lower()
            if key not in seen:
                seen.add(key)
                found.append(closer)
            cursor = first.end()
            more = MORE_REFS.match(after, cursor)
            if more is None:
                break
            first = REF.match(after, more.end())
    return found


def self_test() -> None:
    saved = os.environ.get("GITHUB_REPOSITORY")
    try:
        os.environ.pop("GITHUB_REPOSITORY", None)

        assert closers_from_body("Closes #12") == ["#12"]
        assert closers_from_body("Closed #12") == ["#12"]
        assert closers_from_body("Fixed #12") == ["#12"]
        assert closers_from_body("Resolved #12") == ["#12"]
        assert closers_from_body("Closes #87. Closes #88.") == ["#87", "#88"]
        assert closers_from_body("See #89 and #108") == []
        assert closers_from_body("Fixes #1, #2") == ["#1", "#2"]
        assert closers_from_body("Closes #113 — do not close later; see #116") == ["#113"]
        assert closers_from_body(
            "Closes https://github.com/artofdream/aea-interactive-design/issues/113"
        ) == ["artofdream/aea-interactive-design#113"]
        assert closers_from_body("Closes: #12") == ["#12"]
        assert closers_from_body("Mention close in passing. See #89.") == []

        # Cross-repo shorthand owner/repo#N (MRC nit on #226).
        assert closers_from_body("Closes other/repo#34") == ["other/repo#34"]
        assert closers_from_body("Fixes acme/tools#9") == ["acme/tools#9"]
        assert check("Closes other/repo#34")[0] == 0

        # http:// issue and pull URLs (MRC nit on #226). https pull URLs too.
        assert closers_from_body(
            "Closes http://github.com/artofdream/aea-interactive-design/issues/113"
        ) == ["artofdream/aea-interactive-design#113"]
        assert closers_from_body(
            "Fixes http://github.com/acme/tools/pull/9"
        ) == ["acme/tools#9"]
        assert closers_from_body(
            "Fixes https://github.com/acme/tools/pulls/9"
        ) == ["acme/tools#9"]
        assert check(
            "Closes http://github.com/artofdream/aea-interactive-design/issues/113"
        )[0] == 0

        # Non-issue/pull URLs are not closers.
        assert closers_from_body(
            "Closes https://github.com/artofdream/aea-interactive-design/commit/abc"
        ) == []
        assert closers_from_body(
            "Closes http://github.com/artofdream/aea-interactive-design/blob/main/README.md"
        ) == []

        # Gate decision: exactly one closer passes; zero or two-plus fail closed.
        assert check("")[0] == 1
        assert check("   \n\n")[0] == 1
        assert check("## Summary\nNo closer here. See #89 and #108.")[0] == 1
        assert "no closing line" in check("")[1]
        assert check("Closes #225")[0] == 0
        assert check("## Summary\nFix the gate.\n\nCloses #225\n")[0] == 0
        assert check("Fixes: #225")[0] == 0
        assert check("Closes #225\nSee #113 for history.")[0] == 0
        assert check("Closes #1\nFixes #2")[0] == 1
        assert check("Fixes #1, #2")[0] == 1
        assert check("Resolves #1 and #2")[0] == 1
        assert "more than one issue" in check("Closes #1\nCloses #2")[1]

        # "and" joins only as a whole word. A later token that merely
        # begins with "and" is not split into a phantom owner/repo#N.
        assert closers_from_body("Closes #1 andanother/repo#2") == ["#1"]
        assert check("Closes #1 andanother/repo#2")[0] == 0
        assert closers_from_body("Closes #1 and #2") == ["#1", "#2"]
        assert check("Closes #1 and #2")[0] == 1
        assert closers_from_body("Closes #1, other/repo#2") == ["#1", "other/repo#2"]
        assert check("Closes #1, other/repo#2")[0] == 1

        # One local closer plus one cross-repo closer must fail, even when
        # the numbers are the same.
        assert check("Closes #12\nCloses other/repo#34")[0] == 1
        assert check("Closes #12\nCloses other/repo#12")[0] == 1
        assert "more than one issue" in check("Closes #12\nCloses other/repo#12")[1]
        assert check("Fixes #1, other/repo#2")[0] == 1
        assert check(
            "Closes #12\nCloses https://github.com/other/repo/issues/12"
        )[0] == 1
        assert check(
            "Closes #12\nCloses http://github.com/other/repo/issues/99"
        )[0] == 1

        # Same-repo URL counts as local #N when GITHUB_REPOSITORY is set.
        os.environ["GITHUB_REPOSITORY"] = "artofdream/aea-interactive-design"
        assert closers_from_body(
            "Closes https://github.com/artofdream/aea-interactive-design/issues/113"
        ) == ["#113"]
        assert closers_from_body(
            "Closes #113\nCloses https://github.com/artofdream/aea-interactive-design/issues/113"
        ) == ["#113"]
        assert check(
            "Closes #113\nCloses http://github.com/artofdream/aea-interactive-design/pull/113"
        )[0] == 0
        # A different repo stays a second closer.
        assert check(
            "Closes #12\nCloses https://github.com/other/repo/issues/12"
        )[0] == 1
    finally:
        if saved is None:
            os.environ.pop("GITHUB_REPOSITORY", None)
        else:
            os.environ["GITHUB_REPOSITORY"] = saved


def check(body: str) -> tuple[int, str]:
    """Return (exit code, message) for a PR body. Exactly one closer passes."""
    closers = closers_from_body(body)
    if not closers:
        return 1, (
            "PR body has no closing line. Add exactly one line such as "
            "`Closes #N` (keywords: close/closes/closed, fix/fixes/fixed, "
            "resolve/resolves/resolved). One finding → one issue → "
            "one branch → one PR."
        )
    if len(closers) > 1:
        return 1, (
            "PR body closes more than one issue: "
            + ", ".join(closers)
            + ". Split the items: one issue → one branch → one PR."
        )
    return 0, f"closers={closers[0]}; exactly-one OK"


def main() -> int:
    if "--self-test" in sys.argv:
        self_test()
        print("self-test OK")
        return 0
    code, message = check(os.environ.get("PR_BODY", ""))
    print(message)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
