"""
Replace the intents stored in Weaviate with orchestrator/intents/*.yaml, and check that every
registered utterance finds its own intent (docs/PHASE17_DEPLOY_VERIFICATION.md).

    make reseed                                      # shows the plan, changes nothing
    make reseed ARGS="--apply --smoke"               # asks, then deletes, stores and checks
    make reseed ARGS="--smoke"                       # only checks what is stored now

--apply deletes the whole collection first, so running it twice does not store anything twice.
Until it has finished, the API finds no stored intent. The LLM is never called.
"""

import argparse
import sys
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # also works as `python scripts/reseed_intents.py`

from orchestrator.config import get_config  # noqa: E402
from orchestrator.eval.intent_coverage import INTENTS_DIR, THRESHOLD, measure, summarize  # noqa: E402
from orchestrator.intent_loader import IntentLoader  # noqa: E402

# v1.0.0 plus Phase 20. Change these together with the intent files.
EXPECTED_FILES, EXPECTED_INTENTS, EXPECTED_UTTERANCES = 8, 28, 149
EXPECTED_DIM = 768

# Matched another intent before Phase 16.
SMOKE_CASES = {
    "더워": "intent_temperature_down",
    "반갑습니다": "intent_hello",
    "요일": "intent_date_now",
}


class ReseedError(Exception):
    """Stops the script with exit code 1."""


def load_intents(directory: Path = INTENTS_DIR) -> list[dict[str, Any]]:
    """Every intent of the YAML files, or an error if they are not the expected set."""
    loader = IntentLoader(None, "")  # reading files needs no connection
    files = sorted(directory.glob("*.yaml"))
    intents = []
    for path in files:
        items = loader.load_from_yaml(path)
        intents += items
        print(f"  {path.name}: {len(items)} intents, "
              f"{sum(len(i['utterances']) for i in items)} utterances")
    utterances = sum(len(i["utterances"]) for i in intents)
    found = (len(files), len({i["intent_id"] for i in intents}), utterances)
    print(f"  total: {found[0]} files, {found[1]} intents, {found[2]} utterances")
    if len(intents) != found[1]:
        raise ReseedError("an intent_id is used twice")
    if found != (EXPECTED_FILES, EXPECTED_INTENTS, EXPECTED_UTTERANCES):
        raise ReseedError(f"expected {EXPECTED_FILES} files, {EXPECTED_INTENTS} intents, "
                          f"{EXPECTED_UTTERANCES} utterances")
    return intents


def connect():
    """The services the API uses, with the same settings."""
    from orchestrator.svc_embed import EmbedService
    from orchestrator.svc_vector import VectorService

    try:
        vector = VectorService()
    except Exception as e:
        raise ReseedError(
            f"Weaviate is not reachable ({type(e).__name__}). Outside the containers use "
            "VDB_HOST=http://localhost") from None
    return vector.engine, EmbedService()


def confirm(collection: str) -> bool:
    try:
        return input(f"Type the collection name ({collection}) to delete and refill it: ") == collection
    except EOFError:  # not a terminal
        return False


def reseed(loader: IntentLoader, embed, intents: list[dict[str, Any]]) -> None:
    """Runbook section 1. Everything that can fail beforehand must fail before the delete."""
    if not loader.clear_collection():
        raise ReseedError("the collection could not be deleted; nothing was stored")
    loader.create_schema(embed.embedding_dim)
    stored, failed = loader.index_all(intents, embed)
    total = loader.get_stats()["total_intents"]
    print(f"stored {stored}, failed {failed}, now in the collection: {total}")
    if (stored, failed, total) != (len(intents), 0, len(intents)):
        raise ReseedError("the collection is incomplete; run this again")


def smoke(loader: IntentLoader, engine, embed, intents: list[dict[str, Any]]) -> None:
    """The search of the API (VectorSearchEngine.search with query_text) on the stored intents."""
    stats = loader.get_stats()
    if stats["total_intents"] != len(intents):
        raise ReseedError(f"smoke: {stats['total_intents']} intents are stored, not {len(intents)}")
    try:
        result = summarize(measure(engine, embed, intents, len(intents)))
    except StopIteration:  # measure() looks for the intent among all the stored ones
        raise ReseedError("smoke: an intent of the YAML files is not stored") from None
    total = result["utterances"]
    print(f"smoke: {result['first']}/{total} first, "
          f"{result['first_and_above']}/{total} first and >= {THRESHOLD}")
    for row in result["wrong"] + result["below"]:
        print(f"  {row['utterance']}: {row['intent_id']} {row['score']} (rank {row['rank']}), "
              f"first is {row['top_intent_id']} {row['top_score']}")
    failed = result["first_and_above"] != total

    for utterance, expected in SMOKE_CASES.items():
        hits = engine.search(embed.encode(utterance), top_k=1, threshold=THRESHOLD,
                             query_text=utterance)
        found = hits[0].intent_id if hits else None
        failed |= found != expected
        print(f"smoke: {utterance} -> {found}" + ("" if found == expected else f", expected {expected}"))
    if failed:
        raise ReseedError("smoke: failed")


def run(args: argparse.Namespace) -> None:
    config = get_config().vdb  # also loads .env, which EmbedService needs
    print("intent files:")
    intents = load_intents()
    print(f"target: collection {config.collection}, dimension {EXPECTED_DIM} (the model is checked before the delete)")
    if not (args.apply or args.smoke):
        print("dry run: nothing was changed. --apply replaces the collection")
        return

    engine, embed = connect()
    loader = IntentLoader(engine.client, config.collection)
    if embed.embedding_dim != EXPECTED_DIM:
        raise ReseedError(f"the model has {embed.embedding_dim} dimensions, not {EXPECTED_DIM}; "
                          "nothing was changed")
    if args.apply:
        if not args.yes and not confirm(config.collection):
            raise ReseedError("not confirmed; nothing was changed")
        reseed(loader, embed, intents)
    if args.smoke:
        smoke(loader, engine, embed, intents)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="the default: only show the plan")
    mode.add_argument("--apply", action="store_true", help="delete the collection and store again")
    parser.add_argument("--yes", action="store_true", help="with --apply: do not ask")
    parser.add_argument("--smoke", action="store_true", help="check the stored intents")
    args = parser.parse_args(argv)
    if args.dry_run and args.smoke:
        parser.error("--smoke reads Weaviate; use it without --dry-run")
    try:
        run(args)
    except ReseedError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
