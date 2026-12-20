# Simulated flight: PX4 + Gazebo

Goal: fly our exported mission in the PX4 simulator (the same autopilot code
a real drone runs) and record it for the demo video.

## Setup on Windows (WSL2)

1. In PowerShell **as administrator**: `wsl --install -d Ubuntu-22.04`, then restart.
2. So QGroundControl on Windows can see the simulator, create
   `C:\Users\<you>\.wslconfig` containing:
   ```
   [wsl2]
   networkingMode=mirrored
   ```
   then run `wsl --shutdown` and reopen Ubuntu.
3. In Ubuntu:
   ```bash
   git clone https://github.com/PX4/PX4-Autopilot.git --recursive
   cd PX4-Autopilot
   bash ./Tools/setup/ubuntu.sh       # takes a while; restart WSL afterwards
   ```
4. Install **QGroundControl** on Windows: https://qgroundcontrol.com

Check the PX4 docs if a step has changed:
https://docs.px4.io/main/en/dev_setup/dev_env_windows_wsl.html

## Fly a mission

1. Start the sim at our area's take-off point (use `home` from `config/areas.yaml`
   and the ground height from `home.alt_amsl_m` in the waypoint `.json`):
   ```bash
   cd PX4-Autopilot
   PX4_HOME_LAT=40.3105 PX4_HOME_LON=-105.644 PX4_HOME_ALT=2900 make px4_sitl gz_x500
   ```
2. Open QGroundControl on Windows. It should connect by itself.
3. **Plan** tab → **File / Open** → pick `data\processed\demo\lawnmower_drone1.plan`
   → **Upload**.
4. **Fly** tab → slide to start the mission.

## To do (sim owner)

- [ ] Get the steps above working and fix anything that's out of date.
- [ ] Optional: a `pymavlink`/MAVSDK script that uploads the `.waypoints` file
      and starts the mission without clicking, for repeatable recordings.
- [ ] Log the flown track so the viewer can replay it.
