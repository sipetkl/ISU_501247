import rclpy
from rclpy.node import Node
from geometry_msgs.msg import Twist
from std_msgs.msg import Float64MultiArray


class DiffDriveController(Node):
    def __init__(self):
        super().__init__('diff_drive_node')

        self.wheel_radius = 0.08
        self.wheel_separation = 0.20

        self.subscription = self.create_subscription(
            Twist,
            '/cmd_vel',
            self.cmd_vel_callback,
            10
        )

        self.publisher = self.create_publisher(
            Float64MultiArray,
            '/velocity_controller/commands',
            10
        )

        self.get_logger().info('Diff drive controller node started')

    def cmd_vel_callback(self, msg: Twist):
        v = msg.linear.x
        w = msg.angular.z

        w_left = (v - w * self.wheel_separation / 2.0) / self.wheel_radius
        w_right = (v + w * self.wheel_separation / 2.0) / self.wheel_radius

        cmd_msg = Float64MultiArray()
        cmd_msg.data = [float(w_left), float(w_right)]
        self.publisher.publish(cmd_msg)


def main(args=None):
    rclpy.init(args=args)
    node = DiffDriveController()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
