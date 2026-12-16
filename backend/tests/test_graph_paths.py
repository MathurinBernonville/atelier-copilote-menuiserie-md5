import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test_graph_paths.db")

import pytest  # noqa: E402

from app import config, db  # noqa: E402
from app.graph_paths import Direction, UnknownNodeError, find_paths  # noqa: E402
from app.graph_schema import NodeType, Relation  # noqa: E402
from etl import build_db  # noqa: E402


@pytest.fixture(scope="module")
def graph():
    con = build_db.build()
    yield con
    con.close()
    config.DB_PATH.unlink(missing_ok=True)


def node_ids(path):
    return [step.node_id for step in path]


def test_unknown_start_node_raises(graph):
    with pytest.raises(UnknownNodeError):
        find_paths(graph, "NOT-A-NODE")


def test_product_paths_reach_agreement_and_vat_rate(graph):
    paths = find_paths(graph, "KL-BAIE-ALU-02")
    assert sorted(node_ids(p) for p in paths) == [
        ["KL-BAIE-ALU-02", "K-Line", "ACCORD-K-Line"],
        ["KL-BAIE-ALU-02", "RGE-BAIE-02", "TVA-5.5"],
    ]


def test_each_step_keeps_node_and_edge_details(graph):
    rule_path = next(p for p in find_paths(graph, "KL-BAIE-ALU-02") if p[1].node_id == "RGE-BAIE-02")
    start, rule, rate = rule_path
    assert (start.relation, start.edge_props) == (None, {})
    assert rule.node_type == NodeType.RULE
    assert rule.relation == Relation.FALLS_UNDER
    assert "Uw = 1.4" in rule.edge_props["explication"]
    assert (rate.node_type, rate.label, rate.relation) == (NodeType.VAT_RATE, "5.5 %", Relation.APPLIES_RATE)


def test_client_path_goes_through_quote_and_product_to_vat_rate(graph):
    paths = find_paths(graph, "CLIENT-M. et Mme Gaudin")
    bay_path = next(p for p in paths if node_ids(p) == [
        "CLIENT-M. et Mme Gaudin", "D2026-045", "KL-BAIE-ALU-02", "RGE-BAIE-02", "TVA-5.5"])
    assert [step.relation for step in bay_path] == [
        None, Relation.REQUESTED, Relation.CONCERNS, Relation.FALLS_UNDER, Relation.APPLIES_RATE]
    assert bay_path[2].edge_props["match_level"] == "exact"
    assert bay_path[1].node_props["city"] == "Montreuil-Juigné"
    assert bay_path[0].node_props == {}


def test_max_depth_limits_path_length(graph):
    paths = find_paths(graph, "CLIENT-M. et Mme Gaudin", max_depth=2)
    assert paths
    assert max(len(p) for p in paths) == 3
    assert all(p[-1].node_type == NodeType.PRODUCT for p in paths)


def test_incoming_direction_walks_back_from_agreement_to_clients(graph):
    paths = find_paths(graph, "ACCORD-K-Line", direction=Direction.INCOMING)
    assert ["ACCORD-K-Line", "K-Line", "KL-BAIE-ALU-02", "D2026-021", "CLIENT-M. Le Goff"] in [
        node_ids(p) for p in paths]
    assert all(p[-1].node_type == NodeType.CLIENT for p in paths if len(p) == 5)


def test_node_without_edges_returns_itself(graph):
    assert [node_ids(p) for p in find_paths(graph, "TVA-5.5")] == [["TVA-5.5"]]


def test_cycle_does_not_loop_forever():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    db.init(con)
    con.executemany("INSERT INTO graph_nodes VALUES(?,?,?,'{}')", [("A", "T", "a"), ("B", "T", "b")])
    con.executemany("INSERT INTO graph_edges VALUES(?,?,?,'{}')", [("A", "R", "B"), ("B", "R", "A")])
    assert [node_ids(p) for p in find_paths(con, "A", max_depth=10)] == [["A", "B"]]
