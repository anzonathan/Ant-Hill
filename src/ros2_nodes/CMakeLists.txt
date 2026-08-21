cmake_minimum_required(VERSION 3.8)
project(hive_mind)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(rclpy REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(std_msgs REQUIRED)

install(PROGRAMS
  src/ros2_nodes/agent_node.py
  src/ros2_nodes/hive_brain.py
  DESTINATION lib/${PROJECT_NAME}
)

install(DIRECTORY
  simulation/gazebo/warehouse_world/
  DESTINATION share/${PROJECT_NAME}/worlds
)

install(DIRECTORY
  simulation/launch/
  DESTINATION share/${PROJECT_NAME}/launch
)

install(DIRECTORY
  simulation/config/
  DESTINATION share/${PROJECT_NAME}/config
)

ament_package()
