# ULHPC OMB 7.5 performance analysis

## Objective and methodology

The ReFrame suite detects changes in two-rank MPI point-to-point latency (8 KiB) and
bandwidth (1 MiB) across Aion and Iris regular Broadwell CPU nodes, with prebuilt,
generic Autotools and EasyBuild binaries. The historical measurements use the 2025a
software environment, generic `foss/2025a` and EasyBuild/prebuilt `gompi/2025a`.
The strict `foss` EasyBuild recipe is represented separately in the December 2026 experiments below.

Aion has two sockets and eight NUMA domains; the CPU pairs are 0/1 (same NUMA),
0/16 (same socket, different NUMA), 0/64 (different sockets), and CPU 0 on each
of two nodes. Iris Broadwell has two sockets and two NUMA domains, using pairs 0/2
and 0/1; different NUMA within one socket is not applicable. CPU 0 is used on
both nodes for inter-node tests. See the saved topology captures. This produces 24
Aion and 18 Iris performance configurations. Exclusive allocations reduce contention;
node selection and InfiniBand switch locality still vary. Historical placement was
requested with Slurm CPU binding; the revised kernel-affinity verification was exercised on both clusters in December 2026.

## Results

The medians of historical runs 1–3 are summarized below as ranges across binary
sources (not confidence intervals). All 210 historical performance measurements
from runs 1–5 remain available in `../results/all_measurements.csv` and original JSON.

| Cluster | Placement | Latency (µs) | Bandwidth (MB/s) |
|---|---|---:|---:|
| Aion | Same NUMA | 0.57–0.58 | 14,689–14,799 |
| Aion | Different NUMA | 2.32–2.33 | 12,025–12,104 |
| Aion | Different socket | 3.77–3.78 | 9,431–9,499 |
| Aion | Inter-node | 4.32–4.36 | 12,285–12,326 |
| Iris | Same NUMA | 1.81–1.82 | 16,442–16,580 |
| Iris | Different socket | 3.63–3.65 | 16,564–16,674 |
| Iris | Inter-node | 3.89 | 12,120–12,126 |

![Latency by placement](figures/fig1_latency_by_placement.png)

![Bandwidth by placement](figures/fig2_bandwidth_by_placement.png)

Aion latency rises as the communication path crosses NUMA and socket boundaries;
inter-node traffic includes the network path. Aion same-NUMA CPUs also share L3 cache,
so cache locality and NUMA effects are not independently isolated. Iris demonstrates
higher intra-node bandwidth in these specific tests; this is not a general ranking
of processors. The three binary sources have close calibration medians, consistent
with a shared compiler/MPI family. Different jobs may use different physical nodes,
so this does not prove equivalence of the builds.

## References and stability

The reference values are expected to remain reasonably stable
under unchanged hardware, software versions, MPI transport
settings, message sizes and process placement. This expectation
is supported by repeated measurements, low variability in most
configurations and independent validation runs. Changes to MPI
libraries, compiler settings, firmware or network topology may
legitimately shift expected performance and require
recalibration. The current thresholds are preliminary empirical
tolerances rather than guarantees of long-term stability.


References are per cluster, benchmark, placement and binary source. The median of
runs 1–3 is used (rounded) except for Aion inter-node latency: its 3.90 µs reference
is anchored to observed same-leaf results (runs 1 and 4), with a 4.68 µs upper limit
that also allows measured cross-leaf paths. Run 4 is therefore not independent for
this reference. `reference_audit.csv` gives calibration CV and observed deviation for
each configuration; the maximum CV is 6.077% (Aion prebuilt inter-node latency), and
the maximum observed deviation from its own calibration median is 9.954%. Most
configurations are more stable. These statistics are descriptive, not confidence bounds.

The 10–20% upper latency and 10–15% lower bandwidth guards are engineering tolerances
intended to detect meaningful deterioration while allowing observed variation. The
opposite-side guards (-25% latency, +25% bandwidth) flag unexpected improvements as
possible configuration/transport changes, not necessarily harmful performance loss.
The audit finds one measurement outside today's bounds in each of runs 4 and 5;
run 4 originally used different bounds, so this is a retrospective comparison.
The original run 5 recorded one Aion performance failure and no Iris failures.

