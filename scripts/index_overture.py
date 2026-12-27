"""Note which part of the world each Overture Maps file covers, in config/overture_files.json.

    python scripts/index_overture.py

Without this list, finding the few files for one place means opening all of them. Run it
again after changing RELEASE in sarplanner/data/overture.py (old releases are deleted
after about two months).
"""
import json
from concurrent.futures import ThreadPoolExecutor

import _setup_path  # noqa: F401
from sarplanner.config import REPO_ROOT
from sarplanner.data.overture import BUCKET, RELEASE, SOURCES


def main():
    import pyarrow.fs as fs
    import pyarrow.parquet as pq

    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")

    def extent(path):
        """[west, south, east, north] of everything in one file, from its own summary."""
        with s3.open_input_file(path) as f:
            meta = pq.read_metadata(f)
        box = [180.0, 90.0, -180.0, -90.0]
        for i in range(meta.num_row_groups):
            group = meta.row_group(i)
            for j in range(group.num_columns):
                col = group.column(j)
                k = {"bbox.xmin": 0, "bbox.ymin": 1, "bbox.xmax": 2, "bbox.ymax": 3}.get(col.path_in_schema)
                if k is None:
                    continue
                if col.statistics is None or not col.statistics.has_min_max:
                    return [-180.0, -90.0, 180.0, 90.0]
                box[k] = min(box[k], col.statistics.min) if k < 2 else max(box[k], col.statistics.max)
        return [round(v - 0.001 if k < 2 else v + 0.001, 3) for k, v in enumerate(box)]

    out = {"release": RELEASE, "files": {}}
    for theme in SOURCES:
        folder = f"{BUCKET}/{RELEASE}/theme={theme}"
        paths = sorted(f.path for f in s3.get_file_info(fs.FileSelector(folder)) if f.is_file and f.path.endswith(".parquet"))
        with ThreadPoolExecutor(24) as pool:
            out["files"][theme] = {p.rsplit("/", 1)[1]: box for p, box in zip(paths, pool.map(extent, paths))}
        print(f"{theme}: {len(paths)} files", flush=True)
    path = REPO_ROOT / "config" / "overture_files.json"
    path.write_text(json.dumps(out, separators=(",", ":")) + "\n")
    print(f"{path}: {path.stat().st_size / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
