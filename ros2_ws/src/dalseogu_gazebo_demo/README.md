# Dalseogu Gazebo Event Demo

This package launches Gazebo Classic with a self-contained ground plane, a
simple mobile UGV, a visible danger-zone marker, a faulty-streetlight photo
billboard, a front RGB camera, and a detector that publishes FastAPI-compatible
JSON to `/robot/events`.

Gazebo `(x, y)` is local simulation geometry. It is never converted into GPS.
Entering the local zone publishes the separately configured event coordinates,
which default to latitude `36.136694`, longitude `128.401667`.

```bash
cd ~/Desktop/dalseogu/ros2_ws
source /opt/ros/humble/setup.bash
PYTHONNOUSERSITE=1 colcon build
source install/setup.bash
ros2 launch dalseogu_gazebo_demo gazebo_event_demo.launch.py
```

Generate a danger event instead of a lamp fault:

```bash
ros2 launch dalseogu_gazebo_demo gazebo_event_demo.launch.py \
  event_type:=DANGER_EVENT
```

The default `auto_drive:=true` drives the UGV from `(0, 0)` to the visible
zone at `(3, 0)`. For manual control, launch with `auto_drive:=false`, then:

```bash
ros2 topic pub /cmd_vel geometry_msgs/msg/Twist \
  "{linear: {x: 0.5}, angular: {z: 0.0}}" -r 10
```

Useful launch arguments include `event_topic`, `cmd_vel_topic`, `hazard_x`,
`hazard_y`, `hazard_radius`, `latitude`, `longitude`, `event_radius_meters`,
`event_type`, `cooldown_sec`, `publish_once`, `auto_drive`, and `linear_speed`.
The red marker has the default visual radius of 0.75 m; its position follows
`hazard_x` and `hazard_y` when overridden.

The generated camera topics are under `/camera/front`, including:

```bash
ros2 topic echo /camera/front/camera_info --once
ros2 run rqt_image_view rqt_image_view /camera/front/image_raw
```

The billboard defaults to `(5, 0)` and can be moved with `billboard_x` and
`billboard_y`. It is a first-stage YOLO input fixture, not a 3D streetlight.
