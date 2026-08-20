# Setup Guide (Ubuntu)

## Prerequisites

- Ubuntu 22.04+ (ROS2 Humble)
- Python 3.10+
- Ollama

## Quick Start

```bash
# 1. Run setup script
./scripts/setup_ubuntu.sh

# 2. Start Ollama (new terminal)
ollama serve &

# 3. Launch
./scripts/start.sh
```

## Manual Setup

### 1. ROS2 Humble

```bash
sudo apt update
sudo apt install -y ros-humble-desktop ros-humble-gazebo-ros-pkgs
source /opt/ros/humble/setup.bash
```

### 2. Python Dependencies

```bash
pip install -r requirements.txt
```

### 3. Ollama

```bash
# Install
curl -fsSL https://ollama.com/install.sh | sh

# Pull model
ollama pull ibm/granite4:3b

# Start server
ollama serve
```

### 4. Start Services

```bash
# Option A: Use script
./scripts/start.sh

# Option B: Manual
source /opt/ros/humble/setup.bash

# Terminal 1
python3 src/ros2_nodes/hive_brain.py

# Terminal 2
python3 src/ros2_nodes/agent_node.py agent_1

# Terminal 3
python3 src/ros2_nodes/agent_node.py agent_2

# Terminal 4
python3 src/ros2_nodes/agent_node.py agent_3

# Terminal 5
uvicorn src.backend.server:app --reload
```

## Configuration

Edit `simulation/config/agents.yaml`:

```yaml
agents:
  - id: agent_1
    type: rover
    start: [0, 0]
  - id: agent_2
    type: rover
    start: [5, 0]

zones:
  warehouse_a: {x: 10, y: 5}
  red_zone: {x: 7, y: 3, no_go: true}

llm:
  provider: ollama
  model: ibm/granite4:3b
  base_url: http://localhost:11434
```

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Gazebo black screen | `export DISPLAY=:0` |
| ROS2 not found | `source /opt/ros/humble/setup.bash` |
| Agent not moving | `ros2 topic list \| grep hive` |
| Ollama timeout | `curl http://localhost:11434` |
| Port 8000 in use | `lsof -i :8000` then kill |
