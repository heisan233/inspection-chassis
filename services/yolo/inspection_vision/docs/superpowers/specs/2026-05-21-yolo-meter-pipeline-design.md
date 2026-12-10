# YOLO Meter Pipeline Design

## Goal

Build a Python pipeline that chains three Ultralytics YOLO `.pt` models to detect meter frames, detect screens inside each frame, detect characters inside each screen, and return ordered meter readings.

## Architecture

The pipeline keeps each detection level in its parent coordinate space for cropping, then maps child detections back to image coordinates for output. Model outputs are filtered per class using `classes_*.json`, where the array index is the YOLO class id and each item provides `code` and `score`.

All ordered outputs use row-major order: group boxes into rows by y position, then sort each row by x position. Final value keys use `meter-screen-value`, for example `1-1-1`.

## Components

- `src/inspection_vision/config.py`: load model paths and class metadata.
- `src/inspection_vision/postprocess.py`: filter detections, row-major sort boxes, group character detections into values.
- `src/inspection_vision/pipeline.py`: run model 1, crop frames; run model 2, crop screens; run model 3, assemble readings.
- `src/inspection_vision/cli.py`: command-line interface that reads an image and emits JSON.

## Output

The top-level JSON contains a flat `values` dictionary and nested `meters` detail. Each nested box is expressed in original image coordinates.
