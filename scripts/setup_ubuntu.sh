#!/bin/bash
# Ubuntu setup - native ROS2 + Gazebo
set -e

echo "=== Hive Mind Ubuntu Setup ==="

# Check ROS2
if ! command -v ros2 &> /dev/null; then
    echo "Installing ROS2 Humble..."
    sudo apt update
    sudo apt install -y software-properties-common
    sudo add-apt-repository universe
    sudo curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key -o /usr/share/keyrings/ros-archive-keyring.gpg
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] http://packages.ros.org/ros2/ubuntu $(. /etc/os-release && echo $UBUNTU_CODENAME) main" | sudo tee /etc/apt/sources.list.d/ros2.list
    sudo apt update
    sudo apt install -y ros-humble-desktop
fi

# Check Gazebo
if ! command -v gazebo &> /dev/null; then
    echo "Installing Gazebo..."
    sudo apt install -y ros-humble-gazebo-ros-pkgs
fi

# Python deps
echo "Installing Python deps..."
pip install -r requirements.txt

# Setup env
echo "source /opt/ros/humble/setup.bash" >> ~/.bashrc
source /opt/ros/humble/setup.bash

echo "=== Done ==="
echo "Run: ./scripts/start.sh"
