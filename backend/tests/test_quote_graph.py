import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test_quote_graph.db")

import pytest  # noqa: E402

from app import config  # noqa: E402
from app.graph_schema import NodeType, Relation  # noqa: E402
from etl import build_db  # noqa: E402


@pytest.fixture(scope="module")
def graph():
    con = build_db.build()
    yield con
    con.close()
    config.DB_PATH.unlink(missing_ok=True)


def nodes_of_type(con, node_type):
    rows = con.execute("SELECT id, props FROM graph_nodes WHERE type=?", (node_type,))
    return {r["id"]: json.loads(r["props"]) for r in rows}


def outgoing(con, src, relation):
    rows = con.execute("SELECT dst, props FROM graph_edges WHERE src=? AND rel=?", (src, relation))
    return {r["dst"]: json.loads(r["props"]) for r in rows}


def count_edges(con, relation):
    return con.execute("SELECT COUNT(*) FROM graph_edges WHERE rel=?", (relation,)).fetchone()[0]


def test_each_client_becomes_one_node(graph):
    clients = {r[0] for r in graph.execute("SELECT DISTINCT client FROM devis")}
    assert len(clients) == 12
    assert set(nodes_of_type(graph, NodeType.CLIENT)) == {f"CLIENT-{c}" for c in clients}


def test_client_is_linked_to_all_their_quotes(graph):
    quotes = outgoing(graph, "CLIENT-M. et Mme Gaudin", Relation.REQUESTED)
    assert set(quotes) == {"D2026-012", "D2026-042", "D2026-045", "D2026-049", "D2026-057", "D2026-077"}


def test_each_quote_becomes_a_node_with_its_business_data(graph):
    quotes = nodes_of_type(graph, NodeType.QUOTE)
    assert len(quotes) == 95
    gaudin_bay = quotes["D2026-045"]
    assert gaudin_bay["city"] == "Montreuil-Juigné"
    assert gaudin_bay["status"] == "signe"
    assert gaudin_bay["announced_vat_pct"] is None
    assert quotes["D2026-010"]["announced_vat_pct"] == 20.0


def test_quote_concerns_catalogue_products_with_match_level(graph):
    products = outgoing(graph, "D2026-045", Relation.CONCERNS)
    assert {ref: p["match_level"] for ref, p in products.items()} == {
        "KL-BAIE-ALU-02": "exact",
        "BOIS-FEN-CHENE-06": "approchante",
    }
    assert products["BOIS-FEN-CHENE-06"]["label"] == "Fenêtre bois 2 vantaux"
    assert any("mélèze" in w for w in products["BOIS-FEN-CHENE-06"]["warnings"])


def test_out_of_catalogue_item_is_kept_on_quote_not_linked(graph):
    assert set(outgoing(graph, "D2026-077", Relation.CONCERNS)) == {"PVC-PORTE-FEN-05"}
    assert nodes_of_type(graph, NodeType.QUOTE)["D2026-077"]["out_of_catalogue"] == ["Volet battant bois"]


def test_no_quote_item_is_lost(graph):
    quotes = nodes_of_type(graph, NodeType.QUOTE)
    assert len(quotes) == 95
    for quote_id, props in quotes.items():
        linked = graph.execute("SELECT COUNT(*) FROM graph_edges WHERE src=? AND rel=?",
                               (quote_id, Relation.CONCERNS)).fetchone()[0]
        assert linked + len(props["out_of_catalogue"]) == len(props["items"]), quote_id


def test_concerns_edges_point_to_existing_products(graph):
    assert count_edges(graph, Relation.CONCERNS) > 0
    dangling = graph.execute(
        "SELECT e.dst FROM graph_edges e LEFT JOIN graph_nodes n ON n.id = e.dst AND n.type = ? "
        "WHERE e.rel = ? AND n.id IS NULL", (NodeType.PRODUCT, Relation.CONCERNS)).fetchall()
    assert dangling == []


def test_existing_graph_is_unchanged(graph):
    assert len(nodes_of_type(graph, NodeType.PRODUCT)) == 14
    assert len(nodes_of_type(graph, NodeType.RULE)) == 9
    assert len(nodes_of_type(graph, NodeType.SUPPLIER)) == 6
    assert count_edges(graph, Relation.SUPPLIED_BY) == 14
    assert count_edges(graph, Relation.FALLS_UNDER) == 14
    assert count_edges(graph, Relation.APPLIES_RATE) == 9
