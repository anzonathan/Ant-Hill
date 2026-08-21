# Setup Guide

## Quick Start (Mac - 2D Prototype)

```bash
# 1. Install Python deps
pip install -r requirements.txt

# 2. Start Ollama (if not running)
ollama serve &

# 3. Start backend
uvicorn src.backend.server_2d:app --host 0.0.0.0 --port 8000

# 4. Start frontend
cd src/frontend-svelte
pnpm install
pnpm dev
```

**Open:** http://localhost:3000

---

## Ubuntu VM - Gazebo 3D Simulation

> **Note:** ROS2 Humble requires Ubuntu 22.04. If you're on Ubuntu 25.x (resolute), use Docker.

### Option A: Docker (Recommended for Ubuntu 25.x)

```bash
# Install Docker
sudo apt update
sudo apt install -y docker.io
sudo usermod -aG docker $USER
newgrp docker

# Run ROS2 Humble container
docker run -it --name ros2_env \
  -v ~/Hive:/root/Hive \
  ros:humble-desktop bash

# Inside container:
apt update
apt install -y python3-pip
pip install networkx pyyaml

# Build ROS2 package
cd /root/Hive/src/ros2_nodes
colcon build
source install/setup.bash

# Launch Gazebo
ros2 launch hive_mind gazebo_warehouse.launch.py
```

### Option B: Native (Ubuntu 22.04 only)

```bash
sudo apt update
sudo apt install -y ros-humble-desktop ros-humble-gazebo-ros-pkgs
source /opt/ros/humble/setup.bash
```

### Connect to Mac's Ollama

```bash
# On Mac - start Ollama on all interfaces:
OLLAMA_HOST=0.0.0.0 ollama serve

# On Ubuntu VM - update agents.yaml:
# base_url: http://192.168.0.114:11434

# Or run Ollama locally on Ubuntu:
curl -fsSL https://ollama.com/install.sh | sh
ollama serve &
# Then use base_url: http://localhost:11434
```

---

## Configuration

Edit `simulation/config/agents.yaml`:

```yaml
agents:
  - id: agent_1
    type: rover
    start: [0, 0]
    battery: 100
  - id: agent_2
    type: rover
    start: [5, 0]
    battery: 100
  # ... up to 6 agents

zones:
  warehouse_a: {x: 10, y: 5, type: target}
  warehouse_b: {x: 15, y: 8, type: target}
  red_zone: {x: 7, y: 3, type: no_go}
  charging: {x: 0, y: 10, type: resource}

llm:
  provider: ollama
  model: gemma3:1b
  base_url: http://localhost:11434
```

---

## Project Structure

```
├── src/
│   ├── backend/
│   │   └── server_2d.py           # FastAPI + 2D sim engine
│   ├── frontend-svelte/           # Svelte UI
│   │   ├── src/lib/
│   │   │   ├── WorldCanvas.svelte
│   │   │   ├── AgentPanel.svelte
│   │   │   └── ChatPanel.svelte
│   │   └── package.json
│   └── ros2_nodes/                # ROS2 Gazebo nodes
│       ├── package.xml
│       ├── CMakeLists.txt
│       ├── setup.py
│       ├── agent_node.py
│       └── hive_brain.py
├── simulation/
│   ├── config/agents.yaml
│   ├── gazebo/warehouse_world/model.sdf
│   └── launch/gazebo_warehouse.launch.py
├── docs/
├── requirements.txt
└── README.md
```

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Gazebo black screen | `export DISPLAY=:0` |
| ROS2 not found | `source /opt/ros/humble/setup.bash` |
| Agent not moving | `ros2 topic list \| grep hive` |
| Ollama timeout | `curl http://localhost:11434` |
| Port 8000 in use | `lsof -i :8000` then kill |
| pnpm: command not found | `npm install -g pnpm` |
| Ubuntu 25.x can't find ros-humble | Use Docker: `docker run -it ros:humble-desktop bash` |
| Ollama not reachable from VM | `OLLAMA_HOST=0.0.0.0 ollama serve` on Mac |
