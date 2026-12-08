site_configuration = {
    'general': [{'trap_job_errors': False}],
    'systems': [
        {
            'name': 'aion',
            'descr': 'ULHPC Aion Cluster',
            'hostnames': ['aion-.*'],
            'modules_system': 'lmod',
            'partitions': [
                {
                    'name': 'batch',
                    'descr': 'Aion regular CPU nodes',
                    'scheduler': 'slurm',
                    'launcher': 'srun',
                    'access': ['-p batch', '--qos=normal'],
                    'environs': ['foss-2025a', 'ulhpc-2025a'],
                    'max_jobs': 8,
                },
            ],
        },
        {
            'name': 'iris',
            'descr': 'ULHPC Iris Cluster',
            'hostnames': ['iris-.*'],
            'modules_system': 'lmod',
            'partitions': [
                {
                    'name': 'batch',
                    'descr': 'Iris regular CPU nodes',
                    'scheduler': 'slurm',
                    'launcher': 'srun',
                    'access': ['-p batch', '--qos=normal', '-C broadwell'],
                    # Force PMIx hash GDS on Iris Broadwell nodes to avoid shared-memory
                    # GDS (ds12/ds21) initialization failures under Slurm srun with OpenMPI 5.
                    'env_vars': [['PMIX_MCA_gds', 'hash']],
                    'environs': ['foss-2025a', 'ulhpc-2025a'],
                    'max_jobs': 8,
                },
            ],
        },
    ],
    'environments': [
        {
            'name': 'foss-2025a',
            'modules': ['env/testing/2025a', 'toolchain/foss/2025a'],
            'cc': 'mpicc',
            'cxx': 'mpicxx',
            'ftn': 'mpif90',
        },
        {
            'name': 'ulhpc-2025a',
            'modules': ['env/testing/2025a'],
            'cc': 'cc',
            'cxx': 'c++',
        },
    ],
    'logging': [
        {
            'handlers': [
                {
                    'type': 'stream',
                    'name': 'stdout',
                    'level': 'info',
                    'format': '%(message)s',
                },
            ],
            'handlers_perflog': [
                {
                    'type': 'filelog',
                    'prefix': '%(check_system)s/%(check_partition)s',
                    'level': 'info',
                    'format': (
                        '%(check_job_completion_time)s|reframe %(version)s|'
                        '%(check_info)s|%(check_perf_var)s=%(check_perf_value)s|'
                        'unit=%(check_perf_unit)s'
                    ),
                    'append': True,
                },
            ],
        },
    ],
}
