import rclpy
from rclpy.node import Node
from geometry_msgs.msg import PoseStamped, Twist
from std_msgs.msg import String
import json
import math


class AgentNode(Node):
    def __init__(self, agent_id: str):
        super().__init__(f"agent_{agent_id}")
        self.agent_id = agent_id
        self.position = [0.0, 0.0]
        self.goal = None
        self.path = []
        self.status = "idle"
        self.battery = 100.0

        self.state_pub = self.create_publisher(
            String, f"/hive/agent/{agent_id}/state", 10
        )
        self.cmd_vel_pub = self.create_publisher(
            Twist, f"/hive/agent/{agent_id}/cmd_vel", 10
        )
        self.waypoint_sub = self.create_subscription(
            String, f"/hive/agent/{agent_id}/waypoint", self.waypoint_cb, 10
        )
        self.status_sub = self.create_subscription(
            String, f"/hive/agent/{agent_id}/status", self.status_cb, 10
        )

        self.timer = self.create_timer(0.1, self.publish_state)
        self.get_logger().info(f"Agent {agent_id} ready")

    def waypoint_cb(self, msg: String):
        data = json.loads(msg.data)
        self.goal = data.get("goal")
        self.path = data.get("path", [])
        self.status = "moving"
        self.get_logger().info(f"New waypoint: {self.goal}")

    def status_cb(self, msg: String):
        self.status = msg.data

    def publish_state(self):
        state = {
            "agent_id": self.agent_id,
            "position": self.position,
            "goal": self.goal,
            "status": self.status,
            "battery": self.battery,
        }
        msg = String()
        msg.data = json.dumps(state)
        self.state_pub.publish(msg)

        if self.status == "moving" and self.goal:
            self.move_toward_goal()

    def move_toward_goal(self):
        dx = self.goal[0] - self.position[0]
        dy = self.goal[1] - self.position[1]
        dist = math.sqrt(dx**2 + dy**2)

        if dist < 0.3:
            self.status = "arrived"
            self.goal = None
            self.get_logger().info("Goal reached")
            return

        speed = 0.5
        twist = Twist()
        twist.linear.x = (dx / dist) * speed
        twist.linear.y = (dy / dist) * speed
        self.cmd_vel_pub.publish(twist)

        self.position[0] += twist.linear.x * 0.1
        self.position[1] += twist.linear.y * 0.1


def main(args=None):
    rclpy.init(args=args)
    import sys
    agent_id = sys.argv[1] if len(sys.argv) > 1 else "agent_1"
    node = AgentNode(agent_id)
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
