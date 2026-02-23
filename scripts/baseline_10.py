import argparse
import json
import os
import glob
import asyncio

from src.pipeline.orchestrator import run_flow


def list_images(folder: str):
    exts = {".jpg", ".jpeg", ".png", ".webp"}
    out = []
    for p in glob.glob(os.path.join(folder, "*")):
        if os.path.splitext(p.lower())[1] in exts:
            out.append(p)
    out.sort()
    return out


async def main_async(dir_: str, n: int):
    images = list_images(dir_)[:n]
    os.makedirs("logs", exist_ok=True)
    os.makedirs("results", exist_ok=True)

    log_path = "logs/baseline.jsonl"
    with open(log_path, "w", encoding="utf-8") as f:
        for img in images:
            rr = await run_flow(img)
            f.write(json.dumps(rr.model_dump(), ensure_ascii=False) + "\n")
            with open(f"results/run_{rr.run_id}.json", "w", encoding="utf-8") as g:
                json.dump(rr.model_dump(), g, ensure_ascii=False, indent=2)

    print(f"Wrote {len(images)} runs to {log_path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--n", type=int, default=10)
    args = ap.parse_args()
    asyncio.run(main_async(args.dir, args.n))


if __name__ == "__main__":
    main()
