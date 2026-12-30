# Measurement index

[Project](../README.md) · [Experiment definitions](../docs/results.md) · [File hashes](SHA256SUMS)

These tables allow offline decision replay. Each row of a JSON Lines file is a single JSON object. Units follow the field names. Operating points use SI units, the AC records use hertz, decibels and degrees, and solver durations are in seconds.

| Dataset | Unit of observation | Use |
|---|---|---|
| [screening](screening/) | Two training sets and 128 new designs in chronological order | Fit the ranking models from the training rows, then reveal only the corners each policy requests. The paired table holds the complete failure sets and timing data. |
| [single](single.jsonl) and [miller](miller.jsonl) | 450 circuit jobs each | Rebuild the [90 control points](points.csv). |
| [recovery](recovery/) | 2,784 distinct jobs across four pilot starts | Replay both search methods and check each accepted design. |
| [repair](repair/) | 3,024 H1 jobs and 450 additional jobs at the shared endpoint | Rebuild the four original H1 comparisons and five retrospective radius policies. Use only H1 jobs for the original comparison. |
| [a1](a1/) | 70 jobs on six load and size combinations | Reconstruct static screening only. A missing later corner carries no pass or fail label. |
| [timing](timing/) | 296 timed profiles and 40 paired draws | Match repeated input measurements across independent executions, replay early exit and aggregate the recorded seconds. |

For example, `L1900_u16v6_single_fs_171_m20_AC_0_refined` describes a 1,900 fF load, 16 input units per side, six X7 units, the single-stage topology, FS at 1.71 V and −20 °C, the first AC input and the refined profile. The job key must match exactly. Sharing measurements across policies does not give either policy access to future labels.

## Provenance

The hashes below identify the original private simulation exports. They differ from the checksums of the curated replay inputs in this directory. The offline checks need only the files in this repository. Original system paths, raw traces, model installations and evidence ZIPs stay outside it.

| Source | SHA-256 of original archive |
|---|---|
| Four-corner confirmation | `a0d82c517231fddb19d32f07921014b87cd83d7b104327b9b68ca206d84ddbe1` |
| Physical grid | `cba87fb91e48f7963a07ec19cf058eedb40021099ca0411986c1950cd17fc8fc` |
| Paired recovery pilot | `e733934491e443b586b77d8e8449f3578f23100ff2d7cb21b58cb46d985088ca` |
| H1 holdout | `01e0c7f532a12642c0512878c3d066c2026d9481620d3015362afa88906f0e93` |
| Radius extension | `7f2d20cb803ba0e164eed101ee6fee4437743373531035477eef339dadfc5f95` |
| A1 initial screen | `f440815140220a76d0fc7d25e07182b78e77959116ee51b507aff8037f548df8` |
| Case 044 paired timing | `f3ab400486103ddaca80a623da30df3eb54a775cc13527cdc4eea17fe0b2fd9a` |

[Control provenance](provenance.json) records ngspice and model fingerprints. The [pilot audit](recovery/audit.json) includes shared-job counts and timing totals. The H1 data export omits receipt metadata in favor of the measurement key, value and solver duration.
