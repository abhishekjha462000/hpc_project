import os
from pathlib import Path

import reframe as rfm
import reframe.utility.sanity as sn


class OsuBuildGeneric(rfm.CompileOnlyRegressionTest):
    """Compile OSU Micro-Benchmarks 7.5 from upstream source using Autotools and foss/2025a."""

    descr = 'Compile OSU Micro-Benchmarks 7.5 from source (foss/2025a)'
    valid_systems = ['aion:batch', 'iris:batch']
    valid_prog_environs = ['foss-2025a']
    build_system = 'Autotools'
    build_locally = False
    sourcesdir = None
    time_limit = '10m'

    prebuild_cmds = [
        'curl --fail --silent --show-error --location --retry 3 https://mvapich.cse.ohio-state.edu/download/mvapich/osu-micro-benchmarks-7.5.tar.gz -o omb-7.5.tar.gz',
        'echo "1cf84ac5419456202757a757c5f9a4f5c6ecd05c65783c7976421cfd6020b3b3  omb-7.5.tar.gz" | sha256sum -c -',
        'tar -xzf omb-7.5.tar.gz --strip-components=1',
    ]

    @run_before('compile')
    def set_build_opts(self):
        self.build_job.num_cpus_per_task = 8
        self.build_system.config_opts = [
            'CC=mpicc',
            'CXX=mpicxx',
            f'--prefix={self.stagedir}/install',
        ]
        self.build_system.max_concurrency = 8
        self.postbuild_cmds = ['make install']

    @sanity_function
    def validate_build(self):
        pt2pt_dir = f'{self.stagedir}/install/libexec/osu-micro-benchmarks/mpi/pt2pt'
        return sn.all([
            sn.assert_true(sn.path_exists(f'{pt2pt_dir}/osu_latency')),
            sn.assert_true(sn.path_exists(f'{pt2pt_dir}/osu_bw')),
        ])


class OsuBuildEasyBuild(rfm.CompileOnlyRegressionTest):
    """Compile OSU Micro-Benchmarks 7.5 via EasyBuild (foss-2025a by default; gompi-2025a optional) into a staged prefix."""

    descr = 'Compile OSU Micro-Benchmarks 7.5 via EasyBuild (2025a)'
    valid_systems = ['aion:batch', 'iris:batch']
    valid_prog_environs = ['ulhpc-2025a']
    modules = ['tools/EasyBuild/5.4.1']
    build_system = 'EasyBuild'
    build_locally = False
    sourcesdir = None
    time_limit = '10m'

    @run_before('compile')
    def set_eb_opts(self):
        self.build_job.num_cpus_per_task = 8
        toolchain = os.environ.get('OMB_EB_TOOLCHAIN', 'foss')
        if toolchain == 'gompi':
            recipe = 'OSU-Micro-Benchmarks-7.5-gompi-2025a.eb'
        elif toolchain == 'foss':
            recipe = str(Path(__file__).resolve().parents[2] / 'easyconfigs' /
                         'OSU-Micro-Benchmarks-7.5-foss-2025a.eb')
        else:
            raise ValueError(f'Unsupported OMB_EB_TOOLCHAIN: {toolchain}')
        self.build_system.easyconfigs = [recipe]
        self.build_system.options = [
            '--force',
            '--detect-loaded-modules=ignore',
        ]

    @sanity_function
    def validate_eb_build(self):
        return sn.assert_found(r'Build succeeded for 1 out of 1', self.stdout)
