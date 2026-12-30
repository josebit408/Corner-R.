# How to interpret the results

[Overview](../README.md) · [Measurement protocol](protocol.md) · [Reproduction guide](reproduce.md)

## Four-corner ordering

The original screening benchmark used ideal references. For each of two topologies, 64 development geometries supplied training data and 64 new geometries supplied the paired comparison. Each test block cost four calls, covering two input levels and two numerical profiles. The priority score was estimated failure probability divided by expected block cost. All blocks had equal cost in this experiment.

| Code | Process | Supply | Temperature |
|---|---|---:|---:|
| N | TT | 1.80 V | 27 °C |
| T | SF | 1.71 V | −20 °C |
| H | SF | 1.71 V | 85 °C |
| P | FS | 1.89 V | −20 °C |

The fixed comparator chose the least expensive of all 24 permutations on the development data for each topology and specification. The contextual model fit one regularized logistic predictor per corner using the four normalized widths. It selected an order before each candidate. Only the observed prefix up to the first confirmed failure or a complete pass updated the model. The separate evaluation matrix supplies labels to the replay and supports hindsight comparisons.

| Minimum estimated phase margin | Static calls | Contextual calls | Call reduction | Measured paired time |
|---|---:|---:|---:|---:|
| 65° stress experiment | 1,264 | 1,176 | 6.96% | 10,197.44 → 9,500.81 s |
| 60° offline replay | 1,508 | 1,504 | 0.27% | Unmeasured |

At 65°, the contextual method used fewer calls on 23 designs, tied on 104 and used more on one. The frozen model matched its total cost. The result provides no evidence that the online updates themselves reduced calls on this cohort. The paired timers exclude fitting, development data acquisition, setup and completion of unvisited corners. See the [per-design measurements](../data/screening/paired.csv) and [policy totals](../data/screening/policies.csv). The oracle uses future outcomes and is a lower bound.

## Physical-bias circuits and the first pilot

The two schematic controls include device-level bias networks and SKY130A poly-resistor models. The load and Miller compensation elements are ideal. Both fixed designs passed 45/45 conditions. The 900 jobs include 64 earlier matching measurements. Every cell below shows the worst unity-gain frequency over both inputs and both numerical profiles at 85 °C. The amber cells pass the 10 MHz test with less than 0.5 MHz to spare.

![Hot-corner UGF in both topologies at three supplies and five process corners](hot-grid.svg)

The four-start [pilot](../data/recovery/designs.csv) compared coordinate and joint maximin search. The two Miller designs initially failed. Both methods repaired both. The two single-stage designs initially passed and contribute no recoveries. There were 2,784 distinct jobs across the two methods. Their 1,898 logical calls each include shared work. This pilot supports neither a method speedup nor a population yield estimate.

## H1 and the follow-up experiment

The [original H1 plan](../data/repair/h1.json) set a two-move limit. The four methods each recovered H01 and H02 and retained the two original passes H04 and H05. H03 and H06 failed cold phase margin. A fixed step on an isolated hot bandwidth failure matched the overall recovery rate with lower logical cost than maximin. The [original method table](../data/repair/methods.csv) remains separate from the [retrospective extension](../data/repair/summary.csv).

A size is a pair of integers, input units per side and X7 cascode units. A joint radius of four permits a change of up to four units in either coordinate from the original start. It does not require simulating every intermediate size. The model uses signed margins measured at the first failed static point and a complementary diagnostic point. For a direction supported by a one-unit probe, it adds the measured one-sided changes linearly.

$$
\widehat z_j(x+d)=z_j(x)+\sum_{i:d_i\ne0}|d_i|\left[z_j(x+\mathrm{sgn}(d_i)e_i)-z_j(x)\right].
$$

Predictions that turn a passing panel constraint negative are discarded. The search requires improvement in the worst original violation. It uses trial-selection buffers of 0.5° for estimated phase margin, 0.10 MHz for unity-gain frequency and 0.05 dB for gain. The acceptance tests remain at 60°, 10 MHz and 55 dB. A candidate prediction cannot establish a pass.

| Code | Search rule |
|---|---|
| cap2 | Original two local maximin moves. |
| cap3 | Local moves followed by an eligible radius-three candidate. |
| cap4 | Continue to an eligible radius-four candidate. |
| hard_gate | Promote a distant candidate when the prediction first clears the unbuffered limits at radius three or four. |
| adaptive | Apply the same rule with the decision buffers. Return to local search after a confirmed static failure of the promoted trial. |

On the six starts, the buffered rule saved 64 calls on H03 and 22 on H06 versus cap4. The other four starts tied. Both cold starts reached [16 input units per side and seven cascode units at 2.00 pF](../data/repair/endpoint-16-7.csv). Their lowest estimated phase margin was 60.373°. The four recoveries represent three distinct repaired geometry/load pairs.

The [solver costs](../data/repair/costs.csv) sum recorded job durations along replayed paths. Repeated requests within the same method and start are charged once. Distinct-key totals also remove duplicates across starts. A true policy timing comparison requires separate timed runs. Each comparator must receive the same starts, budget, hardware resources and acceptance tests.

## A1 remains a screen

The [A1 plan](../data/a1/plan.json) selects three fresh unit pairs, each tested at 1.900 and 2.625 pF. Every start first checks the hot SF point, then FS at −20 °C at 1.71 and 1.89 V. The prefix stops on a confirmed violation or profile disagreement. Passing the prefix only gives `PENDING_GRID`.

The [screen table](../data/a1/screen.csv) contains 40 DC and 30 AC jobs across six starts. The high-load designs all failed hot bandwidth. Two low-load designs failed cold phase margin. A01L passed three static checks. Its final verdict is unknown. No A1 recovery or speedup is reported. Only a changed design meeting every required test on the 45-point grid at its assigned load counts as recovered. The load pairs share geometries.

## Within-draw early rejection

The independent Case 044 timing study used 20 paired draws at SF, 1.71 V and 20 at FS, 1.89 V, both at 85 °C. Each method executed its own calls at matching seeds. The exhaustive method ran both profiles at 0.45 and 0.46 V. Early rejection skipped the second pair on 12 draws after a confirmed failure at the first input.

The [40 decision pairs](../data/timing/paired_costs.csv) agree on 27 passes and 13 failures. The classification replay checks recorded profile verdicts against the stopping rule and matches the repeated [measurements](../data/timing/profiles.csv). Timed work fell from 1,275.836 to 1,083.899 seconds, a 15.04% reduction. The timers span preparation through the decision and exclude 12 pilot calls and cross-method checks. These results are conditional on the recorded draws. Passive mismatch, silicon yield and post-layout performance require separate evidence.

## Snapshot boundaries

- The replay checks derived values and keyed records. It cannot remeasure raw traces absent from the repository.
- The radius evidence contains all 3,024 H1 records plus 450 jobs for the added grid. The archive of cold-bound diagnostics contains other probes outside these policy paths. Those probes are omitted.
- The historical PDFs retain their original archive names. For the adaptive report, use [summary.csv](../data/repair/summary.csv), [paired.csv](../data/repair/paired.csv), [costs.csv](../data/repair/costs.csv) and [endpoint-16-7.csv](../data/repair/endpoint-16-7.csv) in this repository.
- The [data manifest](../data/SHA256SUMS) covers the shipped CSV, JSON and JSON Lines files. Archive digests in the historical plans and reports refer to the original private exports.

