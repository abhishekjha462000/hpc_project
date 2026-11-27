import os
import sys
import reframe as rfm
import reframe.utility.sanity as sn

# Ensure repo root is on sys.path so fixture imports work from any directory
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from checks.fixtures.omb_build import OsuBuildGeneric, OsuBuildEasyBuild


# Core pairs mapped from lscpu/hwloc for each cluster
TOPOLOGY_MAP = {
    'aion': {
        'same_numa': '0,1',
        'diff_numa': '0,16',
        'diff_socket': '0,64',
    },
}


class OsuBenchmarkBase(rfm.RunOnlyRegressionTest):
    valid_systems = ['aion:batch']
    placement = parameter(['same_numa', 'diff_numa', 'diff_socket', 'inter_node'])
    benchmark = parameter(['osu_latency', 'osu_bw'])
    time_limit = '5m'
    num_tasks = 2

    @run_before('run')
    def configure_benchmark(self):
        if self.benchmark == 'osu_latency':
            self.executable_opts = ['-m', '8192:8192']
        else:
            self.executable_opts = ['-m', '1048576:1048576']

    @run_before('run')
    def configure_placement(self):
        sys_name = self.current_system.name
        if self.placement == 'inter_node':
            self.num_tasks_per_node = 1
            self.exclusive_access = False
        else:
            self.num_tasks_per_node = 2
            self.exclusive_access = True
            cpu_pair = TOPOLOGY_MAP[sys_name][self.placement]
            self.job.launcher.options += [f'--cpu-bind=map_cpu:{cpu_pair}']

    @sanity_function
    def assert_completed(self):
        if self.benchmark == 'osu_latency':
            return sn.assert_found(r'^8192\s+\d+\.\d+', self.stdout)
        return sn.assert_found(r'^1048576\s+\d+\.\d+', self.stdout)

    @performance_function('us')
    def latency(self):
        if self.benchmark != 'osu_latency':
            return 0.0
        return sn.extractsingle(r'^8192\s+(\S+)', self.stdout, 1, float)

    @performance_function('MB/s')
    def bandwidth(self):
        if self.benchmark != 'osu_bw':
            return 0.0
        return sn.extractsingle(r'^1048576\s+(\S+)', self.stdout, 1, float)


@rfm.simple_test
class OsuPrebuiltTest(OsuBenchmarkBase):
    descr = 'OSU MPI Benchmarks (7.5) - Prebuilt ULHPC Module'
    valid_prog_environs = ['builtin']
    modules = ['perf/OSU-Micro-Benchmarks/7.5-gompi-2025a']
    tags = {'prebuilt'}

    @run_before('run')
    def set_executable(self):
        self.executable = self.benchmark


@rfm.simple_test
class OsuGenericBuildTest(OsuBenchmarkBase):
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
        self.executable = self.benchmark
