#!/bin/bash
# Start 2D version (no ROS2/Gazebo needed)
set -e

echo "=== Hive Mind 2D ==="
echo "Starting backend..."

uvicorn src.backend.server_2d:app --host 0.0.0.0 --port 8000 --reload &
SERVER_PID=$!

sleep 2

echo "=== Running ==="
echo "Open: src/frontend/index_2d.html"
echo "API: http://localhost:8000/state"
echo ""
echo "Commands:"
echo "  agent 1 go to warehouse_a"
echo "  all to charging"
echo "  stop"
echo "  status"
echo ""
echo "Or click grid to set goal."
echo ""
echo "Press Ctrl+C to stop"

trap "kill $SERVER_PID 2>/dev/null; exit" INT TERM
wait
