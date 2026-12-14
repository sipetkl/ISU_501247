#!/usr/bin/env python3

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
    SCAN_TIMEOUT = 1.5
    IMAGE_TIMEOUT = 0.75
    STOP_DISTANCE = 0.28
    UNKNOWN_OBSTACLE_STOP_DISTANCE = 0.80
    RELEASE_MARGIN = 0.04
    SLOW_DISTANCE = 1.0
    CORRIDOR_HALF_WIDTH = 0.14
    FRONT_HALF_ANGLE = math.radians(35)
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
        self.blocked = False

        sensor_qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Image, '/camera/image_raw', self.on_image, sensor_qos)
        self.create_subscription(LaserScan, '/scan', self.on_scan, sensor_qos)
        self.velocity = self.create_publisher(Twist, '/cmd_vel', 10)
        self.create_timer(0.1, self.control, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def on_image(self, message):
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
        if not message.ranges or message.angle_increment <= 0:
            return
        first = max(0, math.ceil(
            (-self.FRONT_HALF_ANGLE - message.angle_min) / message.angle_increment
        ))
        last = min(len(message.ranges) - 1, math.floor(
            (self.FRONT_HALF_ANGLE - message.angle_min) / message.angle_increment
        ))
        if first > last:
            return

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
        command = Twist()
        now = monotonic()
        if self.scan_time is None or now - self.scan_time > self.SCAN_TIMEOUT:
            state = 'WAITING_FOR_SCAN'
        else:
            bearing = self.bearing_error
            if self.image_time is None or now - self.image_time > self.IMAGE_TIMEOUT:
                bearing = None
            state = self.choose_command(command, bearing)

        if state != self.state:
            details = ''
            if state in ('ARRIVED', 'BLOCKED'):
                details = f' ({self.front_distance:.3f} m from LiDAR)'
            self.get_logger().info(f'{state}{details}')
            self.state = state
        self.velocity.publish(command)

    def choose_command(self, command, bearing):
        centered = bearing is not None and abs(bearing) <= self.ALIGNMENT_TOLERANCE
        stop_distance = self.STOP_DISTANCE if centered else self.UNKNOWN_OBSTACLE_STOP_DISTANCE
        release_margin = self.RELEASE_MARGIN if self.blocked else 0.0
        self.blocked = self.front_distance <= stop_distance + release_margin
        if self.blocked:
            return 'ARRIVED' if centered else 'BLOCKED'

        speed_scale = min(
            1.0, (self.front_distance - stop_distance) / (self.SLOW_DISTANCE - stop_distance)
        )
        if bearing is None:
            command.linear.x = 0.08 * speed_scale
            return 'SEEK'
        if not centered:
            command.angular.z = max(-0.7, min(0.7, 1.5 * bearing)) * speed_scale
            return 'ALIGN'

        command.linear.x = max(0.035, self.MAX_LINEAR_SPEED * speed_scale)
        command.angular.z = 1.3 * bearing * speed_scale
        return 'APPROACH'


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
