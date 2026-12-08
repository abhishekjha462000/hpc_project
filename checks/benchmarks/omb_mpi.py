import os
import sys
import re
import shlex
import reframe as rfm
import reframe.utility.sanity as sn

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from checks.fixtures.omb_build import OsuBuildGeneric, OsuBuildEasyBuild


# Core pairs derived from exclusive hwloc/lscpu captures (saved in report/*_topology.txt):
# - Aion (AMD EPYC 7H12): 2 sockets, 8 NUMA nodes (16 cores/NUMA), mlx5_0 on NUMA 0.
#   Note: cores 0,1 share both NUMA node 0 and the same 16 MB L3 CCX (L3 L#0: cores 0-3).
# - Iris (Intel Xeon E5-2680 v4, broadwell): 2 sockets, 2 NUMA nodes (interleaved even/odd),
#   mlx5_0 on NUMA 0.
TOPOLOGY_MAP = {
    'aion': {
        'same_numa': '0,1',
        'diff_numa': '0,16',
        'diff_socket': '0,64',
        'inter_node': '0',
    },
    'iris': {
        'same_numa': '0,2',
        'diff_numa': None,   # 1 NUMA node per socket on Iris Broadwell
        'diff_socket': '0,1',
        'inter_node': '0',
    },
}

# Empirical per-cluster, per-source, per-test baselines (medians across runs 1-3; run 4 held out for verification).
# Format: (reference_value, lower_thres, upper_thres, unit)
# - Latency: upper guard (+10% to +15%) catches regressions; generous lower guard (-25%) flags unexplained shifts.
# - Exception: Aion inter_node latency (3.90 us, +20% = 4.68 us) is NOT the runs 1-3 median
#   (4.32-4.36 us, spine hops). It is deliberately anchored to the same-leaf level observed in
#   runs 1 and 4 (3.89-4.03 us, see report/aion_switch_topology.txt), so run 4 is not an
#   independent check for that value; 4.68 us safely passes cross-leaf spine hops (4.32-4.49 us).
# - Bandwidth: lower guard (-10% to -15%, -12% on Iris diff_socket) catches regressions; upper guard (+25%)
#   flags unexplained jumps (e.g. transport or compiler-flag changes).
# - Iris thresholds anchor to healthy Broadwell nodes to flag degraded hardware (e.g. iris-078/096/102).
REFERENCE_MAP = {
    'aion:batch': {
        'prebuilt': {
            'osu_latency': {
                'same_numa':   (0.58, -0.25, 0.15, 'us'),
                'diff_numa':   (2.32, -0.25, 0.10, 'us'),
                'diff_socket': (3.78, -0.25, 0.10, 'us'),
                'inter_node':  (3.90, -0.25, 0.20, 'us'),
            },
            'osu_bw': {
                'same_numa':   (14787.0, -0.10, 0.25, 'MB/s'),
                'diff_numa':   (12088.0, -0.10, 0.25, 'MB/s'),
                'diff_socket': (9459.0,  -0.10, 0.25, 'MB/s'),
                'inter_node':  (12326.0, -0.15, 0.25, 'MB/s'),
            },
        },
        'generic': {
            'osu_latency': {
                'same_numa':   (0.57, -0.25, 0.15, 'us'),
                'diff_numa':   (2.32, -0.25, 0.10, 'us'),
                'diff_socket': (3.77, -0.25, 0.10, 'us'),
                'inter_node':  (3.90, -0.25, 0.20, 'us'),
            },
            'osu_bw': {
                'same_numa':   (14799.0, -0.10, 0.25, 'MB/s'),
                'diff_numa':   (12104.0, -0.10, 0.25, 'MB/s'),
                'diff_socket': (9499.0,  -0.10, 0.25, 'MB/s'),
                'inter_node':  (12326.0, -0.15, 0.25, 'MB/s'),
            },
        },
        'easybuild': {
            'osu_latency': {
                'same_numa':   (0.58, -0.25, 0.15, 'us'),
                'diff_numa':   (2.33, -0.25, 0.10, 'us'),
                'diff_socket': (3.78, -0.25, 0.10, 'us'),
                'inter_node':  (3.90, -0.25, 0.20, 'us'),
            },
            'osu_bw': {
                'same_numa':   (14689.0, -0.10, 0.25, 'MB/s'),
                'diff_numa':   (12025.0, -0.10, 0.25, 'MB/s'),
                'diff_socket': (9431.0,  -0.10, 0.25, 'MB/s'),
                'inter_node':  (12285.0, -0.15, 0.25, 'MB/s'),
            },
        },
    },
    'iris:batch': {
        'prebuilt': {
            'osu_latency': {
                'same_numa':   (1.82, -0.25, 0.10, 'us'),
                'diff_socket': (3.63, -0.25, 0.10, 'us'),
                'inter_node':  (3.89, -0.25, 0.15, 'us'),
            },
            'osu_bw': {
                'same_numa':   (16442.0, -0.10, 0.25, 'MB/s'),
                'diff_socket': (16674.0, -0.12, 0.25, 'MB/s'),
                'inter_node':  (12120.0, -0.10, 0.25, 'MB/s'),
            },
        },
        'generic': {
            'osu_latency': {
                'same_numa':   (1.81, -0.25, 0.10, 'us'),
                'diff_socket': (3.64, -0.25, 0.10, 'us'),
                'inter_node':  (3.89, -0.25, 0.15, 'us'),
            },
            'osu_bw': {
                'same_numa':   (16580.0, -0.10, 0.25, 'MB/s'),
                'diff_socket': (16564.0, -0.12, 0.25, 'MB/s'),
                'inter_node':  (12126.0, -0.10, 0.25, 'MB/s'),
            },
        },
        'easybuild': {
            'osu_latency': {
                'same_numa':   (1.81, -0.25, 0.10, 'us'),
                'diff_socket': (3.65, -0.25, 0.10, 'us'),
                'inter_node':  (3.89, -0.25, 0.15, 'us'),
            },
            'osu_bw': {
                'same_numa':   (16513.0, -0.10, 0.25, 'MB/s'),
                'diff_socket': (16589.0, -0.12, 0.25, 'MB/s'),
                'inter_node':  (12125.0, -0.10, 0.25, 'MB/s'),
            },
        },
    },
}



