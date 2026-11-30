"""Measure page creation through the real task/validation/publication pipeline."""

from __future__ import annotations

import argparse
import cProfile
import contextlib
import io
import json
import os
import pstats
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cli
from ledger import Wiki
from tasks import skeleton_body


def command(*args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = cli.main([*args, "--json"])
    report = json.loads(output.getvalue())
    if code:
        raise RuntimeError(report)
    return report["data"]


def payload(task, content):
    Path(f".wiki/tasks/{task}/payload.json").write_text(
        json.dumps(content, ensure_ascii=False), encoding="utf-8",
    )


def benchmark(existing, pages, advance=False, profile=False):
    previous = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="wiki-pages-") as directory:
        os.chdir(directory)
        try:
            quote = "The project owner reviews delivery milestones every month."
            Path("source.txt").write_text((quote + "\n") * 4000, encoding="utf-8")
            command("ingest")
            wiki = Wiki(Path.cwd())
            wiki.ensure(push=False)
            for number in range(existing):
                wiki.write_rev(f"seed-{number}", {
                    "title": f"Seed {number}", "type": "concept", "summary": "Existing knowledge.",
                    "sources": ["source.txt"], "evidence": [{"source": "source.txt", "quote": quote}],
                    "boundaries": {"covered": "Scope", "not_covered": "Other projects"},
                    "links": [],
                }, skeleton_body("concept") + "Existing content.\n" * 100, "benchmark")
            wiki.sync_view()
            wiki.close()
            route = command("next")["tasks"][0]
            command("query", "--task", route["id"], "milestone")
            payload(route["id"], {"decisions": [
                {"source": "source.txt", "action": "new", "page": f"created-{number}",
                 "title": f"Created {number}", "type": "concept", "links": [], "reason": "Independent topic"}
                for number in range(pages)
            ]})
            profiler = cProfile.Profile()
            if profile:
                profiler.enable()
            started = time.perf_counter()
            route_result = command("submit", route["id"], *(["--next"] if advance else []))
            packet = route_result.get("next", {})
            for _ in range(pages):
                if not advance:
                    packet = command("next")
                task = packet["tasks"][0]
                content = task["template"]
                content.update({
                    "summary": "Delivery milestones are reviewed monthly.",
                    "body": skeleton_body("concept") + "Monthly review.\n" * 100,
                    "evidence": [{"source": "source.txt", "quote": quote} for _ in range(10)],
                    "boundaries": {"covered": "Milestone review", "not_covered": "Other projects"},
                })
                payload(task["id"], content)
                result = command("submit", task["id"], *(["--next"] if advance else []))
                packet = result.get("next", {})
            if not advance:
                command("next")
            elapsed = time.perf_counter() - started
            if profile:
                profiler.disable()
                pstats.Stats(profiler).strip_dirs().sort_stats("cumtime").print_stats(20)
            assert len(list(Path("wiki/pages").rglob("*.md"))) == existing + pages
            return {"existing_pages": existing, "created_pages": pages,
                    "advance": advance, "seconds": round(elapsed, 4),
                    "ms_per_page": round(elapsed * 1000 / pages, 2)}
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--existing", type=int, default=200)
    parser.add_argument("--pages", type=int, default=30)
    parser.add_argument("--advance", action="store_true")
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()
    if args.existing < 0 or args.pages < 1:
        parser.error("--existing must be nonnegative and --pages positive")
    print(json.dumps(benchmark(args.existing, args.pages, args.advance, args.profile), indent=2))
