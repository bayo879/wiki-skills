"""Repeatable ingestion benchmark; all generated files live in a temp workspace."""

from __future__ import annotations

import argparse
import contextlib
import cProfile
import io
import json
import os
import pstats
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cli


def run_ingest(*args):
    output = io.StringIO()
    started = time.perf_counter()
    with contextlib.redirect_stdout(output):
        code = cli.main(["ingest", "--json", *args])
    elapsed = time.perf_counter() - started
    report = json.loads(output.getvalue())
    if code:
        raise RuntimeError(report)
    return elapsed, report["data"]


def benchmark(files, chars, profile=False):
    previous = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="wiki-benchmark-") as directory:
        os.chdir(directory)
        try:
            for number in range(files):
                text = f"Document {number}: scope, ownership, milestone and evidence.\n"
                Path(f"source-{number:05d}.txt").write_text(
                    (text * (chars // len(text) + 1))[:chars], encoding="utf-8",
                )
            profiler = cProfile.Profile()
            if profile:
                profiler.enable()
            initial, report = run_ingest()
            assert len(report["ingested"]) == files
            assert report["queue"]["open"] == files
            if profile:
                profiler.disable()
                pstats.Stats(profiler).strip_dirs().sort_stats("cumtime").print_stats(18)
            repeats = []
            for _ in range(3):
                elapsed, report = run_ingest()
                assert len(report["unchanged"]) == files
                assert not report["ingested"]
                repeats.append(elapsed)
            Path("source-00000.txt").write_text("Changed source\n" * 100, encoding="utf-8")
            targeted, report = run_ingest("--only", "source-00000.txt")
            assert len(report["ingested"]) == 1
            assert not report["vanished"]
            return {
                "files": files, "chars_per_file": chars,
                "initial_seconds": round(initial, 4),
                "unchanged_seconds": round(statistics.median(repeats), 4),
                "one_file_seconds": round(targeted, 4),
            }
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, default=500)
    parser.add_argument("--chars", type=int, default=20000)
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()
    if args.files < 1 or args.chars < 64:
        parser.error("--files must be positive and --chars must be at least 64")
    print(json.dumps(benchmark(args.files, args.chars, args.profile), indent=2))