# EasyBuild foss/2025a baselines: median of foss1-foss3.
REFERENCE_MAP['aion:batch']['easybuild_foss'] = {
    'osu_latency': {
        'same_numa':   (0.58, -0.25, 0.15, 'us'),
        'diff_numa':   (2.32, -0.25, 0.10, 'us'),
        'diff_socket': (3.78, -0.25, 0.10, 'us'),
        'inter_node':  (3.88, -0.25, 0.20, 'us'),
    },
    'osu_bw': {
        'same_numa':   (14759.28, -0.10, 0.25, 'MB/s'),
        'diff_numa':   (12070.97, -0.10, 0.25, 'MB/s'),
        'diff_socket': (9426.16,  -0.10, 0.25, 'MB/s'),
        'inter_node':  (12328.99, -0.15, 0.25, 'MB/s'),
    },
}


# Iris EasyBuild foss/2025a baselines:
# median of foss1, foss2b and foss3.
REFERENCE_MAP['iris:batch']['easybuild_foss'] = {
    'osu_latency': {
        'same_numa':   (1.80, -0.25, 0.10, 'us'),
        'diff_socket': (3.65, -0.25, 0.10, 'us'),
        'inter_node':  (4.09, -0.25, 0.15, 'us'),
    },
    'osu_bw': {
        'same_numa':   (16577.94, -0.10, 0.25, 'MB/s'),
        'diff_socket': (16555.83, -0.12, 0.25, 'MB/s'),
        'inter_node':  (12123.67, -0.10, 0.25, 'MB/s'),
    },
}

