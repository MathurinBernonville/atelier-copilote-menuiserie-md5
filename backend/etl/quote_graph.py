import json
import sqlite3

from app.extraction import reconnaitre
from app.graph_schema import NodeType, Relation


def client_node_id(client_name: str) -> str:
    return f"CLIENT-{client_name}"


def split_quote_items(quote_object: str) -> list[str]:
    return [item.strip() for item in quote_object.split(",") if item.strip()]


def insert_node(con: sqlite3.Connection, node_id: str, node_type: NodeType, label: str, **props) -> None:
    con.execute("INSERT OR IGNORE INTO graph_nodes VALUES(?,?,?,?)", (node_id, node_type, label, json.dumps(props)))


def insert_edge(con: sqlite3.Connection, src: str, relation: Relation, dst: str, **props) -> None:
    con.execute("INSERT INTO graph_edges VALUES(?,?,?,?)", (src, relation, dst, json.dumps(props)))


def add_quotes_to_graph(con: sqlite3.Connection) -> None:
    products = {row["ref"]: dict(row) for row in con.execute("SELECT * FROM produits")}
    for quote in con.execute("SELECT * FROM devis").fetchall():
        items = split_quote_items(quote["objet"])
        matches = [(item, reconnaitre(item, products)) for item in items]
        out_of_catalogue = [item for item, match in matches if not match or not match["produit"]]

        client_id = client_node_id(quote["client"])
        insert_node(con, client_id, NodeType.CLIENT, quote["client"])
        insert_node(con, quote["id"], NodeType.QUOTE, quote["id"], date=quote["date"], city=quote["ville"],
                    status=quote["statut"], announced_vat_pct=quote["tva_annoncee"], items=items,
                    out_of_catalogue=out_of_catalogue)
        insert_edge(con, client_id, Relation.REQUESTED, quote["id"])
        for item, match in matches:
            if match and match["produit"]:
                insert_edge(con, quote["id"], Relation.CONCERNS, match["produit"], label=item,
                            match_level=match["niveau"], warnings=match["alertes"])
