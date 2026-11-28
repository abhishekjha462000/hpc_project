import os
import sys
import reframe as rfm
import reframe.utility.sanity as sn

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from checks.fixtures.omb_build import OsuBuildGeneric, OsuBuildEasyBuild


# Core pairs derived from hwloc/lscpu (saved in report/*_topology.txt):
# - Aion (AMD EPYC 7H12): 2 sockets, 8 NUMA nodes (16 cores/NUMA), mlx5_0 on NUMA 0
# - Iris (Intel Xeon E5-2680 v4, broadwell): 2 sockets, 2 NUMA nodes (interleaved even/odd), mlx5_0 on NUMA 0
TOPOLOGY_MAP = {
    'aion': {
        'same_numa': '0,1',
        'diff_numa': '0,16',
        'diff_socket': '0,64',
        'inter_node': '0',
    },
    'iris': {
        'same_numa': '0,2',
        'diff_numa': None,   # 1 NUMA node per socket on Iris Skylake
        'diff_socket': '0,1',
        'inter_node': '0',
    },
}


class OsuBenchmarkBase(rfm.RunOnlyRegressionTest):
    """Base class for OSU Micro-Benchmarks 7.5 MPI latency and bandwidth checks."""

    valid_systems = ['aion:batch', 'iris:batch']
    placement = parameter(['same_numa', 'diff_numa', 'diff_socket', 'inter_node'])
    benchmark = parameter(['osu_latency', 'osu_bw'])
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
        self.job.launcher.options += [f'--cpu-bind=map_cpu:{cpu_bind}']

    @run_before('performance')
    def set_perf_patterns(self):
        if self.benchmark == 'osu_latency':
            self.perf_patterns = {
                'latency': sn.extractsingle(r'^8192\s+(\S+)', self.stdout, 1, float)
            }
            self.reference = {
                '*': {'latency': (0, None, None, 'us')}
            }
        else:
            self.perf_patterns = {
                'bandwidth': sn.extractsingle(r'^1048576\s+(\S+)', self.stdout, 1, float)
            }
            self.reference = {
                '*': {'bandwidth': (0, None, None, 'MB/s')}
            }

    @sanity_function
    def assert_completed(self):
        if self.benchmark == 'osu_latency':
            return sn.assert_found(r'^8192\s+\d+\.\d+', self.stdout)
        return sn.assert_found(r'^1048576\s+\d+\.\d+', self.stdout)


@rfm.simple_test
class OsuPrebuiltTest(OsuBenchmarkBase):
    """Run OSU 7.5 using the prebuilt ULHPC perf/OSU-Micro-Benchmarks module."""

    descr = 'OSU MPI Benchmarks (7.5) - Prebuilt ULHPC Module'
    valid_prog_environs = ['builtin']
    modules = ['perf/OSU-Micro-Benchmarks/7.5-gompi-2025a']
    tags = {'prebuilt'}

    @run_before('run')
    def set_executable(self):
        self.executable = self.benchmark


@rfm.simple_test
class OsuGenericBuildTest(OsuBenchmarkBase):
    """Run OSU 7.5 compiled from upstream source via OsuBuildGeneric fixture."""

    descr = 'OSU MPI Benchmarks (7.5) - Generic Source Build'
    valid_prog_environs = ['foss-2025a']
    omb_build = fixture(OsuBuildGeneric, scope='environment')
    tags = {'generic'}

    @run_before('run')
    def set_executable(self):
        self.executable = os.path.join(
            self.omb_build.stagedir,
            'install', 'libexec', 'osu-micro-benchmarks', 'mpi', 'pt2pt',
            self.benchmark
        )


@rfm.simple_test
class OsuEasyBuildTest(OsuBenchmarkBase):
    """Run OSU 7.5 compiled via EasyBuild (OsuBuildEasyBuild fixture) and verify binary path."""

    descr = 'OSU MPI Benchmarks (7.5) - EasyBuild Compile'
    valid_prog_environs = ['builtin']
    omb_eb = fixture(OsuBuildEasyBuild, scope='environment')
    tags = {'easybuild'}

    @run_before('run')
    def set_executable(self):
        self.prerun_cmds = []
        for m in self.omb_eb.build_system.generated_modules:
            if m.get('path'):
                self.prerun_cmds.append(f"module use {m['path']}")
            self.prerun_cmds.append(f"module load {m['name']}")
        self.prerun_cmds.append(f'which {self.benchmark}')
        self.executable = self.benchmark

    @sanity_function
    def assert_completed(self):
        return sn.all([
            super().assert_completed(),
            sn.assert_found(r'OsuBuildEasyBuild.*' + self.benchmark, self.stdout),
        ])
