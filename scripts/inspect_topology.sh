#!/usr/bin/env bash
set -euo pipefail

module load system/hwloc

echo "=== Hostname: $(hostname) ==="
echo ""
echo "--- Summary (Sockets, NUMA nodes, Cores) ---"
lstopo-no-graphics --only Package
lstopo-no-graphics --only NUMANode
echo ""
echo "--- Compact Topology (Logical & Physical IDs) ---"
lstopo-no-graphics --no-io --no-bridges --merge
