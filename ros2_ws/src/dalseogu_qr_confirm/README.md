# Dalseogu QR Confirm

Detects UAV escort confirmation QR payloads and notifies FastAPI.

QR payload:

```json
{"type":"UAV_ESCORT_CONFIRM","requestId":"escort_xxx","userId":"user_xxx"}
```

Flow:

```text
Android QR screen or Gazebo QR panel
  -> QR detector node
  -> POST /escort/{requestId}/confirm
  -> FastAPI WebSocket: escort_confirmed
  -> Android shows "user confirmed" action
```

Generate a QR image:

```bash
ros2 run dalseogu_qr_confirm make_qr \
  --request-id escort_demo_001 \
  --user-id user_demo_001 \
  --output /tmp/escort_demo_qr.png
```

Detect from a static image:

```bash
ros2 run dalseogu_qr_confirm qr_confirm --ros-args \
  -p image_path:=/tmp/escort_demo_qr.png \
  -p expected_request_id:=escort_demo_001 \
  -p expected_user_id:=user_demo_001
```

Detect from a camera topic:

```bash
ros2 run dalseogu_qr_confirm qr_confirm --ros-args \
  -p camera_topic:=/camera/image_raw
```

## PX4/Gazebo iris front-camera demo

This package also provides a workspace-local Gazebo model override named
`iris_depth_camera`. PX4 still uses the existing `gazebo-classic_iris_depth_camera`
airframe, but Gazebo loads this package's model first when `GAZEBO_MODEL_PATH`
puts this package before the PX4 model directory.

Run PX4 SITL + Gazebo Classic with a front ROS2 camera mounted to the iris:

```bash
cd ~/PX4-Autopilot
source /opt/ros/humble/setup.bash
export ROS_VERSION=2
export GAZEBO_MODEL_PATH=~/Desktop/dalseogu/ros2_ws/src/dalseogu_qr_confirm/models:~/PX4-Autopilot/Tools/simulation/gazebo-classic/sitl_gazebo-classic/models
export PX4_HOME_LAT=36.148684
export PX4_HOME_LON=128.393922
make px4_sitl gazebo-classic_iris_depth_camera
```

The mounted camera publishes:

```text
/uav/front_camera/front_camera/image_raw
/uav/front_camera/front_camera/camera_info
```

View it in rqt:

```bash
source /opt/ros/humble/setup.bash
rqt_image_view /uav/front_camera/front_camera/image_raw
```

Spawn the QR panel in front of the drone:

```bash
source /opt/ros/humble/setup.bash
ros2 run gazebo_ros spawn_entity.py \
  -entity escort_qr_panel_drone_view \
  -file ~/Desktop/dalseogu/ros2_ws/src/dalseogu_qr_confirm/models/escort_qr_panel/model.sdf \
  -x 5.0 -y 0.98 -z -0.10 -Y 0.0
```

Detect the QR from the drone-mounted camera:

```bash
source /opt/ros/humble/setup.bash
source ~/Desktop/dalseogu/ros2_ws/install/setup.bash
ros2 run dalseogu_qr_confirm qr_confirm --ros-args \
  -p camera_topic:=/uav/front_camera/front_camera/image_raw \
  -p expected_request_id:=escort_47d686ca-b499-4402-ae78-cd91265a64c1 \
  -p expected_user_id:=user_e8601a83-c3ce-4267-94a8-866466fafa37 \
  -p debug_image_path:=/tmp/uav_front_camera_qr_detected.png
```

Parameters:

- `image_path`: static QR image path. If empty, subscribes to `camera_topic`.
- `camera_topic`: default `/camera/image_raw`
- `fastapi_url`: default `http://127.0.0.1:8000`
- `robot_id`: default `UAV_01`
- `expected_request_id`: optional request filter
- `expected_user_id`: optional user filter
- `once`: default `true`
- `confirm_cooldown_sec`: default `5.0`
- `debug_image_path`: optional path to save detected QR bounding box image
