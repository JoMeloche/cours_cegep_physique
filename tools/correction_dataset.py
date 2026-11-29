"""Turn the copies you confirmed in « Correction assistée » into fine-tuning datasets (chat format).

    python tools/correction_dataset.py ~/exam_app/.correction/training out/

Writes:
  out/vision.jsonl  one example per page: the page image + the reading prompt -> the answers YOU validated
  out/labs.jsonl    one example per report: the grid + the report -> YOUR points and comments

Each line is {"messages": [...], "images": [...]} : the format of Unsloth, LLaMA-Factory and TRL.
See docs/correction_ia.md. These files contain student work: keep them on your computer.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "backend"))
from examgen import correction as CR  # noqa: E402


def _lines(path: Path):
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            yield json.loads(line)
        except ValueError:
            continue


def vision(training: Path, only_changed: bool) -> list[dict]:
    out = []
    for ex in _lines(training / "exam_reads.jsonl"):
        pages = [p for p in ex.get("pages") or [] if Path(p).is_file()]
        if not pages:
            continue
        if only_changed and not ex.get("changed"):
            continue
        teacher = ex.get("teacher") or {}
        for i, img in enumerate(pages, start=1):
            answers = [{"question": a["question"], "part": a.get("part") or "", "value": a.get("value") or "",
                        "unit": a.get("unit") or "", "choice": a.get("choice") or "", "confidence": 1.0}
                       for a in teacher.get("answers") or [] if (a.get("page") or 1) == i]
            target = {"student_name": (teacher.get("student_name") or "") if i == 1 else "",
                      "version": teacher.get("version") if i == 1 else None, "answers": answers}
            out.append({"messages": [
                {"role": "system", "content": CR.READ_SYSTEM},
                {"role": "user", "content": "<image>" + CR.read_prompt(ex.get("structure") or "", i, len(pages))},
                {"role": "assistant", "content": json.dumps(target, ensure_ascii=False)},
            ], "images": [img]})
    return out


def labs(training: Path) -> list[dict]:
    out = []
    for ex in _lines(training / "lab_feedback.jsonl"):
        rf = Path(ex.get("report_file") or "")
        if not rf.is_file() or not ex.get("grid"):
            continue
        grid = [SimpleNamespace(criterion=g["criterion"], points=float(g["points"]), description=g.get("description", ""))
                for g in ex["grid"]]
        lab = SimpleNamespace(title=ex.get("lab_title") or ex.get("lab") or "", grid=grid)
        teacher = ex.get("teacher") or {}
        target = {"student_name": "", "summary": teacher.get("summary") or "",
                  "criteria": [{**c, "confidence": 1.0} for c in teacher.get("criteria") or []]}
        out.append({"messages": [
            {"role": "system", "content": CR.LAB_SYSTEM},
            {"role": "user", "content": CR.lab_prompt(lab, rf.read_text(encoding="utf-8"))},
            {"role": "assistant", "content": json.dumps(target, ensure_ascii=False)},
        ]})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("training", type=Path, help="the .correction/training folder of your library")
    ap.add_argument("out", type=Path)
    ap.add_argument("--only-changed", action="store_true",
                    help="vision: keep only the copies where you fixed at least one reading")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("vision", vision(a.training, a.only_changed)), ("labs", labs(a.training))):
        (a.out / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{name}.jsonl : {len(rows)} exemples")


if __name__ == "__main__":
    main()
