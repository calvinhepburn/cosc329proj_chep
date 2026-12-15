"""Render the network structure to docs/network.png."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt
import networkx as nx

from planner.network import EDGES

POS = {
    "PriorMastery": (0, 3), "Difficulty": (1.5, 3), "Action": (3, 3), "DaysLeft": (4.5, 3),
    "Schedule": (6, 3),
    "Fatigue": (4.9, 2),
    "Mastery": (2.0, 1), "Stress": (0.4, 1),
    "SelfReport": (-0.6, 1.6), "ExamGrade": (1.5, 0),
}

# Context nodes, decision, latent, observable, target
COLORS = {
    "PriorMastery": "#cfe2f3", "Difficulty": "#cfe2f3", "DaysLeft": "#cfe2f3", "Schedule": "#cfe2f3",
    "Action": "#f9cb9c",
    "Fatigue": "#e6e6e6", "Stress": "#e6e6e6", "Mastery": "#e6e6e6",
    "SelfReport": "#d9ead3",
    "ExamGrade": "#ffe599",
}


def main():
    g = nx.DiGraph(EDGES)
    fig, ax = plt.subplots(figsize=(10, 6))
    for shape, nodes in [("s", ["Action"]), ("o", [n for n in g if n != "Action"])]:
        nx.draw_networkx_nodes(
            g, POS, nodelist=nodes, node_shape=shape, node_size=3200,
            node_color=[COLORS[n] for n in nodes], edgecolors="#444", ax=ax,
        )
    nx.draw_networkx_labels(g, POS, font_size=9, ax=ax)
    nx.draw_networkx_edges(
        g, POS, node_size=3200, arrowsize=16, connectionstyle="arc3,rad=0.0",
        edge_color="#555", ax=ax,
    )
    ax.set_title("Study planner Bayesian network (square = decision node)")
    ax.axis("off")
    fig.tight_layout()
    out = ROOT / "docs" / "network.png"
    fig.savefig(out, dpi=150)
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
