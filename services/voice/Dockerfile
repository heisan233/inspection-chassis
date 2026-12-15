FROM ros:humble-ros-base
RUN apt-get update && apt-get install -y --no-install-recommends python3-pip mpv ros-humble-rmw-fastrtps-cpp \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir -r requirements.txt
COPY src/voice_tts_node.py .
ENV PYTHONUNBUFFERED=1
CMD ["python3", "voice_tts_node.py"]
