#!/bin/bash
# Start all services
set -e

source /opt/ros/humble/setup.bash

echo "Starting Hive Brain..."
python3 src/ros2_nodes/hive_brain.py &
BRAIN_PID=$!

sleep 2

echo "Starting agents..."
python3 src/ros2_nodes/agent_node.py agent_1 &
python3 src/ros2_nodes/agent_node.py agent_2 &
python3 src/ros2_nodes/agent_node.py agent_3 &

echo "Starting backend..."
uvicorn src.backend.server:app --host 0.0.0.0 --port 8000 --reload &
BACKEND_PID=$!

echo "=== Hive Mind Running ==="
echo "Frontend: src/frontend/index.html"
echo "API: http://localhost:8000/health"
echo ""
echo "Press Ctrl+C to stop"

trap "kill $BRAIN_PID $BACKEND_PID 2>/dev/null; exit" INT TERM
wait
