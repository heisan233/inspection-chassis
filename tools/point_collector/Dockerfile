FROM ros:humble-ros-base
RUN apt-get update && apt-get install -y --no-install-recommends python3-pip ros-humble-rmw-fastrtps-cpp ros-humble-tf2-ros-py \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir -r requirements.txt
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY point.py .
