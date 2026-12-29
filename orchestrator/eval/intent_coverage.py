"""
Does every registered utterance find its own intent? Real embedding model and Weaviate
(issue #50, docs/PHASE14_PARALLEL_AND_INTENTS.md). The LLM is never called.

    WEAVIATE_TEST_URL=http://localhost:8080 PYTHONPATH=.:orchestrator \
        .venv/bin/python -m orchestrator.eval.intent_coverage --out coverage.json

--intents is what gets indexed and --queries is what gets asked, each an intent YAML file or a
directory of them. Asking the utterances of an older version shows whether removing one only hid a miss.
--probe asks the utterances of JSONL sets, to see which of them match a stored intent.

It creates its own collection and deletes it afterwards; stored intents are not touched.
"""

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Optional

import numpy as np

INTENTS_DIR = Path(__file__).resolve().parents[1] / "intents"
THRESHOLD = 0.85  # the default INTENT_THRESH


def measure(
    engine, embed, intents: list[dict[str, Any]], total: int, vector_only: bool = False
) -> list[dict[str, Any]]:
    """One row per utterance, with the rank and score of its own intent among all `total`.

    `vector_only` leaves out the comparison with the registered text, which otherwise finds
    every registered utterance and hides how well the stored vectors separate the intents.
    """
    rows = []
    for intent in intents:
        for utterance in intent["utterances"]:
            hits = engine.search(embed.encode(utterance), top_k=total, threshold=0.0,
                                 query_text=None if vector_only else utterance)
            rank = next(n for n, h in enumerate(hits, 1) if h.intent_id == intent["intent_id"])
            rows.append({
                "utterance": utterance, "intent_id": intent["intent_id"],
                "rank": rank, "score": round(hits[rank - 1].score, 4),
                "top_intent_id": hits[0].intent_id, "top_score": round(hits[0].score, 4),
                "margin": round(hits[rank - 1].score - hits[1 if rank == 1 else 0].score, 4),
            })
    return rows


def summarize(rows: list[dict[str, Any]], threshold: float = THRESHOLD) -> dict[str, Any]:
    """`wrong` would be answered by another intent; `below` is first but under the threshold."""
    first = [r for r in rows if r["rank"] == 1]
    return {
        "utterances": len(rows), "first": len(first),
        "first_and_above": sum(r["score"] >= threshold for r in first),
        "wrong": [r for r in rows if r["rank"] != 1],
        "below": [r for r in first if r["score"] < threshold],
    }


def centroid_neighbours(engine, embed, intents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """How tight each intent is, and the intent whose stored vector is nearest to its own."""
    centroids, tightness = {}, {}
    for intent in intents:
        mean = np.mean([embed.encode(u) for u in intent["utterances"]], axis=0)
        tightness[intent["intent_id"]] = float(np.linalg.norm(mean))
        centroids[intent["intent_id"]] = mean
    rows = []
    for intent_id, vector in centroids.items():
        nearest = next(h for h in engine.search(vector, top_k=2) if h.intent_id != intent_id)
        rows.append({"intent_id": intent_id, "mean_norm": round(tightness[intent_id], 4),
                     "nearest": nearest.intent_id, "nearest_score": round(nearest.score, 4)})
    return rows


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--intents", type=Path, default=INTENTS_DIR)
    parser.add_argument("--queries", type=Path, help="default: the same as --intents")
    parser.add_argument("--probe", type=Path, nargs="*", default=[], help="JSONL sets")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    url = os.getenv("WEAVIATE_TEST_URL", "").rstrip("/")
    if not url:
        print("Skipped: WEAVIATE_TEST_URL is not set", file=sys.stderr)
        return 0

    from orchestrator.intent_loader import IntentLoader
    from orchestrator.svc_embed import EmbedService
    from orchestrator.vector_search import VectorSearchEngine

    host, port = url.rsplit(":", 1)
    embed = EmbedService()
    engine = VectorSearchEngine(host, int(port), f"intents_coverage_{uuid.uuid4().hex}")
    loader = IntentLoader(engine.client, engine.collection)

    def load(path: Path) -> list[dict[str, Any]]:
        files = sorted(path.glob("*.yaml")) if path.is_dir() else [path]
        return [i for file in files for i in loader.load_from_yaml(file)]

    intents = load(args.intents)
    queries = load(args.queries) if args.queries else intents
    try:
        loader.create_schema(embed.embedding_dim)
        if loader.index_all(intents, embed) != (len(intents), 0):
            raise RuntimeError("not every intent was stored")
        rows = measure(engine, embed, queries, len(intents))
        vectors = summarize(measure(engine, embed, queries, len(intents), vector_only=True))
        report = {
            "model": embed.model_name, "threshold": THRESHOLD, "intents": len(intents),
            **summarize(rows), "neighbours": centroid_neighbours(engine, embed, intents),
            "vector_only": vectors, "rows": rows, "probes": {},
        }
        for path in args.probe:
            matches = []
            lines = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]
            for line in lines:
                hits = engine.search(embed.encode(line["utterance"]), top_k=1, threshold=0.0,
                                     query_text=line["utterance"])
                matches.append({"utterance": line["utterance"], "top_intent_id": hits[0].intent_id,
                                "top_score": round(hits[0].score, 4)})
            report["probes"][path.name] = matches
    finally:
        loader.clear_collection()

    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(f"{report['utterances']} utterances: {report['first']} first, "
          f"{report['first_and_above']} first and >= {THRESHOLD}")
    for name in ("wrong", "below"):
        for r in report[name]:
            print(f"{name}: {r['utterance']} | {r['intent_id']} {r['score']} (rank {r['rank']}) | "
                  f"{r['top_intent_id']} {r['top_score']}")
    print(f"vectors only: {vectors['first']} first, "
          f"{vectors['first_and_above']} first and >= {THRESHOLD}, "
          f"wrong {[r['utterance'] for r in vectors['wrong']]}, "
          f"below {[r['utterance'] for r in vectors['below']]}")
    for name, matches in report["probes"].items():
        above = [m for m in matches if m["top_score"] >= THRESHOLD]
        print(f"probe {name}: {len(above)} of {len(matches)} match a stored intent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
