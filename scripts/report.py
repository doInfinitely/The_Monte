import argparse
import json
import math
import os

from src.metrics.report import generate_report


def p95(xs):
    if not xs:
        return None
    xs = sorted(xs)
    idx = max(0, math.ceil(0.95 * len(xs)) - 1)
    return xs[idx]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    args = ap.parse_args()

    runs = []
    with open(args.log, "r", encoding="utf-8") as f:
        for line in f:
            runs.append(json.loads(line))

    report = generate_report(runs)

    os.makedirs("results", exist_ok=True)
    with open("results/report.json", "w", encoding="utf-8") as g:
        json.dump(report, g, ensure_ascii=False, indent=2)

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
