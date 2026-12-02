"""Run the real local model on text and print every decision.

Usage: python -m app.demo ["text to simplify"]
"""
from __future__ import annotations

import sys
import time

from sqlalchemy.orm import Session

from .db import make_engine
from .llm import ModelUnavailable, OllamaModel
from .pipeline import fkgl, simplify_unit
from .nlp import split_sentences

# Made-up examples, not quotations from real judgments.
SAMPLE = (
    "The accused shall pay INR 50,000 within 30 days, failing which interest at 6% shall apply. "
    "The conviction was recorded under Section 420 of the Indian Penal Code. "
    "The appellant alleged that the signature was forged. "
    "The petition is barred by limitation. "
    "The trial court had dismissed the application. "
    "We allow the appeal."
)


def main() -> None:
    text = sys.argv[1] if len(sys.argv) > 1 else SAMPLE
    model = OllamaModel()
    print(f"model: {model.name}")
    with Session(make_engine()) as session:
        for i, s in enumerate(split_sentences(text)):
            began = time.perf_counter()
            try:
                r = simplify_unit(session, model, s.text, i, s.start)
            except ModelUnavailable as error:
                raise SystemExit(f"STOPPED: {error}") from error
            print(f"\n[{i}] {r.role} -> {r.disposition} "
                  f"({len(r.attempts)} attempt(s), {time.perf_counter() - began:.1f}s)")
            print(f"  original (grade {fkgl(r.source)}): {r.source}")
            print(f"  final    (grade {r.grade}): {r.final}")
            for a in r.attempts:
                if a["verdict"] != "PASS":
                    print(f"  attempt {a['attempt']} {a['verdict']}: {a['candidate']!r}")
            for reason in r.reasons:
                print(f"  why: {reason}")


if __name__ == "__main__":
    main()
