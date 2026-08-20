import rclpy
from rclpy.node import Node
from std_msgs.msg import String
import json
import math
import networkx as nx


class HiveBrain(Node):
    def __init__(self):
        super().__init__("hive_brain")
        self.agents = {}
        self.zones = {
            "warehouse_a": {"x": 10, "y": 5},
            "warehouse_b": {"x": 15, "y": 8},
            "red_zone": {"x": 7, "y": 3, "no_go": True},
            "charging": {"x": 0, "y": 10},
        }
        self.obstacles = [
            {"from": [3, 0], "to": [3, 8]},
        ]
        self.task_queue = []
        self.graph = self.build_nav_graph()

        self.state_sub = self.create_subscription(
            String, "/hive/agent/+/state", self.agent_state_cb, 10
        )
        self.command_sub = self.create_subscription(
            String, "/hive/command", self.command_cb, 10
        )
        self.state_pub = self.create_publisher(String, "/hive/world_state", 10)
        self.timer = self.create_timer(0.5, self.broadcast_state)
        self.get_logger().info("Hive Brain online")

    def build_nav_graph(self):
        G = nx.grid_2d_graph(20, 20)
        for obs in self.obstacles:
            x1, y1 = obs["from"]
            x2, y2 = obs["to"]
            for x in range(x1, x2 + 1):
                for y in range(y1, y2 + 1):
                    if (x, y) in G:
                        G.remove_node((x, y))
        return G

    def agent_state_cb(self, msg: String):
        data = json.loads(msg.data)
        aid = data["agent_id"]
        self.agents[aid] = data

    def command_cb(self, msg: String):
        data = json.loads(msg.data)
        cmd_type = data.get("type")

        if cmd_type == "assign_task":
            agent_id = data["agent_id"]
            goal_name = data["goal"]
            self.assign_task(agent_id, goal_name)
        elif cmd_type == "reassign":
            self.reassign_all()

    def assign_task(self, agent_id: str, goal_name: str):
        if agent_id not in self.agents:
            self.get_logger().warn(f"Unknown agent: {agent_id}")
            return

        zone = self.zones.get(goal_name)
        if not zone:
            self.get_logger().warn(f"Unknown zone: {goal_name}")
            return

        agent = self.agents[agent_id]
        start = tuple(int(v) for v in agent["position"][:2])
        goal = (int(zone["x"]), int(zone["y"]))

        try:
            path = nx.astar_path(self.graph, start, goal)
            path_list = [list(p) for p in path]

            waypoint = {
                "goal": [zone["x"], zone["y"]],
                "path": path_list,
                "task_id": f"{agent_id}_{goal_name}",
            }
            pub = self.create_publisher(String, f"/hive/agent/{agent_id}/waypoint", 10)
            msg = String()
            msg.data = json.dumps(waypoint)
            pub.publish(msg)
            self.get_logger().info(f"Assigned {agent_id} -> {goal_name}")
        except nx.NetworkXNoPath:
            self.get_logger().warn(f"No path: {agent_id} -> {goal_name}")

    def reassign_all(self):
        idle = [
            aid for aid, s in self.agents.items() if s["status"] == "idle"
        ]
        targets = ["warehouse_a", "warehouse_b"]
        for i, aid in enumerate(idle):
            target = targets[i % len(targets)]
            self.assign_task(aid, target)

    def broadcast_state(self):
        state = {"agents": self.agents, "zones": self.zones}
        msg = String()
        msg.data = json.dumps(state)
        self.state_pub.publish(msg)


def main(args=None):
    rclpy.init(args=args)
    node = HiveBrain()
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
