#!/usr/bin/env python3
"""
Script to load intent definitions into Weaviate vector database.
"""

import os
import sys
from pathlib import Path

# Add orchestrator directory to path
sys.path.insert(0, str(Path(__file__).parent))

from intent_loader import IntentLoader
from svc_embed import EmbedService
import weaviate
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main():
    # Configuration from environment
    vdb_host = os.getenv("VDB_HOST", "http://localhost")
    vdb_port = os.getenv("VDB_PORT", "8080")
    collection = os.getenv("VDB_COLLECTION", "intents")
    intents_path = Path(os.getenv("INTENTS_PATH", "/intents"))

    # Connect to Weaviate
    logger.info(f"Connecting to Weaviate at {vdb_host}:{vdb_port}")
    client = weaviate.Client(url=f"{vdb_host}:{vdb_port}")

    # Check connection
    if not client.is_ready():
        logger.error("Weaviate is not ready")
        sys.exit(1)

    logger.info("Weaviate connection established")

    # Initialize services
    embedder = EmbedService()
    loader = IntentLoader(client, collection)

    # Create schema
    logger.info("Creating/checking schema...")
    loader.create_schema(embedding_dim=embedder.embedding_dim)

    # Find intent YAML files
    yaml_files = list(intents_path.glob("*.yaml")) + list(intents_path.glob("*.yml"))

    if not yaml_files:
        logger.warning(f"No YAML files found in {intents_path}")
        sys.exit(0)

    logger.info(f"Found {len(yaml_files)} YAML files")

    # Load and index all intents
    all_intents = []
    for yaml_file in yaml_files:
        try:
            intents = loader.load_from_yaml(yaml_file)
            all_intents.extend(intents)
            logger.info(f"Loaded {len(intents)} intents from {yaml_file.name}")
        except Exception as e:
            logger.error(f"Failed to load {yaml_file}: {e}")

    if not all_intents:
        logger.warning("No intents to index")
        sys.exit(0)

    # Index all intents
    logger.info(f"Indexing {len(all_intents)} intents...")
    success, failed = loader.index_all(all_intents, embedder)

    # Get stats
    stats = loader.get_stats()
    logger.info(f"Final stats: {stats}")

    logger.info("Intent loading complete!")
    logger.info(f"  Total indexed: {success}")
    logger.info(f"  Failed: {failed}")


if __name__ == "__main__":
    main()
