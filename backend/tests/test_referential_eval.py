import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test_referential_eval.db")

import pytest  # noqa: E402

from app import config  # noqa: E402
from app.graph_answer import answer_question  # noqa: E402
from etl import build_db  # noqa: E402
from evals.referential import CASES_PATH, Outcome, compare, load_cases, summarize  # noqa: E402

TODAY = date(2026, 12, 15)
EXPECTED = Outcome(understood=True, items={("D2026-045", "KL-BAIE-ALU-02", 5.5)},
                   out_of_catalogue=set(), skipped_quotes=set())


@pytest.fixture(scope="module")
def graph():
    con = build_db.build()
    yield con
    con.close()
    config.DB_PATH.unlink(missing_ok=True)


def test_summary_keeps_quote_product_and_rate(graph):
    answer = answer_question(graph, "Quelle TVA pour la baie alu des Gaudin ?", TODAY)
    assert summarize(answer) == EXPECTED
    recent = answer_question(graph, "fenêtre PVC, logement de 1 an", TODAY)
    assert summarize(recent).items == {(None, "PVC-FEN-CONF-04", 20.0)}


def test_identical_outcome_has_no_difference():
    assert compare(EXPECTED, EXPECTED) == []


def test_missing_and_extra_items_are_reported():
    got = Outcome(understood=True, items={("D2026-045", "KL-BAIE-GALAND-14", 5.5)},
                  out_of_catalogue=set(), skipped_quotes=set())
    differences = compare(EXPECTED, got)
    assert any("manquant" in d and "KL-BAIE-ALU-02" in d for d in differences)
    assert any("en trop" in d and "KL-BAIE-GALAND-14" in d for d in differences)


def test_wrong_rate_is_reported():
    got = Outcome(understood=True, items={("D2026-045", "KL-BAIE-ALU-02", 20.0)},
                  out_of_catalogue=set(), skipped_quotes=set())
    assert len(compare(EXPECTED, got)) == 2


def test_understanding_out_of_catalogue_and_skipped_quotes_are_compared():
    got = Outcome(understood=False, items=EXPECTED.items, out_of_catalogue={"Volet battant bois"},
                  skipped_quotes={"D2026-033"})
    differences = compare(EXPECTED, got)
    assert any("compris" in d for d in differences)
    assert any("Volet battant bois" in d for d in differences)
    assert any("D2026-033" in d for d in differences)


def test_every_case_names_existing_products_and_quotes(graph):
    cases = load_cases(CASES_PATH)
    assert len(cases) >= 15
    for case in cases:
        for quote_id, ref, _ in case.expected.items:
            assert graph.execute("SELECT 1 FROM produits WHERE ref = ?", (ref,)).fetchone(), ref
            if quote_id:
                assert graph.execute("SELECT 1 FROM graph_nodes WHERE id = ?", (quote_id,)).fetchone(), quote_id
