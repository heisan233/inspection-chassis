#!/usr/bin/env python3

import argparse
import pathlib
import sys
from typing import Dict, List, Sequence, Tuple

import numpy as np


PCD_TYPE_MAP = {
    ("F", 4): np.float32,
    ("F", 8): np.float64,
    ("I", 1): np.int8,
    ("I", 2): np.int16,
    ("I", 4): np.int32,
    ("I", 8): np.int64,
    ("U", 1): np.uint8,
    ("U", 2): np.uint16,
    ("U", 4): np.uint32,
    ("U", 8): np.uint64,
}

PLY_TYPE_MAP = {
    "char": "i1",
    "uchar": "u1",
    "int8": "i1",
    "uint8": "u1",
    "short": "i2",
    "ushort": "u2",
    "int16": "i2",
    "uint16": "u2",
    "int": "i4",
    "uint": "u4",
    "int32": "i4",
    "uint32": "u4",
    "float": "f4",
    "float32": "f4",
    "double": "f8",
    "float64": "f8",
}


def _parse_pcd_header(path: pathlib.Path) -> Tuple[Dict[str, str], int]:
    header = {}
    with path.open("rb") as stream:
        while True:
            line = stream.readline()
            if not line:
                raise ValueError(f"Incomplete PCD header: {path}")
            text = line.decode("ascii", errors="strict").strip()
            if not text or text.startswith("#"):
                continue
            key, *values = text.split()
            header[key.upper()] = " ".join(values)
            if key.upper() == "DATA":
                return header, stream.tell()


def _load_pcd_xyz(path: pathlib.Path) -> np.ndarray:
    header, data_offset = _parse_pcd_header(path)
    fields = header["FIELDS"].split()
    sizes = [int(v) for v in header["SIZE"].split()]
    types = header["TYPE"].split()
    counts = [int(v) for v in header.get("COUNT", " ".join(["1"] * len(fields))).split()]
    points = int(header.get("POINTS", header["WIDTH"]))
    data_kind = header["DATA"].strip().lower()

    dtype_fields = []
    expanded_xyz = []
    for field, size, type_code, count in zip(fields, sizes, types, counts):
        base_dtype = PCD_TYPE_MAP.get((type_code, size))
        if base_dtype is None:
            raise ValueError(f"Unsupported PCD field type {type_code}{size} in {path}")
        if count == 1:
            dtype_fields.append((field, base_dtype))
            if field in {"x", "y", "z"}:
                expanded_xyz.append(field)
        else:
            dtype_fields.append((field, base_dtype, (count,)))

    if not {"x", "y", "z"}.issubset(fields):
        raise ValueError(f"PCD file must contain x/y/z fields: {path}")

    if data_kind == "binary":
        with path.open("rb") as stream:
            stream.seek(data_offset)
            cloud = np.fromfile(stream, dtype=np.dtype(dtype_fields), count=points)
    elif data_kind == "ascii":
        cloud = np.genfromtxt(path, skip_header=len(header) + 1, dtype=np.float64)
        if cloud.ndim == 1:
            cloud = cloud.reshape(1, -1)
        field_index = {field: idx for idx, field in enumerate(fields)}
        return cloud[:, [field_index["x"], field_index["y"], field_index["z"]]].astype(np.float32)
    else:
        raise ValueError(f"Unsupported PCD DATA mode '{data_kind}' in {path}")

    return np.column_stack((cloud["x"], cloud["y"], cloud["z"])).astype(np.float32)


def _load_ply_xyz(path: pathlib.Path) -> np.ndarray:
    with path.open("rb") as stream:
        first = stream.readline().decode("ascii", errors="strict").strip()
        if first != "ply":
            raise ValueError(f"Invalid PLY file: {path}")

        fmt = None
        vertex_count = None
        props: List[Tuple[str, str]] = []
        current_element = None

        while True:
            line = stream.readline()
            if not line:
                raise ValueError(f"Incomplete PLY header: {path}")
            text = line.decode("ascii", errors="strict").strip()
            if text == "end_header":
                break
            if not text:
                continue
            parts = text.split()
            if parts[0] == "format":
                fmt = parts[1]
            elif parts[0] == "element":
                current_element = parts[1]
                if current_element == "vertex":
                    vertex_count = int(parts[2])
            elif parts[0] == "property" and current_element == "vertex":
                if parts[1] == "list":
                    raise ValueError(f"PLY list properties are not supported for vertices: {path}")
                props.append((parts[2], parts[1]))

        if fmt is None or vertex_count is None:
            raise ValueError(f"Missing PLY format or vertex count: {path}")
        if not {"x", "y", "z"}.issubset({name for name, _ in props}):
            raise ValueError(f"PLY file must contain x/y/z vertex properties: {path}")

        if fmt == "ascii":
            rows = []
            for _ in range(vertex_count):
                row = stream.readline().decode("ascii", errors="strict").strip().split()
                rows.append(row)
            data = np.asarray(rows, dtype=np.float64)
            prop_index = {name: idx for idx, (name, _) in enumerate(props)}
            return data[:, [prop_index["x"], prop_index["y"], prop_index["z"]]].astype(np.float32)

        if fmt != "binary_little_endian":
            raise ValueError(f"Unsupported PLY format '{fmt}' in {path}")

        dtype = np.dtype([(name, "<" + PLY_TYPE_MAP[prop_type]) for name, prop_type in props])
        vertices = np.fromfile(stream, dtype=dtype, count=vertex_count)
        return np.column_stack((vertices["x"], vertices["y"], vertices["z"])).astype(np.float32)


