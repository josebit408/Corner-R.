# CornerRepair

**PVT screening and bounded repair for SKY130A analog amplifiers**

A single confirmed violation can reject a candidate. Accepting a repair takes every required check at every process, voltage and temperature (PVT) point. CornerRepair uses that difference to choose what to simulate first and which matched device groups to resize.

[Run the replay](#run-the-replay) · [Measurement protocol](docs/protocol.md) · [Data index](data/README.md) · [Results and limitations](docs/results.md) · [Latest screen](docs/a1-screen.pdf)

## What changed when the search could move farther?

On six single-stage starts, two designs passed unchanged. The original two-move comparison recovered two of the four failures. Both remaining designs fell short of the phase-margin requirement at low temperature.

A later experiment added a measured 45-point grid at a new size. Replaying the same six starts with a larger repair radius recovered both cold failures. The two starts converged to the same geometry and load, giving **four recoveries at three distinct repaired endpoints**.

![Outcome matrix showing two local recoveries, an additional cold recovery at radius three, and all four at radius four. The other two starts passed initially.](docs/repair.svg)

Trying the predicted size earlier reduced logical calls from 3,038 to 2,952 (2.83%) at equal recovery. The 86 saved calls were 48 DC and 38 AC checks. Both searches still required 540 transient checks. This is a retrospective comparison on shared measurements. The original holdout result remains **2/4**.

## Run the replay

Use Python 3.10 or newer from the repository root. The replay and tests use the standard library. All required measurements are included. These commands run offline and launch zero simulations.

```bash
python3 -B -m cornerrepair
python3 -B -m unittest discover -s tests -v
```

On Windows, use Ubuntu under WSL or replace `python3` with `py -3` if the Windows Python launcher is installed. The optional simulator runner requires Linux or WSL.

The first command verifies the data hashes and reconstructs the recorded comparisons. Its final line should begin with `PASS`. The tests cover missing measurements, disagreement between numerical profiles, early stopping, budget exhaustion and interrupted runs.

## Results by experiment

| Experiment | What the measurements show | Evidence |
|---|---|---|
| Four-corner ordering | On 128 new ideal-reference designs at the 65° stress limit, geometry-aware ordering used 1,176 calls versus 1,264 for the fixed order. Paired time fell 6.83%. At 60°, the replay saved 4 of 1,508 calls. | [Policy totals](data/screening/policies.csv) · [Paired measurements](data/screening/paired.csv) |
| Physical-bias controls | Both the PMOS-input single-stage and two-stage Miller amplifiers passed all 45 PVT points. Minimum unity-gain frequencies were 10.148 and 14.091 MHz. | [Control report](docs/control-grid.pdf) · [90 points](data/points.csv) |
| Four-start pilot | Both Miller failures were repaired by both methods. The two single-stage starts passed unchanged. Each method used 1,898 logical calls. | [Pilot report](docs/recovery-pilot.pdf) |
| H1 holdout | All four two-move methods recovered 2/4. The fixed joint rule used the fewest calls, 1,840. | [H1 report](docs/holdout.pdf) · [Methods](data/repair/methods.csv) |
| Radius follow-up | Progressive radius four and adaptive ordering both recovered 4/4 in development replay. | [Report](docs/adaptive-radius.pdf) · [Paired differences](data/repair/paired.csv) |
| Case 044 mismatch timing | Early rejection preserved 40/40 paired decisions. It reduced calls from 160 to 136 and measured time by 15.04%. | [Timing pairs](data/timing/paired_costs.csv) |
| A1 prospective screen | Five confirmed failures and one pending grid across three geometries at two loads. Full recovery results are pending. | [Screen report](docs/a1-screen.pdf) · [Six starts](data/a1/screen.csv) |

These experiments have different cohorts, stopping rules and timing boundaries. Their savings cannot be added. The measurements describe schematic simulation. Production yield, layout sign-off and an end-to-end speedup remain open questions.

## Inspect a circuit

Generate a netlist in memory and print it to the terminal. Redirecting the result to a file is optional.

```bash
python3 -B -m cornerrepair deck single --kind AC
python3 -B -m cornerrepair deck miller --kind STEP --profile refined
python3 -B -m cornerrepair deck A02L --kind AC --process fs --vdd 1.71 --temp -20
```

See the [reproduction guide](docs/reproduce.md) for the optional paired pilot using a local SKY130A installation and ngspice 45.2. The repository contains circuit templates and derived measurements. Install device models separately.

## Code map

| Component | Purpose |
|---|---|
| [Ranker](cornerrepair/ranker.py) and [ordering replay](cornerrepair/ordering.py) | Estimate failure probabilities from four widths and update only after observing a decision prefix. |
| [Grid checks](cornerrepair/grid.py) and [limits](cornerrepair/limits.json) | Verify operating points, frequency response and follower steps with paired numerical profiles. |
| [Local search](cornerrepair/study.py) and [radius selection](cornerrepair/radius.py) | Choose integer changes to matched input devices and a second design variable. |
| [Benchmark](cornerrepair/benchmark.py) | Reconstruct the H1 decisions, compare repair radii and verify the A1 screen separately. |
| [Netlists](netlists/) and [tests](tests/) | Inspect the two physical-bias templates and exercise the decision rules. |

**Author** · Jose Luis Zaragoza Calderon Jr. · [Citation metadata](CITATION.cff)
