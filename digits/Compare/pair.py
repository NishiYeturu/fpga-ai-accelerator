"""Run two fixed 64-32-10 models against the very same ten images."""
from datetime import datetime
import json
from pathlib import Path

from blind import score_round

ROOT = Path(__file__).resolve().parent


def run_pair(images, exchange):
    rows = []
    for file in ("model.json", "augmented.json"):
        model = json.loads((ROOT / file).read_text(encoding="utf-8"))
        rows.append(score_round(images, model, exchange))
    return tuple(rows)


def load_round(path=None):
    if path is None:
        options = sorted((ROOT.parent / "Handwriting").glob("handwriting_*.json"))
        if not options:
            raise ValueError("No saved round found beside this folder. Run start.cmd for a fresh test.")
        path = options[-1]
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    try:
        wanted = [r["label"] for r in data["samples"]]
        inputs = [r["pixels"] for r in data["samples"]]
        if not all(type(k) is int for k in wanted) or sorted(wanted) != list(range(10)):
            raise ValueError("Expected one drawing for every digit.")
        for x in inputs:
            if (not isinstance(x, list) or len(x) != 64 or not any(x)
                    or any(type(i) is not int or not 0 <= i <= 16 for i in x)):
                raise ValueError("Invalid image in saved round.")
    except (KeyError, TypeError) as exc:
        raise ValueError("Choose a saved handwriting round with ten labeled images.") from exc
    # Stored guesses, scores and mode have no role in either new prediction.
    return wanted, inputs, path


def save_pair(original_results, augmented_results, mode, directory=ROOT):
    if len(original_results) != 10 or len(augmented_results) != 10:
        raise ValueError("Both models need ten results.")
    rows = []
    for a, b in zip(original_results, augmented_results):
        if a["label"] != b["label"] or a["pixels"] != b["pixels"]:
            raise ValueError("The two runs must have identical inputs.")
        fields = ("prediction", "scores", "correct")
        rows.append(dict(label=a["label"], pixels=a["pixels"],
                         original={k: a[k] for k in fields}, augmented={k: b[k] for k in fields}))
    path = directory / f"comparison_{datetime.now():%Y%m%d_%H%M%S_%f}.json"
    with path.open("x", encoding="utf-8") as f:
        json.dump(dict(mode=mode, total=10, samples=rows,
                       original_correct=sum(r["correct"] for r in original_results),
                       augmented_correct=sum(r["correct"] for r in augmented_results)), f)
    return path
