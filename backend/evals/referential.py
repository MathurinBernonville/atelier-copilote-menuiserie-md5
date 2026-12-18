import json
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app import config
from app.graph_answer import Answer, answer_question
from app.llm_understanding import LlmSettings

CASES_PATH = Path(__file__).with_name("referential_questions.json")
TODAY = date(2026, 12, 15)
PAUSE_BETWEEN_QUESTIONS_SECONDS = 8

ItemKey = tuple[str | None, str, float]


@dataclass(frozen=True)
class Outcome:
    understood: bool
    items: set[ItemKey]
    out_of_catalogue: set[str]
    skipped_quotes: set[str]


@dataclass(frozen=True)
class Case:
    question: str
    expected: Outcome


def summarize(answer: Answer) -> Outcome:
    return Outcome(understood=answer.understood,
                   items={(i.quote_id, i.product_ref, i.vat_rate_pct) for i in answer.items},
                   out_of_catalogue={o.label for o in answer.out_of_catalogue},
                   skipped_quotes={q.quote_id for q in answer.skipped_quotes})


def differences_between(label: str, expected: set, got: set) -> list[str]:
    return ([f"{label} manquant : {value}" for value in sorted(expected - got, key=str)]
            + [f"{label} en trop : {value}" for value in sorted(got - expected, key=str)])


def compare(expected: Outcome, got: Outcome) -> list[str]:
    differences = []
    if expected.understood != got.understood:
        differences.append(f"compris attendu {expected.understood}, obtenu {got.understood}")
    differences += differences_between("ligne", expected.items, got.items)
    differences += differences_between("hors référentiel", expected.out_of_catalogue, got.out_of_catalogue)
    differences += differences_between("devis écarté", expected.skipped_quotes, got.skipped_quotes)
    return differences


def load_cases(path: Path) -> list[Case]:
    return [Case(question=raw["question"],
                 expected=Outcome(understood=raw["understood"],
                                  items={(q, ref, float(rate)) for q, ref, rate in raw["items"]},
                                  out_of_catalogue=set(raw["out_of_catalogue"]),
                                  skipped_quotes=set(raw["skipped_quotes"])))
            for raw in json.loads(path.read_text(encoding="utf-8"))]


def run(con: sqlite3.Connection, cases: list[Case], settings: LlmSettings | None, pause_seconds: float) -> int:
    failures = 0
    for index, case in enumerate(cases):
        if index and settings:
            time.sleep(pause_seconds)
        answer = answer_question(con, case.question, TODAY, settings)
        differences = compare(case.expected, summarize(answer))
        failures += bool(differences)
        print(f"{'OK ' if not differences else 'KO '} [{answer.understanding}] {case.question}")
        for line in differences + [f"note : {n}" for n in answer.notes]:
            print(f"      {line}")
    print(f"\n{len(cases) - failures}/{len(cases)} questions justes")
    return failures


def main() -> int:
    settings = LlmSettings.from_env()
    if settings is None:
        print("LLM_API_KEY absent : évaluation en mode règles.\n")
    con = sqlite3.connect(config.DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        return 1 if run(con, load_cases(CASES_PATH), settings, PAUSE_BETWEEN_QUESTIONS_SECONDS) else 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
