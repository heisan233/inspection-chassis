FROM ros:humble-ros-base
RUN apt-get update && apt-get install -y --no-install-recommends python3-pip ros-humble-nav2-msgs ros-humble-rmw-fastrtps-cpp \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY apps/inspection_manager/requirements.txt .
RUN python3 -m pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY services/navigation/scripts/functions/record_waypoint.py ./services/navigation/scripts/functions/record_waypoint.py
COPY apps/inspection_manager/src/inspection_manager ./inspection_manager
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python3", "-m", "inspection_manager.main"]
