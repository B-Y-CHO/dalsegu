# Dalseogu ROS 2 Event Bridge

Subscribes to JSON messages on `/robot/events` (`std_msgs/msg/String`) and
forwards each JSON object to FastAPI `POST /events`.

## Build and run

```bash
cd ~/Desktop/dalseogu/ros2_ws
source /opt/ros/humble/setup.bash
PYTHONNOUSERSITE=1 colcon build
source install/setup.bash
ros2 run dalseogu_event_bridge event_bridge
```

`PYTHONNOUSERSITE=1` makes Humble use Ubuntu's compatible setuptools 59.6
instead of a user-installed setuptools 80.x, whose removed `--editable` and
`--uninstall` options break repeated ament Python builds on this machine.

Override parameters when needed:

```bash
ros2 run dalseogu_event_bridge event_bridge --ros-args \
  -p server_url:=http://192.168.0.66:8000 \
  -p event_topic:=/robot/events \
  -p request_timeout_sec:=5.0
```

The server runs on the same Ubuntu PC as the bridge, so the default loopback
URL is preferred. The Android device can continue using the PC Wi-Fi URL.

## Publish test events

Run each command in a terminal where both setup files have been sourced.

```bash
ros2 topic pub --once /robot/events std_msgs/msg/String \
  "data: '{\"id\":\"lamp_fault_ugv_001\",\"type\":\"LAMP_FAULT\",\"latitude\":35.82912,\"longitude\":128.53244,\"radiusMeters\":40,\"message\":\"UGV detected a faulty streetlight zone.\",\"source\":\"UGV_01\",\"severity\":\"MEDIUM\"}'"

ros2 topic pub --once /robot/events std_msgs/msg/String \
  "data: '{\"id\":\"danger_ugv_001\",\"type\":\"DANGER_EVENT\",\"latitude\":35.82960,\"longitude\":128.53320,\"radiusMeters\":60,\"message\":\"Danger event detected. Rerouting is recommended.\",\"source\":\"UGV_01\",\"severity\":\"HIGH\"}'"
```

A Gazebo sensor or detector node only needs to publish the same JSON contract
as `std_msgs/msg/String` on the configured topic. No Android or FastAPI changes
are required.