class OsuBenchmarkBase(rfm.RunOnlyRegressionTest):
    """Base class for OSU Micro-Benchmarks 7.5 MPI latency and bandwidth checks."""

    valid_systems = ['aion:batch', 'iris:batch']
    placement = parameter(['same_numa', 'diff_numa', 'diff_socket', 'inter_node'])
    benchmark = parameter(['osu_latency', 'osu_bw'])
    binary_source = None
    time_limit = '5m'
    num_tasks = 2
    exclusive_access = True

    @run_after('setup')
    def skip_unsupported_placement(self):
        sys_name = self.current_system.name
        if TOPOLOGY_MAP[sys_name][self.placement] is None:
            self.skip(f"placement '{self.placement}' not applicable on {sys_name}")

    @run_before('run')
    def configure_benchmark(self):
        if self.benchmark == 'osu_latency':
            self.executable_opts = ['-m', '8192:8192']
        else:
            self.executable_opts = ['-m', '1048576:1048576']

    @run_before('run')
    def configure_placement(self):
        sys_name = self.current_system.name
        cpu_bind = TOPOLOGY_MAP[sys_name][self.placement]
        if self.placement == 'inter_node':
            self.num_tasks_per_node = 1
        else:
            self.num_tasks_per_node = 2
        self.job.launcher.options += [f'--cpu-bind=verbose,map_cpu:{cpu_bind}', '--kill-on-bad-exit=1']

    def wrap_executable(self):
        # The wrapper runs once per Slurm task, then execs the OMB binary.
        cpu_bind = TOPOLOGY_MAP[self.current_system.name][self.placement]
        binary = self.executable
        self.executable = 'bash'
        self.executable_opts = [
            shlex.quote(os.path.join(REPO_ROOT, 'scripts', 'verify_affinity.sh')),
            shlex.quote(cpu_bind), shlex.quote(binary), *self.executable_opts,
        ]

    @run_before('performance')
    def set_perf_patterns(self):
        if self.benchmark == 'osu_latency':
            metric = 'latency'
            self.perf_patterns = {
                'latency': sn.extractsingle(r'^8192\s+(\S+)', self.stdout, 1, float)
            }
        else:
            metric = 'bandwidth'
            self.perf_patterns = {
                'bandwidth': sn.extractsingle(r'^1048576\s+(\S+)', self.stdout, 1, float)
            }

        source = self.binary_source
        if source == 'easybuild' and os.environ.get(
                'OMB_EB_TOOLCHAIN', 'gompi') == 'foss':
            source = 'easybuild_foss'

        refs = {}
        for partition, src_map in REFERENCE_MAP.items():
            ref_tuple = (
                src_map.get(source, {})
                .get(self.benchmark, {})
                .get(self.placement)
            )
            if ref_tuple is not None:
                refs[partition] = {metric: ref_tuple}
        if (source == 'easybuild_foss'
                and self.current_partition.fullname == 'iris:batch'
                and 'easybuild_foss' not in REFERENCE_MAP['iris:batch']):
            # New build configuration: collect measurements before calibrating references.
            unit = 'us' if metric == 'latency' else 'MB/s'
            self.reference = {'*': {metric: (0, None, None, unit)}}
        else:
            if self.current_partition.fullname not in refs:
                raise ValueError(f'Missing reference for {self.current_partition.fullname}: {self.binary_source}/{self.benchmark}/{self.placement}')
            self.reference = refs

    @sanity_function
    def assert_completed(self):
        size = 8192 if self.benchmark == 'osu_latency' else 1048576
        row = rf'^{size}[ \t]+([0-9]+(?:\.[0-9]+)?)[ \t]*$'
        # Read the kernel affinity and topology reported by each launched task.
        prefix = r'^AFFINITY rank={rank} host=([^ \n]+) cpu=([0-9]+) socket=([0-9]+) numa=([0-9]+) core=([0-9]+)$'
        p0, p1 = (prefix.format(rank=i) for i in range(2))
        expected = TOPOLOGY_MAP[self.current_system.name][self.placement].split(',')
        if len(expected) == 1:
            expected *= 2
        host0, host1 = (sn.extractsingle(p, self.stdout, 1) for p in (p0, p1))
        socket0, socket1 = (sn.extractsingle(p, self.stdout, 3) for p in (p0, p1))
        numa0, numa1 = (sn.extractsingle(p, self.stdout, 4) for p in (p0, p1))
        checks = [
            sn.assert_eq(self.job.exitcode, 0),
            sn.assert_eq(sn.count(sn.extractall(row, self.stdout, 1)), 1),
            sn.assert_gt(sn.extractsingle(row, self.stdout, 1, float), 0),
            sn.assert_eq(sn.count(sn.extractall(r'^AFFINITY rank=', self.stdout)), 2),
            sn.assert_eq(sn.extractsingle(p0, self.stdout, 2), expected[0]),
            sn.assert_eq(sn.extractsingle(p1, self.stdout, 2), expected[1]),
        ]
        if self.placement == 'inter_node':
            checks.append(sn.assert_ne(host0, host1))
        else:
            checks.append(sn.assert_eq(host0, host1))
            if self.placement == 'same_numa':
                checks.extend([sn.assert_eq(socket0, socket1), sn.assert_eq(numa0, numa1),
                               sn.assert_ne(sn.extractsingle(p0, self.stdout, 5),
                                            sn.extractsingle(p1, self.stdout, 5))])
            elif self.placement == 'diff_numa':
                checks.extend([sn.assert_eq(socket0, socket1), sn.assert_ne(numa0, numa1)])
            else:
                checks.append(sn.assert_ne(socket0, socket1))
        return sn.all(checks)


