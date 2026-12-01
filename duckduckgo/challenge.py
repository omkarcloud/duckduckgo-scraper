"""The JavaScript challenge duckduckgo puts in front of a result list.

Asked for results past the first page (and now and then for the first),
links.duckduckgo.com/d.js answers HTTP 202 with a short obfuscated script
instead of the list. In a browser the script works out a number and asks
d.js again with it (`jsa=`); that second call returns the list.

The number is a chain of steps over a start value: multiply, or add the
LENGTH of element.innerHTML after the browser parsed a broken HTML
fragment into a <div>. The fragments are always the same four (13
challenges read on 2026-12-01, each solved to the browser's own answer), so
their lengths are a table here and no HTML parser is needed. The step
names and the string table of the script change with every answer, which
is why the script itself is run: by Node (it is in the service image), in
an empty context of its own (challenge_runner.js), with a stripped
environment and a time limit.

    solve(script) -> the link to ask next ("/d.js?...&jsa=...")
"""
import json
import os
import shutil
import subprocess

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "challenge_runner.js")
RUN_TIMEOUT = 15        # seconds for one Node run (a solve takes ~0.1 s)

# element.innerHTML.length after `div.innerHTML = <fragment>` in a browser
# (Chrome 158 and an HTML5 parser agree, 2026-12-01)
FRAGMENT_LENGTHS = {
    "<div><div></div><div></div": 33,       # <div><div></div><div></div></div>
    "<li><div></li><li></div": 29,          # <li><div></div></li><li></li>
    "<br><div></br><br></div": 23,          # <br><div><br><br></div>
    "<p><div></p><p></div": 32,             # <p></p><div><p></p><p></p></div>
}


class ChallengeError(Exception):
    """The challenge could not be solved: Node is missing, the script failed,
    or it measures a fragment that is not in the table."""


_node = None


def node_path():
    """Where Node is, or None."""
    global _node
    if _node is None:
        _node = shutil.which("node") or ""
    return _node or None


def is_challenge(text):
    """True for the script d.js answers in place of results: it computes
    `jsa` and hands the next link to DDG.deep.initialize."""
    head = (text or "")[:400]
    return "let jsa" in head and "DDG.deep.initialize" in text


def solve(script):
    """The link the challenge asks next, with its answer in `jsa`: a path
    and query on links.duckduckgo.com. Raises ChallengeError."""
    node = node_path()
    if not node:
        raise ChallengeError("node is not installed: the result-list challenge cannot be solved")
    try:
        done = subprocess.run([node, RUNNER, json.dumps(FRAGMENT_LENGTHS)], input=script, capture_output=True, text=True,
                              timeout=RUN_TIMEOUT, env={"PATH": os.path.dirname(node)})
    except (OSError, subprocess.SubprocessError) as e:
        raise ChallengeError(f"the challenge run failed: {type(e).__name__}: {e}")
    try:
        out = json.loads(done.stdout)
    except ValueError:
        raise ChallengeError(f"the challenge run printed no result: {(done.stderr or done.stdout)[:200]!r}")
    if out.get("unknown"):
        raise ChallengeError(f"the challenge measures a fragment that is not in the table: {out['unknown'][0]!r}")
    link = out.get("link")
    if out.get("error") or not link or "jsa=" not in link or link.endswith("jsa=-1"):
        raise ChallengeError(f"the challenge gave no answer: {out.get('error') or link!r}")
    return link
