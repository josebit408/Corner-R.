# Measurement and recovery protocol

[Overview](../README.md) · [Measurement table](../data/points.csv) · [Reproduction guide](reproduce.md)

## Which circuits were measured?

The control study uses a PMOS-input single-stage amplifier driving 2.5 pF and a two-stage Miller amplifier driving 2 pF. Both include a transistor bias circuit with SKY130A high-resistance and extra-high-resistance poly devices. The Miller compensation resistor and capacitor and the external loads are ideal schematic elements.

The two controls are fixed development designs. The recovery pilot uses four different starting geometries. The two datasets answer different questions.

## What counts as a pass?

Each design sees the Cartesian product of five process corners (TT, SS, FF, SF, FS), three supplies (1.71, 1.80, 1.89 V) and three temperatures (−20, 27, 85 °C). A complete point has ten measurements.

| Block | Measurements at each point | Key checks |
|---|---:|---|
| DC | 2 input levels × 2 profiles | Tracking, power, current delivery, direction and monitored device headroom |
| AC | 2 input levels × 2 profiles | Operating point agreement, 1 Hz gain, one falling unity-gain crossing and estimated phase margin |
| Follower step | 2 transient profiles | Both edges, settling, overshoot, plateau tracking and numerical agreement |

The single-stage input levels are 0.45 and 0.46 V. The Miller levels are 1.00 and 1.01 V. DC targets are 13 µA at the sink for both amplifiers and 13 µA or 10 µA for delivery, respectively, with 10% relative tolerance. The closed-loop gain of the 10 mV step must be within 2% of unity.

The AC bench holds the feedback path at DC and injects opposing AC stimuli. Gain uses the complex ratio of output voltage to the measured differential input. The phase-margin estimate assumes one valid downward unity-gain crossing and the noninverting convention. It has limited scope as a stability diagnostic.

The follower input rises and falls over 2 ns. The two maximum timesteps are 0.2 and 0.1 ns. Each edge must settle within 100 µV of its tail reference in 500 ns. The tail reference must agree with the independent DC readings within 20 µV. This stimulus measures a closed-loop input step. Power-up requires a different bench.

See [DC and AC settings](../cornerrepair/limits.json) and [transient definitions](../cornerrepair/transient.py) for exact thresholds. Conflicting profiles stop the decision as **UNVERIFIED**. A confirmed violation produces **FAIL**. **PASS** requires all 45 distinct points with ten measurements each.

## Bounded search on new designs

| Start | Topology | Units on each input side | Second control |
|---|---|---:|---:|
| S01 | Single stage | 15 | 9 cascode units |
| S02 | Single stage | 18 | 7 cascode units |
| M01 | Miller | 6 | 12 capacitor units |
| M02 | Miller | 10 | 6 capacitor units |

Single-stage input units have W/L of 10 µm / 2 µm, and the X7 cascode units use 10 µm / 1 µm. Bounds are 13–20 and 6–10 units. Miller input units use 2.5 µm / 1 µm with 6–10 units. Compensation uses 5–12 parallel 0.25 pF elements and a fixed 3.13 kΩ series resistor. The same count is applied to both input sides. These schematic choices require cell mapping, DRC, LVS and extraction before any layout claim.

Both methods have at most two proposed moves and 950 distinct logical calls per method and start, including diagnosis, probes and validation. The fixed order starts at SF, 1.71 V, 85 °C. The diagnostic panel pairs the first failed point with that hot point. If the first point is already the hot one, add FS at 1.71 V and −20 °C for single stage, or SF at that supply and temperature for Miller.

For each allowed unit change, measure the same set of constraints as on the current design. For example, normalized UGF slack is (UGF in MHz − 10) / 0.5. Rank the slacks capped above at one, first by their minimum and then by their sum. Require strict improvement and disallow a new negative slack on a previously nonnegative constraint. The UGF target for full credit is 10.5 MHz. Acceptance still uses 10 MHz.

The coordinate baseline chooses among measured one-axis changes. The maximin search also estimates the slack vector for simultaneous unit moves using one-sided differences.

$$
\widehat{z}(x+a e_1+b e_2)=z(x+a e_1)+z(x+b e_2)-z(x),\qquad a,b\in\{-1,1\}.
$$

Only an advantageous joint prediction triggers a joint measurement. Every selected move is measured and then checked across the grid until a failure, unresolved block or complete pass. Neither method attempts to correct an isolated transient failure in this pilot.

## Primary endpoint

For each method, divide the number of initially failing starts that changed geometry and passed all 45 points by the number of confirmed initial failures. The denominator retains unsuccessful searches, excluded transient-only failures, cap exhaustion and unresolved final checks. Report original passes and original unverified cases separately. With zero confirmed initial failures the fraction is undefined.

The four starts are engineering probes. Identical jobs can be shared across methods for the same start and exact circuit. Each method still pays for its own distinct requests. A separate timed study would need independent runs without cross-method reuse, counterbalanced order and matched solver concurrency. Report mismatch separately after verifying passive variation in the installed models.
