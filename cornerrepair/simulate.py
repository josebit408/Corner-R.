"""Optional one-start, paired recovery experiment for Linux and WSL2.

This is independent of the offline replay. New measurements stay inside
work/ and do not update the example control results.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import math
from pathlib import Path
import shutil
import signal
import subprocess
import time

from . import grid as g, study as s
from .common import DATA, ROOT, digest, need
from .decks import generate
from .study import CFG, render

STOP = False



def now():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')


def load(p):
    return json.loads(p.read_text(encoding='utf-8'))


def save(p, obj):
    f = p.with_suffix('.part')
    f.write_text(json.dumps(obj, allow_nan=False, indent=1) + '\n')
    f.replace(p)


def request(*args):
    global STOP
    STOP = True
    print('\nPause requested. Wait for the current solver call.', flush=True)


class Pause(Exception):
    pass


class Ledger:
    """Charge repeated work per arm while reusing identical physical measurements."""

    def __init__(self, work, identity, lock, hours, simulator=None):
        self.work, self.env, self.lock = (work, identity, lock)
        self.start = time.monotonic()
        self.deadline = self.start + hours * 3600.0
        self.session = now()
        self.done = []
        self.current = ''
        self.phase = 'REPLAY'
        self.records = {}
        self.new = 0
        self.solver = 0.0
        self.problem = None
        self.simulator = simulator or subprocess.run
        self.total = sum((1 for _ in (self.work / 'jobs').glob('*/done.json')))

    def report(self):
        summary = dict(
            phase=self.phase,
            session=self.session,
            elapsed_s=time.monotonic() - self.start,
            job=self.current,
            updated_utc=now(),
            new_this_session=self.new,
            unique_recorded=self.total,
            verified_unique=len(self.records),
            verified_solver_s=self.solver,
            issue=self.problem,
            results=s.outcomes(self.done),
            scope='One start, paired methods and shared jobs. No speedup or yield estimate.'
        )
        save(self.work / 'status.json', summary)

    def fetch(self, case, x, q, k, j, p, dc, method, phase):
        tag = s.identity(case, x, q, k, j, p)
        if tag in self.records:
            return self.records[tag]['value']
        if STOP or (self.work / 'PAUSE').exists() or time.monotonic() >= self.deadline:
            raise Pause()
        t = case[1]
        text = render(generate(t, q, k, j, p, self.env['library']), t, x)
        h = hashlib.sha256(text.encode()).hexdigest()
        base = self.work / 'jobs' / tag
        base.mkdir(exist_ok=True, parents=True)
        commit = base / 'done.json'
        self.current = tag
        if commit.exists():
            r = load(commit)
            need(Path(r['attempt']).name == r['attempt'] and r['attempt'].startswith('attempt_'), 'bad attempt')
            folder = base / r['attempt']
            need(r['key'] == tag and r['files']['test.cir'] == h, 'receipt mismatch ' + tag)
            for f, d in r['files'].items():
                need(Path(f).name == f and digest(folder / f) == d, 'changed file ' + tag + ' ' + f)
            value = g.measure(t, q, k, j, p, folder, dc)
            need(value == r['value'], 'replayed metrics differ ' + tag)
        else:
            self.phase = 'RUNNING'
            self.report()
            print(f'[{self.total + 1}] {method} {phase} | {tag}', flush=True)
            start = time.monotonic()
            folder = base / ('attempt_' + now())
            folder.mkdir()
            (folder / 'test.cir').write_text(text)
            save(
                folder / 'reserve.json',
                dict(session=self.session, deck=h, key=tag, time=now(), method=method, phase=phase)
            )
            tick = time.monotonic()
            # The child inherits the lock until its own process exits.
            with (folder / 'solver.log').open('xb') as f:
                result = self.simulator(
                    [self.env['binary'], '-n', '-b', 'test.cir'],
                    cwd=folder,
                    stdin=subprocess.DEVNULL,
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    timeout=480,
                    start_new_session=True,
                    pass_fds=(self.lock.fileno(),)
                )
            sec = time.monotonic() - tick
            save(folder / 'process.json', dict(returncode=result.returncode, solver_s=sec))
            need(result.returncode == 0, 'ngspice error in ' + tag)
            value = g.measure(t, q, k, j, p, folder, dc)
            files = {a.name: digest(a) for a in folder.iterdir() if a.is_file()}
            need(files['test.cir'] == h, 'deck changed during run')
            r = dict(
                key=tag,
                files=files,
                value=value,
                case=case[0],
                topology=t,
                code=x,
                point=q,
                kind=k,
                input_index=j,
                profile=p,
                solver_s=sec,
                elapsed_s=time.monotonic() - start,
                session=self.session,
                attempt=folder.name
            )
            save(commit, r)
            self.new += 1
            self.total += 1
        self.records[tag] = r
        self.solver += r['solver_s']
        return r['value']

    def run(self):
        self.report()
        try:
            for case in s.STARTS:
                if case[0] != self.env['case']:
                    continue
                previous = None
                for method in CFG['methods']:
                    active = s.Arm(case, method, self.fetch)
                    r = active.run()
                    if previous is not None:
                        need(r['initial'] == previous, 'initial decision changed')
                    previous = r['initial']
                    key = case[0] + '_' + method
                    save(self.work / (key + '.json'), r)
                    self.done.append(r)
                    self.report()
                    print(
                        key,
                        r['initial'],
                        'to',
                        r['final'],
                        '|',
                        r['reason'],
                        '|',
                        r['calls'],
                        'calls including shared records',
                        flush=True
                    )
            self.current = ''
            self.phase = 'REVIEW' if any((a['final'] == 'UNVERIFIED' for a in self.done)) else 'COMPLETE'
        except Pause:
            self.phase = 'PAUSED'
        except (
            OSError,
            RuntimeError,
            ValueError,
            TypeError,
            IndexError,
            KeyError,
            ArithmeticError,
            subprocess.SubprocessError
        ) as e:
            self.problem = str(e)
            self.phase = 'INTERRUPTED'
        finally:
            self.report()
            save(
                self.work / ('session_' + self.session + '.json'),
                dict(session=self.session, elapsed_s=time.monotonic() - self.start, phase=self.phase, new=self.new, problem=self.problem, active=self.current)
            )



def environment(library, case):
    """Match the reference model entry point, three model files and simulator."""
    reference = load(DATA / "provenance.json")
    library = library.expanduser().absolute()
    need(library.is_file() and digest(library) == reference["library_sha256"],
         "SKY130A library missing or different from data/provenance.json")
    binary = shutil.which("ngspice")
    need(binary and digest(Path(binary)) == reference["ngspice_sha256"],
         "Expected the reference ngspice 45.2 binary from data/provenance.json")
    folders = (library.parent, library.parents[2] / "libs.ref" / "sky130_fd_pr" / "spice")
    for name, h in reference["model_hashes"].items():
        need(any((f / name).is_file() and digest(f / name) == h for f in folders),
             f"Missing or changed model {name}")
    files = sorted(p for d in ("cornerrepair", "netlists") for p in (ROOT / d).iterdir()
                   if p.is_file() and p.suffix in {".py", ".json", ".in"})
    return dict(library=str(library), binary=str(Path(binary).resolve()), case=case,
                reference=digest(DATA / "provenance.json"),
                source={p.relative_to(ROOT).as_posix(): digest(p) for p in files})



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[x[0] for x in s.STARTS], required=True)
    parser.add_argument("--library", type=Path, required=True, help="Local sky130.lib.spice")
    parser.add_argument("--hours", type=float, default=CFG["default_active_hours"])
    parser.add_argument("--run", action="store_true", help="Launch or resume real simulations")
    args = parser.parse_args()
    need(math.isfinite(args.hours) and args.hours > 0, "Invalid session time limit")
    identity = environment(args.library, args.case)
    if not args.run:
        print("Reference environment matched. No ngspice jobs launched.")
        return
    work = ROOT / "work" / args.case
    work.mkdir(exist_ok=True, parents=True)
    with (work / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Already running. Check status.json.")
        path = work / "environment.json"
        if path.exists():
            need(load(path) == identity, "Changed environment or code. Use a fresh checkout.")
        else:
            need(not (work / "jobs").exists(), "Missing environment for prior measurements")
            save(path, identity)
        (work / "PAUSE").unlink(missing_ok=True)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, request)
        experiment = Ledger(work, identity, lock, args.hours)
        experiment.run()
        print(experiment.phase, work / "status.json")
        if experiment.problem:
            raise SystemExit(experiment.problem)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
