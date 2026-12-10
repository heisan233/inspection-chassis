from __future__ import annotations

import argparse
import json

import cv2

from .config import load_pipeline_config
from .pipeline import MeterReadingPipeline
from .utils import save_results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the three-stage meter reading pipeline.")
    parser.add_argument("image", help="Input image path")
    parser.add_argument("--config", default="config/app.yaml", help="Pipeline config path")
    args = parser.parse_args()

    config = load_pipeline_config(args.config)
    pipeline = MeterReadingPipeline.from_config(config)
    image = cv2.imread(args.image)
    if image is None:
        raise FileNotFoundError(f"Cannot read image: {args.image}")
    result = pipeline.predict(image)
    save_results(config, image, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
