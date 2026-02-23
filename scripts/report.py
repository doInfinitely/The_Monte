import argparse
import json
import math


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

    completed = [r for r in runs if r.get("completed_e2e")]
    completion_rate = len(completed) / max(1, len(runs))

    sold_kept = [r.get("sold_comps_kept", 0) for r in runs]
    img_compares = [r.get("image_compares", 0) for r in runs]
    json_valid = [1 if r.get("json_valid") else 0 for r in runs]

    id_ms = [r.get("timings", {}).get("id_ms", 0) for r in runs]
    price_ms = [r.get("timings", {}).get("price_ms", 0) for r in runs]
    listing_ms = [r.get("timings", {}).get("listing_ms", 0) for r in runs]

    costs = [r.get("cost", {}).get("estimated_usd", 0.0) for r in runs]

    report = {
        "n_runs": len(runs),
        "completion_rate": completion_rate,
        "json_validity_rate": sum(json_valid) / max(1, len(json_valid)),
        "sold_comps_kept_avg": sum(sold_kept) / max(1, len(sold_kept)),
        "sold_comps_kept_p95": p95(sold_kept),
        "avg_image_compares": sum(img_compares) / max(1, len(img_compares)),
        "latency_ms": {
            "id_avg": sum(id_ms) / max(1, len(id_ms)),
            "id_p95": p95(id_ms),
            "price_avg": sum(price_ms) / max(1, len(price_ms)),
            "price_p95": p95(price_ms),
            "listing_avg": sum(listing_ms) / max(1, len(listing_ms)),
            "listing_p95": p95(listing_ms),
        },
        "cost_usd": {
            "avg": sum(costs) / max(1, len(costs)),
            "p95": p95(costs),
        },
    }

    os.makedirs("results", exist_ok=True)
    with open("results/report.json", "w", encoding="utf-8") as g:
        json.dump(report, g, ensure_ascii=False, indent=2)

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    import os
    main()
