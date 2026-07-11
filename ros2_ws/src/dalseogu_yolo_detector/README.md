# Dalseogu YOLO Detector

ROS2 camera image detector for the Gazebo UGV demo.

It subscribes to `/camera/front/image_raw`, runs a YOLO `.pt` model, and
publishes Dalseogu event JSON to `/robot/events` when the target class is
confirmed.

Detected model classes in the current model:

- `broken_streetlight`
- `working_streetlight`

Default target class:

- `broken_streetlight`

## Build

```bash
cd ~/Desktop/dalseogu/ros2_ws
source /opt/ros/humble/setup.bash
PYTHONNOUSERSITE=1 colcon build
source install/setup.bash
```

## Run Gazebo + YOLO detector

This does not start FastAPI and does not start the bridge.

```bash
ros2 launch dalseogu_yolo_detector yolo_gazebo_event_demo.launch.py
```

## Run bridge in another terminal

Keep the existing FastAPI server running separately, then run:

```bash
cd ~/Desktop/dalseogu/ros2_ws
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run dalseogu_event_bridge event_bridge
```

## Useful parameters

```bash
ros2 launch dalseogu_yolo_detector yolo_gazebo_event_demo.launch.py \
  model_path:=/home/cho/Desktop/dalseogu/models/streetlight_best.pt \
  target_classes:=broken_streetlight \
  confidence_threshold:=0.35 \
  confirm_frames:=2 \
  event_type:=LAMP_FAULT
```

For a high-severity danger event:

```bash
ros2 launch dalseogu_yolo_detector yolo_gazebo_event_demo.launch.py \
  event_type:=DANGER_EVENT \
  severity:=HIGH
```
