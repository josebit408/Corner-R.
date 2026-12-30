"""Reproduce every included comparison from local, derived data only."""
from collections import Counter

from . import benchmark, ordering, recovery, replay
from .common import DATA, digest, need


def check_data():
    """Verify frozen inputs without preventing local edits to code or prose."""
    names = set()
    for line in (DATA / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        checksum, name = line.split("  ", 1)
        path = DATA / name
        need(path.resolve().is_relative_to(DATA.resolve()) and name not in names, "Bad record")
        need(digest(path) == checksum, "Changed measurement file " + name)
        names.add(name)
    need(names == {p.relative_to(DATA).as_posix() for p in DATA.rglob("*")
                   if p.is_file() and p.suffix in {".csv", ".json", ".jsonl"}}, "Data manifest mismatch")
    return len(names)


def show():
    print(f"Verified {check_data()} measurement and configuration files")
    calls, timers = ordering.confirm()
    print("Geometry-aware ordering  |  fixed vs. online")
    for pm in (65, 60):
        fixed, online = calls[pm]
        print(f"  {pm} deg   {fixed} -> {online} calls    {1 - online / fixed:.2%} fewer")
    print(f"  65 deg paired time   {timers[0]:.2f} -> {timers[1]:.2f} s")
    replay.show()
    pilot = recovery.verify()
    print(f"Paired pilot  |  {pilot['unique_jobs']} measured jobs")
    for method, d in pilot["outcomes"].items():
        print(f"  {method:12} {d['recovered']}/{d['initial_fail']} recovered   {d['logical_calls']} calls")
    original, extended, screen = benchmark.verify()
    print("H1  |  original two-move comparison")
    for method, wins, failed, n in original:
        print(f"  {method:12} {wins}/{failed} recovered   {n} calls")
    print("H1  |  retrospective radius comparison on the same starts")
    for d in extended:
        print(f"  {d['method']:12} {d['recovered']}/{d['initial_fail']} recovered   "
              f"{d['logical_calls']} calls   {d['distinct_keys']} distinct")
    counts = Counter(screen.values())
    print(f"A1  |  {counts['FAIL']} confirmed failures, {counts['PENDING_GRID']} pending grid, "
          f"{counts['UNVERIFIED']} unverified. No repairs scored.")
    timing, n = ordering.paired_timing()
    print(f"Case 044  |  40 matched draws, {n[0]} -> {n[1]} calls, "
          f"{timing[0]:.2f} -> {timing[1]:.2f} s")
    print("PASS  |  Offline replay matched the saved evidence. Zero simulator launches.")


if __name__ == "__main__":
    show()