![Multi-run stability](figures/fig4_run_stability.png)

## Deviations and limitations

The recorded Iris inter-node latency of 5.39 µs for a pair involving iris-078 exceeds
the healthy 3.89 µs reference by 38.6% and the 4.47 µs upper limit. The switch-locality
capture supports a node-associated deviation, not a proven hardware root cause.

![Network locality and regression](figures/fig3_switch_locality_and_regression.png)

Aion generic different-NUMA bandwidth increased from a 12,104 MB/s reference to
17,407.66 MB/s (run 4, +43.8%) and 16,695.89 MB/s (run 5, +37.9%), both exceeding
15,130 MB/s. The four manual binary/environment combinations on aion-0159 returned
11,969–12,126 MB/s. The cause remains unresolved; these are unexpected improvements,
not demonstrated harmful regressions. Do not remove the data or widen bounds to hide them.
To investigate, repeat all three sources on identical exclusive nodes, capture affinity,
module list, MPI transport settings and binary identity, and vary one factor at a time.

Three calibration samples are insufficient to estimate rare false alarms; collect more
independent allocations across different healthy nodes and switch paths, reserve
verification samples, and document any exclusions. Hardware/firmware, MPI library,
compiler flags, topology or transport changes may legitimately shift the baseline.
Recalibrate only after understanding a change. The controller, affinity checks and custom EasyBuild recipe were subsequently exercised on both clusters; see the December validation below and the root README for reproduction.

## December 7–8, 2026: live validation of the revised implementation

The revised suite was exercised on ReFrame 4.8.4 under `env/testing/2025a`. Two Aion full runs failed at the build-fixture sanity stage with `'NoneType' object has no attribute 'exitcode'` although compilation completed. Disabling the global `trap_job_errors` resolved this in the next full run; explicit benchmark exit-code and sanity checks remain. The Aion `revised3` run (16565224) passed all 26 checks. Iris `revised1` (6485577) passed 18 checks, failed 2 performance checks and skipped 6 inapplicable placements. Both generic and EasyBuild gompi fixtures and all their applicable benchmarks passed. Prior prebuilt-only checks passed 8/8 on Aion and 6 applicable tests on Iris.

The custom EasyBuild `foss/2025a` recipe was then verified on both clusters using distinct staged installation paths containing `7.5-foss-2025a`. Aion `revised3` produced 48 rank-affinity records and six distinct executable paths across the three acquisition methods. Iris `foss1` and `foss4b` each produced 12 rank-affinity records and paths to the two new executables for both ranks. The affinity wrapper observes placement before MPI initialization, not during MPI communication.

### New calibration and independent validation

Calibration uses Aion `foss1`, `foss2`, `foss3` and Iris `foss1`, `foss2b`, `foss3`. There are 42 included measurements (24 Aion, 18 Iris), three per configuration, with no exclusions. The medians below are stored separately from historical gompi references. Held-out validation uses Aion `foss4` (16565849, 9/9 checks passed) and Iris `foss4b` (6495281, 7 passes, 2 expected skips). Both have exit code 0:0 and nonzero reference values with active bounds.

