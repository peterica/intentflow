"""
Intent Loader Module for IntentFlow

Handles loading intent definitions from YAML files and indexing them
into the Weaviate vector database.
"""

import json
import yaml
import numpy as np
import weaviate
from pathlib import Path
from typing import List, Dict, Optional
import logging

from orchestrator.vector_search import stored_class_name

logger = logging.getLogger(__name__)


class IntentLoader:
    """
    Loads intent definitions from YAML and indexes them into Weaviate.
    """

    def __init__(self, weaviate_client: weaviate.Client, collection: str):
        """
        Initialize intent loader.

        Args:
            weaviate_client: Connected Weaviate client
            collection: Collection/class name to load intents into
        """
        self.client = weaviate_client
        self.collection = collection

    def load_from_yaml(self, yaml_path: Path) -> List[Dict]:
        """
        Load intent definitions from YAML file.

        Args:
            yaml_path: Path to YAML file

        Returns:
            List of intent dictionaries

        Raises:
            FileNotFoundError: If YAML file doesn't exist
            yaml.YAMLError: If YAML parsing fails
        """
        if not yaml_path.exists():
            raise FileNotFoundError(f"Intent YAML not found: {yaml_path}")

        try:
            with open(yaml_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)

            if not isinstance(data, dict) or 'items' not in data:
                raise ValueError("Invalid YAML format: missing 'items' key")

            intents = data['items']
            logger.info(f"Loaded {len(intents)} intents from {yaml_path}")
            return intents

        except yaml.YAMLError as e:
            logger.error(f"Failed to parse YAML: {e}")
            raise

    def create_schema(self, embedding_dim: int = 384) -> None:
        """
        Create Weaviate schema for intents collection.

        Args:
            embedding_dim: Dimension of embedding vectors

        Raises:
            RuntimeError: If schema creation fails
        """
        try:
            # Check if class already exists
            try:
                existing_schema = self.client.schema.get(self.collection)
                if existing_schema:
                    logger.info(f"Collection '{self.collection}' already exists")
                    return
            except:
                pass  # Class doesn't exist, proceed to create

            # Define schema
            class_obj = {
                "class": self.collection,
                "description": "Intent definitions with utterances and responses",
                "vectorizer": "none",  # We provide vectors manually
                "properties": [
                    {
                        "name": "intent_id",
                        "dataType": ["text"],
                        "description": "Unique intent identifier"
                    },
                    {
                        "name": "utterances",
                        "dataType": ["text[]"],
                        "description": "Example utterances for this intent"
                    },
                    {
                        "name": "reply_template",
                        "dataType": ["text"],
                        "description": "Response template"
                    },
                    {
                        "name": "action",
                        # Free-form dict: an "object" property would need
                        # every nested key declared up front.
                        "dataType": ["text"],
                        "description": "Optional action configuration (JSON)"
                    }
                ]
            }

            self.client.schema.create_class(class_obj)
            logger.info(f"Created schema for collection '{self.collection}'")

        except Exception as e:
            logger.error(f"Schema creation failed: {e}")
            raise RuntimeError(f"Failed to create schema: {e}")

    def index_intent(
        self,
        intent: Dict,
        embedder,
        use_avg_embedding: bool = True
    ) -> bool:
        """
        Index a single intent into Weaviate.

        Args:
            intent: Intent dictionary with structure:
                {
                    "intent_id": str,
                    "utterances": List[str],
                    "reply_template": str,
                    "action": Optional[Dict]
                }
            embedder: Embedding service to encode utterances
            use_avg_embedding: If True, use average of utterance embeddings

        Returns:
            True if successful, False otherwise
        """
        try:
            intent_id = intent.get("intent_id")
            utterances = intent.get("utterances", [])
            reply_template = intent.get("reply_template", "")
            action = intent.get("action")

            if not intent_id or not utterances:
                logger.warning(f"Skipping invalid intent: {intent}")
                return False

            # Compute embedding vector
            if use_avg_embedding:
                # Average embeddings of all utterances
                vectors = []
                for utt in utterances:
                    vec = embedder.encode(utt)
                    vectors.append(vec)

                # Average and normalize
                avg_vec = np.mean(vectors, axis=0)
                avg_vec = avg_vec / (np.linalg.norm(avg_vec) + 1e-8)
                embedding = avg_vec.tolist()
            else:
                # Use first utterance only
                embedding = embedder.encode(utterances[0]).tolist()

            # Prepare data object
            data_object = {
                "intent_id": intent_id,
                "utterances": utterances,
                "reply_template": reply_template,
                "action": (
                    None if action is None
                    else json.dumps(action, ensure_ascii=False)
                )
            }

            # Add to Weaviate with vector
            self.client.data_object.create(
                data_object=data_object,
                class_name=self.collection,
                vector=embedding
            )

            logger.debug(f"Indexed intent: {intent_id}")
            return True

        except Exception as e:
            logger.error(f"Failed to index intent {intent.get('intent_id')}: {e}")
            return False

    def index_all(
        self,
        intents: List[Dict],
        embedder,
        batch_size: int = 100
    ) -> tuple[int, int]:
        """
        Index multiple intents in batch.

        Args:
            intents: List of intent dictionaries
            embedder: Embedding service
            batch_size: Number of intents per batch

        Returns:
            Tuple of (successful_count, failed_count)
        """
        success = 0
        failed = 0

        for i, intent in enumerate(intents):
            if self.index_intent(intent, embedder):
                success += 1
            else:
                failed += 1

            if (i + 1) % batch_size == 0:
                logger.info(f"Indexed {i + 1}/{len(intents)} intents")

        logger.info(
            f"Indexing complete: {success} successful, {failed} failed"
        )
        return success, failed

    def clear_collection(self) -> bool:
        """
        Clear all objects from the collection.

        Returns:
            True if successful, False otherwise
        """
        try:
            # Delete all objects by deleting and recreating class
            self.client.schema.delete_class(self.collection)
            logger.info(f"Cleared collection '{self.collection}'")
            return True

        except Exception as e:
            logger.error(f"Failed to clear collection: {e}")
            return False

    def get_stats(self) -> Dict:
        """
        Get statistics about indexed intents.

        Returns:
            Dictionary with stats:
            {
                "total_intents": int,
                "collection": str
            }
        """
        try:
            # Query for count
            response = (
                self.client.query
                .aggregate(self.collection)
                .with_meta_count()
                .do()
            )

            count = response.get("data", {}).get("Aggregate", {}).get(
                stored_class_name(self.collection), [{}]
            )[0].get("meta", {}).get("count", 0)

            return {
                "total_intents": count,
                "collection": self.collection
            }

        except Exception as e:
            logger.error(f"Failed to get stats: {e}")
            return {
                "total_intents": 0,
                "collection": self.collection,
                "error": str(e)
            }
