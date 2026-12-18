import json
import sqlite3
from dataclasses import dataclass, field
from enum import StrEnum


class Direction(StrEnum):
    OUTGOING = "outgoing"
    INCOMING = "incoming"


class UnknownNodeError(LookupError):
    pass


@dataclass(frozen=True)
class Step:
    node_id: str
    node_type: str
    label: str
    relation: str | None = None
    edge_props: dict = field(default_factory=dict)
    node_props: dict = field(default_factory=dict)


NEIGHBOURS_QUERY = {
    Direction.OUTGOING: "SELECT n.id, n.type, n.label, n.props, e.rel, e.props FROM graph_edges e "
                        "JOIN graph_nodes n ON n.id = e.dst WHERE e.src = ? ORDER BY e.rowid",
    Direction.INCOMING: "SELECT n.id, n.type, n.label, n.props, e.rel, e.props FROM graph_edges e "
                        "JOIN graph_nodes n ON n.id = e.src WHERE e.dst = ? ORDER BY e.rowid",
}


def load_start_step(con: sqlite3.Connection, node_id: str) -> Step:
    row = con.execute("SELECT id, type, label, props FROM graph_nodes WHERE id = ?", (node_id,)).fetchone()
    if row is None:
        raise UnknownNodeError(f"Noeud inconnu dans le graphe : {node_id}")
    return Step(row[0], row[1], row[2], node_props=json.loads(row[3]))


def neighbour_steps(con: sqlite3.Connection, node_id: str, direction: Direction) -> list[Step]:
    rows = con.execute(NEIGHBOURS_QUERY[direction], (node_id,)).fetchall()
    return [Step(r[0], r[1], r[2], r[4], json.loads(r[5]), json.loads(r[3])) for r in rows]


def find_paths(con: sqlite3.Connection, start_id: str, direction: Direction = Direction.OUTGOING,
               max_depth: int = 4) -> list[list[Step]]:
    paths: list[list[Step]] = []
    extend_path(con, [load_start_step(con, start_id)], direction, max_depth, paths)
    return paths


def extend_path(con: sqlite3.Connection, path: list[Step], direction: Direction, remaining_depth: int,
                paths: list[list[Step]]) -> None:
    visited = {step.node_id for step in path}
    next_steps = [] if remaining_depth == 0 else [
        step for step in neighbour_steps(con, path[-1].node_id, direction) if step.node_id not in visited]
    if not next_steps:
        paths.append(path)
        return
    for step in next_steps:
        extend_path(con, path + [step], direction, remaining_depth - 1, paths)