| Cluster | Placement | Metric | Reference | Min–max calibration | Validation | Deviation | Lower / upper tolerance |
|---|---|---|---:|---|---:|---:|---|
| Aion | same_numa | latency (µs) | 0.58 | 0.57–0.60 | 0.57 | −1.72% | −25% / +15% |
| Aion | diff_numa | latency (µs) | 2.32 | 2.32–2.32 | 2.33 | +0.43% | −25% / +10% |
| Aion | diff_socket | latency (µs) | 3.78 | 3.76–3.79 | 3.77 | −0.26% | −25% / +10% |
| Aion | inter_node | latency (µs) | 3.88 | 3.88–3.88 | 3.87 | −0.26% | −25% / +20% |
| Aion | same_numa | bandwidth (MB/s) | 14759.28 | 14666.56–14794.44 | 14726.76 | −0.22% | −10% / +25% |
| Aion | diff_numa | bandwidth (MB/s) | 12070.97 | 11950.34–12076.34 | 12036.38 | −0.29% | −10% / +25% |
| Aion | diff_socket | bandwidth (MB/s) | 9426.16 | 9364.70–11044.10 | 10997.98 | +16.68% | −10% / +25% |
| Aion | inter_node | bandwidth (MB/s) | 12328.99 | 12328.47–12329.03 | 12329.01 | +0.0002% | −15% / +25% |
| Iris | same_numa | latency (µs) | 1.80 | 1.80–1.81 | 1.81 | +0.56% | −25% / +10% |
| Iris | diff_socket | latency (µs) | 3.65 | 3.65–3.65 | 3.65 | 0.00% | −25% / +10% |
| Iris | inter_node | latency (µs) | 4.09 | 3.88–4.17 | 4.08 | −0.24% | −25% / +15% |
| Iris | same_numa | bandwidth (MB/s) | 16577.94 | 16177.43–16599.74 | 16717.62 | +0.84% | −10% / +25% |
| Iris | diff_socket | bandwidth (MB/s) | 16555.83 | 16551.45–16611.30 | 16771.38 | +1.30% | −12% / +25% |
| Iris | inter_node | bandwidth (MB/s) | 12123.67 | 12111.35–12126.36 | 12116.80 | −0.06% | −10% / +25% |

All 14 held-out measurements meet the active thresholds. The largest absolute deviation is 16.68% on Aion (higher bandwidth) and 1.30% on Iris. The figures below show held-out performance and deviations; historical figures remain separate.

![Held-out latency and bandwidth](figures/foss_validation_comparison.png)

![Held-out deviations and active bounds](figures/foss_validation_bounds.png)

### New anomalies and operational limitations

- On Iris `revised1`, both prebuilt same-NUMA tests failed on `iris-078`: 4.68 µs versus 1.82 µs (+157.14%), and 7836.07 MB/s versus 16442 MB/s (−52.34%). Both ranks had expected initial CPU IDs 0/2, socket 0, NUMA 0 and distinct cores. This is a node-associated observation, not proof of hardware failure. Other tests on `iris-079` showed normal values. Retain the failed report and do not recalibrate from it. Controlled repeat measurements and MPI-internal binding/transport and frequency checks would be needed to isolate the cause.
- Aion generic diff-NUMA bandwidth returned to 12042.4 MB/s in `revised3`; the historical unusually high values remain unexplained. In the new foss calibration, Aion cross-socket bandwidth ranged from 9364.70 to 11044.10 MB/s (sample CV about 9.58%). The held-out 10997.98 MB/s repeats the higher level but lies within the +25% guard. The observations are too few to establish a distribution or causal mechanism.
- Iris controller 6485859 timed out after finishing `foss1` and starting `foss2`. Controller 6488606 also timed out while waiting for benchmark jobs. Separate calibration allocations succeeded; a 12-hour controller request for `foss4b` completed in 56 min 9 s. Controller duration includes Slurm queue delays and is not the benchmark runtime. Do not mix interrupted runs with calibration data.
- The full gompi-selected suite and separate foss-selected EasyBuild checks establish coverage of the three acquisition methods on both clusters. Full reproduction runs using the default EasyBuild foss/2025a configuration were completed on December 8–9, 2026. Aion (`repro1`) passed all 26 checks. Iris (`repro1`) passed 19 checks, skipped six inapplicable configurations and detected one performance regression on `iris-103`. The failed benchmark subsequently passed on `iris-076`. The original failed runs are retained as evidence. The exact root cause of the node-associated performance deviations remains unresolved.

### Conclusion

The revised tests exercise the requested message sizes and supported placements, independently install source-built OMB, log rank affinity and binary provenance, and enforce source-specific performance bounds. The December experiments add 14 calibrated EasyBuild foss references and 14 successful held-out performance checks. The measured deviations support the usefulness of regression testing while the unresolved anomalies and limited calibration size constrain claims about long-term stability. The new references should be retained, and future recalibration should use controlled, independently allocated samples and documented exclusion criteria.
