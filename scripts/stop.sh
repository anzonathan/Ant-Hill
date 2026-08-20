#!/bin/bash
# Stop all services
pkill -f "hive_brain.py" 2>/dev/null || true
pkill -f "agent_node.py" 2>/dev/null || true
pkill -f "uvicorn" 2>/dev/null || true
echo "All services stopped."
