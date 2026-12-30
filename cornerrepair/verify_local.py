"""Check the original physical grid work folder or its compact export, read-only."""
import argparse
import collections
import json
import zipfile
from pathlib import Path

from . import decks, grid, replay
from .common import DATA, digest, need


def check(work, compact=False):
    jobs = replay.records()
    counts = collections.Counter()

    def fetch(top, point, kind, index, profile, dc):
        name = decks.job(top, point, kind, index, profile)
        row = jobs[name]
        if row["origin"] == "reused":
            counts["reused"] += 1
            return row["value"]
        base = work / "jobs" / name
        receipt = json.loads((base / "done.json").read_text())
        need(receipt["key"] == name and receipt["value"] == row["value"], name)
        attempt = receipt["attempt"]
        need(Path(attempt).name == attempt and attempt not in ("", ".", ".."), "Invalid folder")
        folder = base / attempt
        files = receipt["files"]
        wf = {"AC": "response.dat", "STEP": "step.dat"}.get(kind)
        for file in ("test.cir", "solver.log", "reserve.json", "process.json"):
            need(digest(folder / file) == files[file], name + " " + file)
        if compact and wf and not (folder / wf).is_file():
            counts["omitted_waveforms"] += 1
            return row["value"]
        if wf:
            need(digest(folder / wf) == files[wf], name + " waveform")
        measured = grid.measure(top, point, kind, index, profile, folder, dc)
        need(measured == row["value"], name + " changed measurement")
        counts[kind] += 1
        return measured

    for top in decks.TOPS:
        rows = [grid.decision(top, q, fetch) for q in decks.POINTS]
        need(grid.verdict(rows) == "PASS", f"Changed verdict for {top}")
    expected = dict(DC=328, AC=328, STEP=180, reused=64)
    if compact:
        expected.update(AC=28, STEP=18, omitted_waveforms=462)
    need(dict(counts) == expected, "Unexpected grid coverage")
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    src = parser.parse_args().source
    replay.replay()
    if src.is_dir():
        result = check(src)
    else:
        ref = json.loads((DATA / "provenance.json").read_text())
        need(digest(src) == ref["source_archives_sha256"]["grid"], "Different archive")
        with zipfile.ZipFile(src) as archive:
            result = check(zipfile.Path(archive, "work/"), compact=True)
    print("Local grid cross-check complete.", result)


if __name__ == "__main__":
    main()
