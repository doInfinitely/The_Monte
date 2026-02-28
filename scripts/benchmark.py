"""Benchmark the locked prompt on a sample of reference images.

Collects per-run RunResult metrics and prints a summary report.

Usage::

    python -m scripts.benchmark --ref samples/ref_1000/ --prompt results/mcts/best_prompt.txt --n 20
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import random
from pathlib import Path

from src.pipeline.orchestrator import run_flow_with_prompt
from src.metrics.metrics import extract_metrics
from src.metrics.report import generate_report

log = logging.getLogger(__name__)


def _collect_images(ref_dir: str) -> list[str]:
    import glob
    patterns = ["*.jpg", "*.jpeg", "*.png", "*.webp", "*.gif"]
    images: list[str] = []
    for pat in patterns:
        images.extend(glob.glob(os.path.join(ref_dir, pat)))
        images.extend(glob.glob(os.path.join(ref_dir, "**", pat), recursive=True))
    seen: set[str] = set()
    unique: list[str] = []
    for p in images:
        real = os.path.realpath(p)
        if real not in seen:
            seen.add(real)
            unique.append(p)
    return sorted(unique)


async def _main(args: argparse.Namespace) -> None:
    images = _collect_images(args.ref)
    if not images:
        print(f"ERROR: No images found in {args.ref}")
        return

    prompt = Path(args.prompt).read_text(encoding="utf-8").strip()
    print(f"Prompt: {len(prompt)} chars from {args.prompt}")
    print(f"Images: {len(images)} available, sampling {args.n}")

    sample = random.sample(images, min(args.n, len(images)))
    metrics_list = []

    for i, img in enumerate(sample, 1):
        basename = os.path.basename(img)
        print(f"  [{i}/{len(sample)}] {basename} ... ", end="", flush=True)
        try:
            rr = await run_flow_with_prompt(image_path=img, system_prompt=prompt)
            m = extract_metrics(rr)
            metrics_list.append(m.model_dump())
            status = "OK" if rr.completed_e2e else f"FAIL({rr.error_stage})"
            print(f"{status}  reward_components: json={rr.json_valid} comps={rr.sold_comps_kept} id={rr.timings.id_ms}ms listing={rr.timings.listing_ms}ms total={rr.timings.total_ms}ms")
        except Exception as exc:
            print(f"ERROR: {exc}")
            metrics_list.append({
                "completed_e2e": False,
                "json_valid": False,
                "sold_comps_found": 0,
                "sold_comps_kept": 0,
                "id_ms": 0,
                "price_ms": 0,
                "listing_ms": 0,
                "total_ms": 0,
                "estimated_usd": 0.0,
            })

    # Generate report
    report = generate_report(metrics_list)

    print("\n" + "=" * 60)
    print("BENCHMARK REPORT")
    print("=" * 60)
    print(f"Runs:             {report['n_runs']}")
    print(f"Completion rate:  {report['completion_rate']:.1%}")
    print(f"JSON validity:    {report['json_validity_rate']:.1%}")
    print(f"Sold comps (avg): {report['sold_comps_kept_avg']:.1f}")
    print(f"Sold comps (p95): {report.get('sold_comps_kept_p95', 'N/A')}")
    print(f"\nLatency (ms):")
    lat = report["latency_ms"]
    print(f"  ID:      avg={lat['id_avg']:.0f}  p95={lat.get('id_p95', 'N/A')}")
    print(f"  Price:   avg={lat['price_avg']:.0f}  p95={lat.get('price_p95', 'N/A')}")
    print(f"  Listing: avg={lat['listing_avg']:.0f}  p95={lat.get('listing_p95', 'N/A')}")
    print(f"\nCost (USD):")
    cost = report["cost_usd"]
    print(f"  Avg per run:  ${cost['avg']:.4f}")
    print(f"  P95 per run:  ${cost.get('p95', 'N/A')}")
    print("=" * 60)

    # Save
    os.makedirs("results/benchmark", exist_ok=True)
    with open("results/benchmark/report.json", "w") as f:
        json.dump(report, f, indent=2, default=str)
    with open("results/benchmark/runs.jsonl", "w") as f:
        for m in metrics_list:
            f.write(json.dumps(m, default=str) + "\n")

    print(f"\nSaved to results/benchmark/report.json")


def main():
    ap = argparse.ArgumentParser(description="Benchmark locked prompt")
    ap.add_argument("--ref", required=True, help="Reference image directory")
    ap.add_argument("--prompt", default="results/mcts/best_prompt.txt", help="Prompt file")
    ap.add_argument("--n", type=int, default=20, help="Number of images to sample")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(_main(args))


if __name__ == "__main__":
    main()
