"""Run the locked Phase 5 feature-block comparison on examined development folds."""

from argparse import ArgumentParser
from contextlib import chdir
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path

from threadpoolctl import threadpool_limits

from .development import PIN, check_files, digest, forward_fold, protocol, read_baseline, write_json
from .forward import block_differences, report, run_fold, summarize
from .splits import TARGET_ID
from .warning_evaluation import hourly_curve

DESIGN = Path("configs/science/phase5-causal-block-v1.json")
DESIGN_SHA256 = "fd05ae8eb2641ac1b00a6ff7725385966b582de9a7de352bb9ae009f00e6c603"


def load_design(path):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != DESIGN_SHA256:
        raise ValueError("Phase 5 comparison design digest mismatch")
    design = json.loads(raw)
    if design["parent_protocol_sha256"] != PIN or design["target"] != TARGET_ID:
        raise ValueError("Phase 5 comparison target or parent changed")
    return design


def review(results, comparison, paired, design):
    candidate = design["primary"]["candidate"]
    reference = design["primary"]["reference"]
    left = comparison[candidate]
    right = comparison[reference]
    wins = sum(fold["metrics"][candidate]["brier_score"] < fold["metrics"][reference]["brier_score"]
               for fold in results.values())
    intervals = [group["method_minus_reference"][candidate]["interval"] for group in paired.values()]
    merits_confirmation = (
        len(results) == 4
        and len(intervals) == 6
        and wins >= design["minimum_winning_folds"]
        and left["brier_score"] < right["brier_score"] - design["minimum_brier_improvement"]
        and left["log_loss"] < right["log_loss"]
        and all(interval is not None and interval[1] < 0 for interval in intervals)
    )
    return {
        "candidate": candidate, "reference": reference, "winning_folds": wins,
        "merits_independent_confirmation": merits_confirmation, "serving_decision": "retain_incumbent",
        "independent_confirmation": "unavailable", "promotion": False,
    }


def excursion_support(rows, scores, cfg):
    groups = {"no_excursion": [], "excursion": [], "unknown": []}
    for i, row in enumerate(rows):
        episodes = row["feature"]["values"]["m_episodes_72h"]
        label = "unknown" if episodes is None else "no_excursion" if episodes == 0 else "excursion"
        groups[label].append(i)
    return {
        name: {
            "onsets": len({event for i in indices for event in rows[i]["label"]["event_ids"]}),
            "metrics": report([rows[i] for i in indices],
                              {key: [p[i] for i in indices] for key, p in scores.items()}, cfg),
        }
        for name, indices in groups.items()
    }


def run(input_root, output, design_path=DESIGN):
    design = load_design(design_path)
    output = output.resolve()
    input_root = input_root.resolve(strict=True)
    if output.is_relative_to(input_root):
        raise ValueError("Write the new run outside the pinned evidence directory")

    with chdir(input_root), threadpool_limits(limits=1):
        cfg = protocol()
        source, _, _, baseline = read_baseline()
        cfg = {**cfg, "models": design["models"]}
        output.mkdir(parents=True, exist_ok=False)
        write_json(output / "design.json", design)
        write_json(output / "baseline.json", baseline)
        results, fold_excursions, rows, background = {}, {}, [], []
        methods = (design["shipped_recipe"], *design["other_controls"], *design["primary"].values(),
                   "core_logit.sigmoid", "full_logit.sigmoid")
        scores = {key: [] for key in methods}
        for dates in cfg["folds"]:
            name = dates[-2]
            fold = forward_fold(source, dates)
            print(f"Phase 5 development fold {name}", flush=True)
            matched, predicted, high, result = run_fold(fold, output / name, cfg)
            results[name] = result
            fold_excursions[name] = excursion_support(matched, {key: predicted[key] for key in methods}, cfg)
            rows.extend(matched)
            background.extend(high)
            for key, values in scores.items():
                values.extend(predicted[key])

        summary = summarize(rows, scores, background, cfg)
        matched_support = {name: result["coverage"]["audit"] for name, result in results.items()}
        # Replicate the known support and score before interpreting the new ablation.
        counts = (
            sum(fold["attempts"] for fold in matched_support.values()),
            sum(fold["issued"] for fold in matched_support.values()),
            len(rows), summary["onsets"],
        )
        if (counts != (8372, 8128, 7680, 650)
                or abs(summary["metrics"][design["shipped_recipe"]]["brier_score"] - 0.1880273) > 5e-8):
            raise ValueError("Known Phase 4 support or incumbent score did not reproduce")

        candidate = design["primary"]["candidate"]
        reference = design["primary"]["reference"]
        primary = block_differences(rows, {key: scores[key] for key in (candidate, reference)},
                                    cfg, reference=reference)
        threshold = {
            name: hourly_curve(rows, values, [design["diagnostic_threshold"]])[0]
            for name, values in scores.items()
        }
        summary.update(
            scope=design["scope"], coverage=matched_support, excursion_regimes=excursion_support(rows, scores, cfg),
            diagnostic_hourly_threshold=threshold, primary_paired=primary,
            decision=review(results, summary["metrics"], primary, design), fold_excursion_regimes=fold_excursions,
        )
        write_json(output / "pooled.json", summary)
        check_files(cfg["source_sha256"])

    files = {path.relative_to(output).as_posix(): digest(path) for path in sorted(output.rglob("*")) if path.is_file()}
    write_json(output / "manifest.json", {
        "scope": design["scope"], "protocol_sha256": DESIGN_SHA256, "parent_protocol_sha256": PIN,
        "source_sha256": cfg["source_sha256"], "files": files, "promotion": False,
        "libraries": {package: version(package) for package in ("numpy", "scipy", "scikit-learn", "threadpoolctl")},
    })
    print(json.dumps({"output": str(output), "manifest_sha256": digest(output / "manifest.json"),
                      "coverage": counts, "decision": summary["decision"]}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(args.input_root, args.output)
