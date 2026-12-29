"""Runs the tests in several processes at once, which takes a fraction of the time. Every test still runs once.

    python tools/test.py                    the server tests, then the browser tests
    python tools/test.py server             only those, or `browser`
    python tools/test.py browser --part 1/3 --jobs 2      a third of them, in two processes: CI does so on three machines
    python tools/test.py server -- -k name  what is after -- goes to pytest
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KINDS = {"server": "not browser", "browser": "browser"}
NO_TESTS = 5        # pytest's exit code when a part has none, as with few tests


def fraction(text):
    this, of = (int(n) for n in text.split("/"))
    if not 1 <= this <= of:
        raise ValueError(text)
    return this, of


def run(kind, jobs, part, more):
    """Whether all passed. The output of a process is shown when it is done, so that they do not mix."""
    this, of = part
    began, running = time.monotonic(), []
    with tempfile.TemporaryDirectory() as folder:
        for job in range(jobs):
            out = open(Path(folder) / f"{job}.txt", "w+", encoding="utf-8", errors="replace")
            command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--part", f"{job * of + this}/{jobs * of}", "-m", KINDS[kind], *more]
            running.append((subprocess.Popen(command, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUTF8": "1"}), out))
        codes, passed, skipped = [], 0, 0
        try:
            for process, out in running:
                codes.append(process.wait())
                out.seek(0)
                text = out.read()
                last = text.strip().rsplit("\n", 1)[-1]
                passed += sum(map(int, re.findall(r"(\d+) passed", last)))
                skipped += sum(map(int, re.findall(r"(\d+) skipped", last)))
                if codes[-1] not in (0, NO_TESTS):
                    print(text, flush=True)
        finally:        # also after Ctrl+C
            for process, out in running:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                out.close()
    good = all(code in (0, NO_TESTS) for code in codes) and passed > 0
    print(f"{kind}: {'all passed' if good else 'FAILED'}, {passed} passed, {skipped} skipped, {time.monotonic() - began:.0f} s in {jobs} processes", flush=True)
    return good


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", nargs="?", choices=KINDS)
    parser.add_argument("--part", type=fraction, default=(1, 1), metavar="N/M", help="only every Mth test, for several machines")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) * 5 // 8), help="how many processes (default: %(default)s)")
    sys.stdout.reconfigure(errors="replace")        # a pipe on Windows has few letters
    own, more = sys.argv[1:], []
    if "--" in own:
        own, more = own[:own.index("--")], own[own.index("--") + 1:]
    asked = parser.parse_args(own)
    if asked.jobs < 1:
        parser.error("--jobs is at least 1")
    results = [run(kind, asked.jobs, asked.part, more) for kind in ([asked.kind] if asked.kind else KINDS)]
    sys.exit(not all(results))


if __name__ == "__main__":
    main()
