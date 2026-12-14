# Project Contributions

## Abhishek Jha (@abhishekjha462000)

Set up the project and developed the initial implementation:

- Initial repository structure and ReFrame configuration for Aion and Iris.
- OSU Micro-Benchmarks checks for the prebuilt, generic and EasyBuild binary sources.
- Build fixtures, process pinning and placement handling (same NUMA, different NUMA, different socket and inter-node).
- Iris Broadwell support, including a PMIx workaround.
- Portable sbatch runner and topology inspection scripts.
- Baseline runs on both clusters, reference values and two-sided thresholds.
- Analysis and plotting scripts and the report figures.
- Making foss/2025a the default toolchain and running the full reproduction on Aion and Iris.
- README documentation, including slow-node observations (iris-078, iris-103).
- Presentation slides (index.html) and their GitHub Pages deployment.

## Akash Chodishetty

- Presented the introductory part of the presentation (project overview, OSU Micro-Benchmarks, topology measurement and rank placements, and experimental scope), before the Aion results.

## Mukhamed (@magakishiev)

Extended and validated the team's original implementation:

- Automated CPU affinity and binary provenance verification.
- EasyBuild foss/2025a implementation and testing.
- Improved compilation and error handling.
- Additional experiments on Aion and Iris.
- 42 additional baseline measurements.
- 14 new reference values and 14 successful validation tests.
- Performance regression analysis and documentation.

Original contribution: commit a46ec27.
Integrated into main through Pull Request #1.
