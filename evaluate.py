"""Evaluation harness for SignalLens on the labelled multimodal dataset.

Computes:
  - Overall Accuracy
  - Macro Precision, Macro Recall, Macro F1
  - Weighted Precision, Recall, F1
  - Per-class Precision, Recall, F1, Support
  - 4x4 Confusion Matrix across [Authentic, Manipulated, Synthetic, Unverifiable]

Usage:
  python evaluate.py
  python evaluate.py --json
  python evaluate.py --save-samples --min-accuracy 0.85
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from app.db.seed import seed_database
from app.pipeline import AuthenticityPipeline
from data.sample_dataset import build_labelled_dataset


LABELS = ("Authentic", "Manipulated", "Synthetic", "Unverifiable")


def compute_classification_metrics(
    y_true: list[str], y_pred: list[str], labels: tuple[str, ...] = LABELS
) -> dict[str, Any]:
    """Compute accuracy, precision, recall, F1, and confusion matrix without sklearn."""
    total = len(y_true)
    correct = sum(1 for t, p in zip(y_true, y_pred) if t == p)
    accuracy = round(correct / total, 4) if total > 0 else 0.0

    confusion: dict[str, dict[str, int]] = {
        true_lbl: {pred_lbl: 0 for pred_lbl in labels} for true_lbl in labels
    }
    for t, p in zip(y_true, y_pred):
        if t in confusion and p in confusion[t]:
            confusion[t][p] += 1

    per_class: dict[str, dict[str, float | int]] = {}
    macro_p = 0.0
    macro_r = 0.0
    macro_f1 = 0.0
    weighted_p = 0.0
    weighted_r = 0.0
    weighted_f1 = 0.0

    for lbl in labels:
        tp = confusion[lbl][lbl]
        fp = sum(confusion[other][lbl] for other in labels if other != lbl)
        fn = sum(confusion[lbl][other] for other in labels if other != lbl)
        support = tp + fn

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (
            (2.0 * precision * recall) / (precision + recall)
            if (precision + recall) > 0
            else 0.0
        )

        per_class[lbl] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
        macro_p += precision
        macro_r += recall
        macro_f1 += f1
        if total > 0:
            w = support / total
            weighted_p += w * precision
            weighted_r += w * recall
            weighted_f1 += w * f1

    n_cls = len(labels)
    return {
        "total_samples": total,
        "correct": correct,
        "accuracy": accuracy,
        "macro_precision": round(macro_p / n_cls, 4),
        "macro_recall": round(macro_r / n_cls, 4),
        "macro_f1": round(macro_f1 / n_cls, 4),
        "weighted_precision": round(weighted_p, 4),
        "weighted_recall": round(weighted_r, 4),
        "weighted_f1": round(weighted_f1, 4),
        "per_class": per_class,
        "confusion_matrix": confusion,
    }


def evaluate_dataset(save_samples: bool = False) -> dict[str, Any]:
    """Run AuthenticityPipeline over all labelled samples and return full metrics."""
    samples_dir = Path("data/samples") if save_samples else None
    samples = build_labelled_dataset(save_dir=samples_dir)

    with tempfile.TemporaryDirectory() as tmp_dir:
        eval_db = Path(tmp_dir) / "eval_signallens.db"
        seed_database(eval_db, include_sample_submissions=False)
        pipeline = AuthenticityPipeline(db_path=eval_db)

        y_true: list[str] = []
        y_pred: list[str] = []
        rows: list[dict[str, Any]] = []

        for sample in samples:
            res = pipeline.analyze(
                media_bytes=sample.media_bytes,
                claim_text=sample.claim_text,
                filename=sample.filename,
                bypass_cache=True,
                persist=False,
                include_overlays=False,
            )
            y_true.append(sample.expected_verdict)
            y_pred.append(res["verdict"])
            rows.append(
                {
                    "sample_id": sample.sample_id,
                    "expected": sample.expected_verdict,
                    "predicted": res["verdict"],
                    "match": sample.expected_verdict == res["verdict"],
                    "confidence": res["confidence"],
                    "uncertainty": res["uncertainty"],
                    "conflicts": res["graph_summary"].get("conflict_count", 0),
                    "processing_ms": res["processing_ms"],
                    "top_signal": (
                        res["top_signals"][0]["signal_key"] if res["top_signals"] else ""
                    ),
                }
            )

    metrics = compute_classification_metrics(y_true, y_pred)
    metrics["avg_confidence"] = round(
        sum(r["confidence"] for r in rows) / max(1, len(rows)), 4
    )
    metrics["avg_uncertainty"] = round(
        sum(r["uncertainty"] for r in rows) / max(1, len(rows)), 4
    )
    metrics["avg_latency_ms"] = round(
        sum(r["processing_ms"] for r in rows) / max(1, len(rows)), 2
    )
    metrics["predictions"] = rows
    return metrics


def _print_report(report: dict[str, Any]) -> None:
    print("=" * 72)
    print("SignalLens Evaluation Report (Multimodal Authenticity Benchmark)")
    print("=" * 72)
    print(
        f"Samples: {report['total_samples']} | "
        f"Correct: {report['correct']}/{report['total_samples']} | "
        f"Accuracy: {report['accuracy']:.2%}"
    )
    print(
        f"Macro    -> Precision: {report['macro_precision']:.4f} | "
        f"Recall: {report['macro_recall']:.4f} | F1: {report['macro_f1']:.4f}"
    )
    print(
        f"Weighted -> Precision: {report['weighted_precision']:.4f} | "
        f"Recall: {report['weighted_recall']:.4f} | F1: {report['weighted_f1']:.4f}"
    )
    print(
        f"Avg Confidence: {report['avg_confidence']:.4f} | "
        f"Avg Uncertainty: {report['avg_uncertainty']:.4f} | "
        f"Avg Latency: {report['avg_latency_ms']:.2f} ms"
    )
    print("-" * 72)
    print(f"{'Class':<14} {'Precision':>10} {'Recall':>10} {'F1':>10} {'Support':>9}")
    for lbl in LABELS:
        c = report["per_class"][lbl]
        print(
            f"{lbl:<14} {c['precision']:>10.4f} {c['recall']:>10.4f} "
            f"{c['f1']:>10.4f} {c['support']:>9}"
        )
    print("-" * 72)
    print("Confusion Matrix (rows=expected, cols=predicted):")
    header = f"{'Expected \\ Pred':<16}" + "".join(f"{lbl:>13}" for lbl in LABELS)
    print(header)
    for t_lbl in LABELS:
        row_vals = "".join(
            f"{report['confusion_matrix'][t_lbl][p_lbl]:>13}" for p_lbl in LABELS
        )
        print(f"{t_lbl:<16}{row_vals}")

    misses = [r for r in report["predictions"] if not r["match"]]
    if misses:
        print("-" * 72)
        print("Misclassified samples:")
        for m in misses:
            print(
                f"  - {m['sample_id']}: expected={m['expected']} "
                f"predicted={m['predicted']} (conf={m['confidence']}, top={m['top_signal']})"
            )
    print("=" * 72)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate SignalLens on labelled dataset")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    parser.add_argument(
        "--save-samples",
        action="store_true",
        help="Save generated sample images under data/samples/",
    )
    parser.add_argument(
        "--min-accuracy",
        type=float,
        default=0.0,
        help="Exit non-zero if accuracy is below this threshold",
    )
    args = parser.parse_args()

    report = evaluate_dataset(save_samples=args.save_samples)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_report(report)

    if report["accuracy"] < args.min_accuracy:
        print(
            f"Accuracy {report['accuracy']:.4f} is below required {args.min_accuracy:.4f}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
