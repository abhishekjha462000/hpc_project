#!/bin/bash -l
set -euo pipefail

if ! command -v lstopo-no-graphics >/dev/null 2>&1; then
    module load system/hwloc 2>/dev/null || module load env/testing/2025a system/hwloc
fi

echo "=== Hostname: $(hostname) ==="
echo ""
echo "--- lscpu Summary ---"
lscpu | grep -E "Model name|CPU\(s\):|Thread|Core|Socket|NUMA node"
echo ""
echo "--- InfiniBand HCA NUMA Locality ---"
for dev in /sys/class/infiniband/*; do
    if [ -e "$dev/device/numa_node" ]; then
        echo "$(basename "$dev"): NUMA node $(cat "$dev/device/numa_node")"
    fi
done
echo ""
echo "--- hwloc Summary (Sockets & NUMA nodes) ---"
lstopo-no-graphics --only Package
lstopo-no-graphics --only NUMANode
echo ""
echo "--- Compact Topology (Logical & Physical IDs) ---"
lstopo-no-graphics --no-io --no-bridges --merge
