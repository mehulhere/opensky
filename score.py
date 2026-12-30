"""Offline paired coordinate evaluation. Uses only the Python standard library."""
import argparse
import csv
import hashlib
import io
import json
import math
import statistics
import struct
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FOLDERS = {"terra": "gpt-6.1-terra", "luna": "gpt-6-luna"}
COLUMNS = (
    "model id group image source_width source_height width height target mode "
    "x y pixel_hit grid_hit source_hit interpretation pixel_error_px grid_error_px "
    "source_error_px left top right bottom valid_grid_range nearest outcome effort "
    "system prompt sha256"
).split()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def score(job, response):
    name = job["image"]
    w, h = job["width"], job["height"]
    source_w, source_h = w, h
    group = "responsive" if name.startswith("board-") else "opensky"
    if name.startswith("dpi-"):
        source_w, source_h = map(int, name.split("-")[1].split("x"))
        group = "native" if (source_w, source_h) == (w, h) else "reduced"
    row = dict(job, group=group, source_width=source_w, source_height=source_h,
               outcome=response["outcome"], model=response["model"])
    if row["outcome"] != "point":
        check(row["outcome"] in ("malformed", "no click"), "Unknown outcome")
        return dict(row, pixel_hit=0, grid_hit=0, source_hit=0, interpretation="no point")

    x, y = response["x"], response["y"]
    check(all(type(q) in (int, float) and math.isfinite(q) for q in (x, y)), "Invalid point")
    row.update(x=x, y=y, valid_grid_range=int(0 <= x <= 1000 and 0 <= y <= 1000))
    l, t, r, b = (job[key] for key in ("left", "top", "right", "bottom"))
    center = ((l + r) / 2, (t + b) / 2)
    for units, point, valid in [
        ("pixel", (x, y), 0 <= x < w and 0 <= y < h),
        ("grid", (x * w / 1000, y * h / 1000), row["valid_grid_range"]),
        ("source", (x * w / source_w, y * h / source_h), 0 <= x < source_w and 0 <= y < source_h),
    ]:
        row[units + "_error_px"] = round(math.dist(point, center), 3)
        row[units + "_hit"] = int(valid and l <= point[0] < r and t <= point[1] < b)
    row["interpretation"] = ["neither", "pixels_only", "grid_only", "both"][
        row["pixel_hit"] + 2 * row["grid_hit"]]
    row["nearest"] = "pixel" if row["pixel_error_px"] < row["grid_error_px"] else "grid"
    return row


def read_run(folder, expected_model=None):
    rows = []
    triples = defaultdict(set)
    for prefix in ("", "hi-"):
        data = (folder / (prefix + "data.jsonl")).read_text(encoding="utf-8")
        results = [json.loads(line) for line in data.splitlines()]
        by_id = {result["id"]: result for result in results}
        plan = json.loads((ROOT / (prefix + "plan.json")).read_text(encoding="utf-8"))
        jobs = plan["jobs"]
        check(len(by_id) == len(results) == len(jobs), "Incomplete or duplicate results")
        for job in jobs:
            response = by_id[job["id"]]
            check(all(response[key] == value for key, value in job.items() if key != "model"),
                  f"Trial {job['id']} differs from the plan")
            path = (ROOT / "assets" / (job["image"] + ".png")).resolve()
            check(path.parent == ROOT / "assets", "Unexpected image path")
            image = path.read_bytes()
            check(hashlib.sha256(image).hexdigest() == job["sha256"], "Image hash mismatch")
            size = struct.unpack(">II", image[16:24])
            check(size == (job["width"], job["height"]), "Image size mismatch")
            key = tuple(job[k] for k in ("sha256", "prompt", "left", "top", "right", "bottom"))
            triples[key].add(job["mode"])
            rows.append(score(job, response))

    models = {row["model"] for row in rows}
    check(len(models) == 1 and (expected_model is None or expected_model in models), "Unexpected model")
    check(len(triples) == 37 and all(t == {"none", "grid", "pixels"} for t in triples.values()),
          "Mismatched triples")
    check(sorted(r["id"] for r in rows) == list(range(1, 112)), "Trial IDs differ")
    return sorted(rows, key=lambda row: row["id"])


def summary(rows):
    print(rows[0]["model"])
    for mode in ("none", "pixels", "grid"):
        subset = [row for row in rows if row["mode"] == mode]
        errors = [r["grid_error_px" if mode == "grid" else "pixel_error_px"]
                  for r in subset if r["outcome"] == "point"]
        print(mode, "N", len(subset), "pixel hits", sum(r["pixel_hit"] for r in subset),
              "grid hits", sum(r["grid_hit"] for r in subset),
              "median error (px)", statistics.median(errors) if errors else "n/a")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, nargs="?", help="Score one complete run instead")
    parser.add_argument("--csv", type=Path, help="Create a new CSV file")
    args = parser.parse_args()
    runs = [read_run(args.run)] if args.run else [
        read_run(ROOT / folder, model) for folder, model in FOLDERS.items()]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for rows in runs:
        summary(rows)
        writer.writerows(rows)
    contents = buffer.getvalue()
    if args.csv:
        with args.csv.open("x", newline="", encoding="utf-8") as out:
            out.write(contents)
    elif not args.run:
        check(contents == (ROOT / "results.csv").read_text(encoding="utf-8"),
              "The published CSV differs from the recomputed results")
        print("Verified all 222 rows against the published CSV.")


if __name__ == "__main__":
    main()
