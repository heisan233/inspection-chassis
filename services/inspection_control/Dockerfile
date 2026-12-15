FROM python:3.11-slim-bookworm
WORKDIR /app
COPY services/inspection_control/requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY services/inspection_control/src/inspection_control ./inspection_control
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "-m", "inspection_control.server"]
