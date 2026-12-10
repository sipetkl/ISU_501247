#!/usr/bin/env python3
"""Find the orange cone with the camera and stop using the LiDAR."""

import math
from time import monotonic

import cv2
from cv_bridge import CvBridge, CvBridgeError
from geometry_msgs.msg import Twist
import rclpy
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image, LaserScan


class ConeController(Node):
    """Publish velocity commands while both sensor streams are fresh."""

    SENSOR_TIMEOUT = 0.75
    STOP_DISTANCE = 0.28
    CORRIDOR_HALF_WIDTH = 0.11
    FRONT_HALF_ANGLE = math.radians(30)
    ALIGNMENT_TOLERANCE = 0.12
    MAX_LINEAR_SPEED = 0.22

    def __init__(self):
        super().__init__('cone_controller')
        self.bridge = CvBridge()
        self.image_time = None
        self.scan_time = None
        self.bearing_error = None
        self.front_distance = math.inf
        self.state = ''
        self.arrived = False

        # Keep the latest sensor message when callbacks cannot keep up.
        sensor_qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Image, '/camera/image_raw', self.on_image, sensor_qos)
        self.create_subscription(LaserScan, '/scan', self.on_scan, sensor_qos)
        self.velocity = self.create_publisher(Twist, '/cmd_vel', 10)
        self.create_timer(0.1, self.control, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def on_image(self, message):
        """Measure where the largest orange region lies in the image."""
        try:
            image = self.bridge.imgmsg_to_cv2(message, desired_encoding='bgr8')
            small = cv2.resize(image, (256, 240), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, (3, 135, 70), (27, 255, 255))
            count, _, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=8)
        except (CvBridgeError, cv2.error) as error:
            self.get_logger().warning(f'Invalid camera frame: {error}', throttle_duration_sec=2.0)
            return

        self.bearing_error = None
        if count > 1:
            largest = 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
            if stats[largest, cv2.CC_STAT_AREA] >= 25:
                center = (small.shape[1] - 1) / 2.0
                self.bearing_error = (center - centers[largest, 0]) / center
        self.image_time = monotonic()

    def on_scan(self, message):
        """Find the closest forward projection within the robot's path."""
        if not message.ranges or message.angle_increment <= 0:
            return
        first = max(0, math.ceil(
            (-self.FRONT_HALF_ANGLE - message.angle_min) / message.angle_increment
        ))
        last = min(len(message.ranges) - 1, math.floor(
            (self.FRONT_HALF_ANGLE - message.angle_min) / message.angle_increment
        ))
        self.front_distance = math.inf
        for index in range(first, last + 1):
            distance = message.ranges[index]
            if distance == -math.inf:
                distance = message.range_min
            if not message.range_min <= distance <= message.range_max:
                continue
            angle = message.angle_min + index * message.angle_increment
            if abs(distance * math.sin(angle)) <= self.CORRIDOR_HALF_WIDTH:
                self.front_distance = min(self.front_distance, distance * math.cos(angle))
        self.scan_time = monotonic()

    def control(self):
        """Search, align, approach and hold a permanent stop on arrival."""
        command = Twist()
        now = monotonic()
        if self.arrived:
            state = 'ARRIVED'
        elif any(
            timestamp is None or now - timestamp > self.SENSOR_TIMEOUT
            for timestamp in (self.image_time, self.scan_time)
        ):
            state = 'WAITING_FOR_SENSORS'
        elif self.bearing_error is None:
            state = 'SEARCH'
            command.angular.z = 0.42
        elif abs(self.bearing_error) > self.ALIGNMENT_TOLERANCE:
            state = 'ALIGN'
            command.angular.z = max(-0.7, min(0.7, 1.5 * self.bearing_error))
        elif self.front_distance <= self.STOP_DISTANCE:
            state = 'ARRIVED'
            self.arrived = True
        else:
            state = 'APPROACH'
            command.angular.z = 1.3 * self.bearing_error
            command.linear.x = min(
                self.MAX_LINEAR_SPEED, max(0.035, (self.front_distance - self.STOP_DISTANCE) * 0.9)
            )

        if state != self.state:
            details = f' ({self.front_distance:.3f} m from LiDAR)' if state == 'ARRIVED' else ''
            self.get_logger().info(f'{state}{details}')
            self.state = state
        self.velocity.publish(command)


def main():
    rclpy.init()
    node = ConeController()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if rclpy.ok():
            node.velocity.publish(Twist())
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
