# Reproducing CornerRepair

[Overview](../README.md) · [Measurement and recovery protocol](protocol.md)

## 1. Replay all included comparisons

Run from the repository root on Python 3.10 or newer. The replay requires no packages, PDK, simulator, or external data.

```bash
python3 -B -m cornerrepair verify
python3 -B -m unittest discover -s tests -v
```

The first command covers the 128-design screening comparison, two reference circuits, four-start pilot, six-start H1 experiment, radius replay, six A1 screening prefixes and 40 paired draws. It verifies the data hashes before evaluation. `PASS` means the saved decisions and measurements agree with this replay. Individual designs can still fail. The 25 tests include a mocked restart in a temporary directory. If you use native Windows, the POSIX-only restart test is skipped.

The project uses paths relative to its own source tree. Keeping the checkout together preserves the model settings and data files. You can run the pilot replay separately or regenerate the README figures using the standard library.

```bash
python3 -B -m cornerrepair.recovery
python3 -B tools/plot_repair.py
python3 -B tools/plot_grid.py
```

The [experiment guide](results.md) distinguishes the original H1 paths from the later replay and the partial A1 evidence. `data/repair/h1.jsonl` and `extension.jsonl` form a strictly keyed lookup. The six-start screen reads only `data/a1/measurements.jsonl`. A missing requested measurement stops the replay.

### Inspect the physical controls


For only the control section, run the following checks.

~~~bash
python3 -m cornerrepair replay
python3 -m unittest discover -s tests -v
python3 tools/plot_grid.py
~~~

The first command verifies file hashes and recomputes 90 point decisions from stored per-job measurements. It checks the resulting extrema against the CSV and the durations against the session record. The second runs the regression suite. The last command regenerates [the hot-corner figure](hot-grid.svg) from the CSV.

| File | Unit of observation |
|---|---|
| [single.jsonl](../data/single.jsonl) and [miller.jsonl](../data/miller.jsonl) | One measured job per line, 450 per design |
| [points.csv](../data/points.csv) | One row per topology, process, supply and temperature |
| [provenance.json](../data/provenance.json) | Source archive identifiers, model and executable fingerprints, session times and data hashes |

Each job carries its point, analysis, input index, numerical profile, duration in seconds, origin and measured values. An origin of `reused` identifies the 64 qualifying historical jobs at the four anchor points. A false `trace_checked` flag can mean either a DC job with no waveform or a trace missing from the compact export. During the original audit 28 new AC, 18 new step and 32 historical AC waveforms were remeasured. The other 462 waveform-based jobs use saved metrics. The published replay runs entirely on derived measurements.

## 2. Inspect a circuit without launching ngspice

~~~bash
python3 -m cornerrepair deck single --kind AC
python3 -m cornerrepair deck M01 --kind STEP --profile refined
python3 -m cornerrepair deck miller --kind DC --process tt --vdd 1.80 --temp 27
~~~

The design argument supports both controls (`single`, `miller`), the pilot (`S01`, `S02`, `M01`, `M02`), H1 (`H01` through `H06`) and A1 (`A01L` through `A03H`). For A1, use L or H to select the assigned low or high load. The deck command renders a single analysis and never starts ngspice. The default condition is SF at 1.71 V and 85 °C. Decks print to standard output and assume a relative `sky130.lib.spice` unless you pass `--library` with your absolute local model path. Model libraries and binaries are separate dependencies.

## 3. Optional paired experiment on Linux or WSL2

The optional runner implements only the original four-start pilot. The H1 and A1 commands above provide deck generation and offline replay. The pilot runner cannot resume external A1 checkpoints. Keep existing study directories and checkpoints separate. The repository runner operates on one start at a time. The preflight below checks the ngspice 45.2 executable, SKY130A library and three tracked model files against [the reference fingerprints](../data/provenance.json). A different build or model snapshot can fail this check. Only the listed files are checked.

Set `SKY130_LIB` to your installed model entry point, replacing the example path.

~~~bash
export SKY130_LIB="/path/to/sky130A/libs.tech/ngspice/sky130.lib.spice"
python3 -m cornerrepair.simulate --case S01 --library "$SKY130_LIB"
~~~

After a successful preflight, adding `--run` launches real ngspice jobs. This example requests a one-hour session for one start.

~~~bash
python3 -m cornerrepair.simulate --case S01 --library "$SKY130_LIB" --run --hours 1
~~~

- The two methods run sequentially on the same start. The solver can consume hours and generate substantial raw data. The limit applies per invocation and allows the active job to finish.
- Press Ctrl+C once during simulation and wait for `PAUSED`. Repeat the same command to resume. The runner checks the environment, code, committed decks and results. It retries an uncommitted job in a new attempt folder. Count interrupted attempts separately.
- Inspect `work/S01/status.json` and the per-method result files. A completed experiment can include unrepaired designs. A `REVIEW` state indicates an unresolved result.
- For a full pilot, repeat for the remaining three starts. Report both methods on the same completed cohort using the [specified denominator](protocol.md). Keep local paths, logs, checkpoints, model files and raw data out of shared commits.

## 4. Optional cross-check with original private archives

Holders of the original grid export can check the included raw traces and DC jobs without ngspice. These files are not required by the public replay. Use either the original compact ZIP or the original complete grid work folder.

~~~bash
python3 -m cornerrepair.verify_local /path/to/original-grid.zip
python3 -m cornerrepair.verify_local /path/to/original-grid/work
~~~

The compact archive omits 300 new AC and 162 new transient traces. The full-folder check requires all 836 new records and their referenced artifacts. Both modes retain the 64 earlier measurements from the repository. The [control report](control-grid.pdf) documents the original run.
