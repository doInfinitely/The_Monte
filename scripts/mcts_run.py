import argparse
import json
import os

# TODO: implement bounded MCTS runner in src/mcts/runner.py
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True)
    ap.add_argument("--max_variants", type=int, default=15)
    ap.add_argument("--budget", type=float, default=100.0)
    args = ap.parse_args()

    os.makedirs("results/mcts", exist_ok=True)
    report = {
        "status": "stub",
        "ref": args.ref,
        "max_variants": args.max_variants,
        "budget": args.budget,
        "note": "Implement src/mcts/* and have this call the orchestrator evaluator.",
    }
    with open("results/mcts/report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open("results/mcts/best_prompt.txt", "w", encoding="utf-8") as f:
        f.write("STUB_PROMPT\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