def load_point_cloud_xyz(path: pathlib.Path) -> np.ndarray:
    path = pathlib.Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pcd":
        return _load_pcd_xyz(path)
    if suffix == ".ply":
        return _load_ply_xyz(path)
    raise ValueError(f"Unsupported point-cloud format '{suffix}'. Use .pcd or .ply")


def _inflate_cells(occupied: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return occupied
    result = occupied.copy()
    occupied_indices = np.argwhere(occupied)
    for y, x in occupied_indices:
        y_min = max(0, y - radius)
        y_max = min(occupied.shape[0], y + radius + 1)
        x_min = max(0, x - radius)
        x_max = min(occupied.shape[1], x + radius + 1)
        result[y_min:y_max, x_min:x_max] = True
    return result


def build_occupancy_image(
    points_xyz: np.ndarray,
    resolution: float,
    z_min: float,
    z_max: float,
    padding: float,
    occupied_radius: int,
) -> Tuple[np.ndarray, Dict[str, Sequence[float]]]:
    if resolution <= 0:
        raise ValueError("resolution must be > 0")
    if z_min > z_max:
        raise ValueError("z_min must be <= z_max")

    filtered = points_xyz[(points_xyz[:, 2] >= z_min) & (points_xyz[:, 2] <= z_max)]
    if filtered.size == 0:
        raise ValueError("No points remain after z filtering")

    min_x = float(filtered[:, 0].min() - padding)
    max_x = float(filtered[:, 0].max() + padding)
    min_y = float(filtered[:, 1].min() - padding)
    max_y = float(filtered[:, 1].max() + padding)

    width = max(1, int(np.ceil((max_x - min_x) / resolution)) + 1)
    height = max(1, int(np.ceil((max_y - min_y) / resolution)) + 1)

    grid_x = np.floor((filtered[:, 0] - min_x) / resolution).astype(np.int32)
    grid_y = np.floor((filtered[:, 1] - min_y) / resolution).astype(np.int32)
    grid_x = np.clip(grid_x, 0, width - 1)
    grid_y = np.clip(grid_y, 0, height - 1)

    occupied = np.zeros((height, width), dtype=bool)
    occupied[grid_y, grid_x] = True
    occupied = _inflate_cells(occupied, occupied_radius)

    image = np.full((height, width), 254, dtype=np.uint8)
    image[occupied] = 0
    image = np.flipud(image)

    metadata = {
        "resolution": resolution,
        "origin": [min_x, min_y, 0.0],
        "negate": 0,
        "occupied_thresh": 0.65,
        "free_thresh": 0.196,
    }
    return image, metadata


def write_nav2_map(output_prefix: pathlib.Path, image: np.ndarray, metadata: Dict[str, Sequence[float]]) -> None:
    output_prefix = pathlib.Path(output_prefix)
    pgm_path = output_prefix.with_suffix(".pgm")
    yaml_path = output_prefix.with_suffix(".yaml")

    with pgm_path.open("wb") as stream:
        stream.write(f"P5\n# Generated by pointcloud_to_nav2_map.py\n{image.shape[1]} {image.shape[0]}\n255\n".encode("ascii"))
        stream.write(image.tobytes(order="C"))

    yaml_text = "\n".join([
        f"image: {pgm_path.name}",
        "mode: trinary",
        f"resolution: {metadata['resolution']}",
        f"origin: [{metadata['origin'][0]}, {metadata['origin'][1]}, {metadata['origin'][2]}]",
        f"negate: {metadata['negate']}",
        f"occupied_thresh: {metadata['occupied_thresh']}",
        f"free_thresh: {metadata['free_thresh']}",
        "",
    ])
    yaml_path.write_text(yaml_text, encoding="utf-8")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Project a PCD/PLY point cloud into a Nav2-compatible 2D occupancy map.")
    parser.add_argument("--input", required=True, help="Input point-cloud file (.pcd or .ply)")
    parser.add_argument("--output", required=True, help="Output prefix without extension")
    parser.add_argument("--resolution", type=float, default=0.05, help="Map resolution in meters per pixel")
    parser.add_argument("--z-min", type=float, default=0.0, help="Minimum z value to keep")
    parser.add_argument("--z-max", type=float, default=1.2, help="Maximum z value to keep")
    parser.add_argument("--padding", type=float, default=1.0, help="Padding around the occupied area in meters")
    parser.add_argument("--occupied-radius", type=int, default=1, help="Inflate occupied cells by this many pixels")
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    points_xyz = load_point_cloud_xyz(pathlib.Path(args.input))
    image, metadata = build_occupancy_image(
        points_xyz,
        resolution=args.resolution,
        z_min=args.z_min,
        z_max=args.z_max,
        padding=args.padding,
        occupied_radius=args.occupied_radius,
    )
    write_nav2_map(pathlib.Path(args.output), image, metadata)
    print(f"Wrote {pathlib.Path(args.output).with_suffix('.pgm')}")
    print(f"Wrote {pathlib.Path(args.output).with_suffix('.yaml')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
