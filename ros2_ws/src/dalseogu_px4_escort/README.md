# Dalseogu PX4 Escort

Subscribes to Android/FastAPI UAV escort requests on `/uav/escort/request` and
commands PX4 SITL over MAVLink.

Default flow:

```text
Android POST /escort/request
  -> FastAPI publishes std_msgs/String JSON on /uav/escort/request
  -> dalseogu_px4_escort sends MAVLink arm/takeoff/reposition commands
  -> dalseogu_px4_escort posts PX4 GPS state to FastAPI /robots/UAV_01/state
  -> Android polls /robots and displays the UAV marker
```

Run:

```bash
cd ~/Desktop/dalseogu/ros2_ws
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run dalseogu_px4_escort px4_escort
```

Test publish:

```bash
ros2 topic pub --once /uav/escort/request std_msgs/msg/String \
  "{data: '{\"requestId\":\"manual_test\",\"userId\":\"user_manual\",\"latitude\":36.1469072,\"longitude\":128.3907275,\"altitudeMeters\":15.0}'}"
```

Parameters:

- `escort_topic`: default `/uav/escort/request`
- `mavlink_url`: default `udpin:127.0.0.1:14540`
- `fastapi_url`: default `http://127.0.0.1:8000`
- `robot_id`: default `UAV_01`
- `default_altitude_m`: default `15.0`
- `connection_timeout_sec`: default `15.0`
- `command_timeout_sec`: default `10.0`
- `offboard_duration_sec`: default `180.0`
- `offboard_rate_hz`: default `5.0`
- `takeoff_first`: default `true`
- `state_update_interval_sec`: default `1.0`
- `state_update_timeout_sec`: default `1.0`
