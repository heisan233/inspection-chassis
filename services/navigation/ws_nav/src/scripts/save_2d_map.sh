ros2 run nav2_map_server map_saver_cli \
    -f ./nav2_map \
    --free 0.25 \
    --occ 0.65 \
    --fmt pgm
