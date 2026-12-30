"""Default to offline replay. Preview a specific circuit without running it."""
import argparse
from pathlib import Path

from . import benchmark, decks, replay, study, verify


def main():
    parser = argparse.ArgumentParser(prog="python -m cornerrepair", description=__doc__)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("verify", help="Reproduce all included comparisons offline (default)")
    commands.add_parser("replay", help="Recompute both control verdicts from saved measurements")
    preview = commands.add_parser("deck", help="Write one ngspice input deck to standard output")
    cases = {case[0]: case for case in study.STARTS}
    preview.add_argument("design", choices=[*decks.TOPS, *cases, *benchmark.ALL_STARTS])
    preview.add_argument("--kind", choices=["DC", "AC", "STEP"], default="AC")
    preview.add_argument("--profile", choices=decks.PROFILES, default="standard")
    preview.add_argument("--process", choices=["tt", "ff", "ss", "sf", "fs"], default="sf")
    preview.add_argument("--vdd", type=float, choices=[1.71, 1.80, 1.89], default=1.71)
    preview.add_argument("--temp", type=int, choices=[-20, 27, 85], default=85)
    preview.add_argument("--input-index", type=int, choices=[0, 1], default=0)
    preview.add_argument("--library", type=Path, default=Path("sky130.lib.spice"))
    args = parser.parse_args()
    if args.command == "replay":
        replay.show()
        return
    if args.command != "deck":
        verify.show()
        return
    if args.kind == "STEP" and args.input_index:
        parser.error("A follower step uses input 0 and visits both levels")
    point = (args.process, args.vdd, args.temp)
    if args.design in benchmark.ALL_STARTS:
        load, x = benchmark.ALL_STARTS[args.design]
        print(benchmark.make_deck(load, x, point, args.kind, args.input_index,
                                  args.profile, args.library), end="")
        return
    _, top, units = cases.get(args.design, (None, args.design, None))
    text = decks.generate(top, point, args.kind, args.input_index, args.profile, args.library)
    print(study.render(text, top, units) if units else text, end="")


if __name__ == "__main__":
    main()