@rfm.simple_test
class OsuPrebuiltTest(OsuBenchmarkBase):
    """Run OSU 7.5 using the prebuilt ULHPC perf/OSU-Micro-Benchmarks module."""

    descr = 'OSU MPI Benchmarks (7.5) - Prebuilt ULHPC Module'
    valid_prog_environs = ['ulhpc-2025a']
    modules = ['perf/OSU-Micro-Benchmarks/7.5-gompi-2025a']
    binary_source = 'prebuilt'
    tags = {'prebuilt'}

    @run_before('run')
    def set_executable(self):
        self.executable = self.benchmark
        self.wrap_executable()


@rfm.simple_test
class OsuGenericBuildTest(OsuBenchmarkBase):
    """Run OSU 7.5 compiled from upstream source via OsuBuildGeneric fixture."""

    descr = 'OSU MPI Benchmarks (7.5) - Generic Source Build'
    valid_prog_environs = ['foss-2025a']
    omb_build = fixture(OsuBuildGeneric, scope='environment')
    binary_source = 'generic'
    tags = {'generic'}

    @run_before('run')
    def set_executable(self):
        self.executable = os.path.join(
            self.omb_build.stagedir,
            'install', 'libexec', 'osu-micro-benchmarks', 'mpi', 'pt2pt',
            self.benchmark
        )
        self.wrap_executable()

    @sanity_function
    def assert_completed(self):
        prefix = re.escape(os.path.realpath(self.omb_build.stagedir))
        return sn.all([super().assert_completed(), *[
            sn.assert_found(rf'^BINARY rank={rank} path={prefix}/[^\n]*/{self.benchmark}$', self.stdout)
            for rank in (0, 1)
        ]])


@rfm.simple_test
class OsuEasyBuildTest(OsuBenchmarkBase):
    """Run OSU 7.5 compiled via EasyBuild (OsuBuildEasyBuild fixture) and verify binary path."""

    descr = 'OSU MPI Benchmarks (7.5) - EasyBuild Compile'
    valid_prog_environs = ['ulhpc-2025a']
    omb_eb = fixture(OsuBuildEasyBuild, scope='environment')
    binary_source = 'easybuild'
    tags = {'easybuild'}

    @run_before('run')
    def set_executable(self):
        self.prerun_cmds = []
        for m in self.omb_eb.build_system.generated_modules:
            if m.get('path'):
                self.prerun_cmds.append(f"module use {m['path']}")
            self.prerun_cmds.append(f"module load {m['name']}")
        self.prerun_cmds.append(f'command -v {self.benchmark}')
        self.executable = self.benchmark
        self.wrap_executable()

    @sanity_function
    def assert_completed(self):
        prefix = re.escape(os.path.realpath(self.omb_eb.stagedir))
        return sn.all([super().assert_completed(), *[
            sn.assert_found(rf'^BINARY rank={rank} path={prefix}/[^\n]*/{self.benchmark}$', self.stdout)
            for rank in (0, 1)
        ]])
