"""
Embedding Service using Sentence Transformers

This module provides text embedding functionality using sentence-transformers,
which creates semantic vector representations of text for similarity search.

Features:
- Local model execution (no API calls)
- Multi-language support (Korean, English)
- Normalized embeddings for cosine similarity
- Configurable model selection
- Batch processing support
"""

import os
import time
from typing import List, Union, Optional, Dict, Any

import numpy as np
from sentence_transformers import SentenceTransformer


class EmbedService:
    """
    Text embedding service using sentence-transformers.

    Attributes:
        model_name: Name of the sentence-transformers model
        model: Loaded SentenceTransformer model
        embedding_dim: Dimension of the embedding vectors
        normalize: Whether to normalize embeddings
    """

    def __init__(self):
        """
        Initialize embedding service with sentence-transformers.

        Environment Variables:
            EMB_MODEL_NAME: Model name (default: "jhgan/ko-sroberta-multitask")
            EMB_NORMALIZE: Normalize embeddings (default: "true")
            EMB_DEVICE: Device to use ("cpu" or "cuda", default: "cpu")
        """
        self.model_name = os.getenv(
            "EMB_MODEL_NAME",
            "jhgan/ko-sroberta-multitask"  # Korean-optimized model
        )
        self.normalize = os.getenv("EMB_NORMALIZE", "true").lower() == "true"
        self.device = os.getenv("EMB_DEVICE", "cpu")

        # Load model
        self.model = SentenceTransformer(self.model_name, device=self.device)

        # Get embedding dimension from model
        self.embedding_dim = self.model.get_sentence_embedding_dimension()

    def encode(
        self,
        text: Union[str, List[str]],
        normalize: Optional[bool] = None,
        show_progress: bool = False
    ) -> Union[np.ndarray, List[np.ndarray]]:
        """
        Encode text into embedding vector(s).

        Args:
            text: Single text string or list of texts
            normalize: Override normalization setting (None uses default)
            show_progress: Show progress bar for batch processing

        Returns:
            - Single embedding (np.ndarray) if text is string
            - List of embeddings if text is list

        Raises:
            ValueError: If text is empty
        """
        # Validate input
        if isinstance(text, str):
            if not text or not text.strip():
                raise ValueError("Text cannot be empty")
        elif isinstance(text, list):
            if not text or all(not t or not t.strip() for t in text):
                raise ValueError("Text list cannot be empty")
        else:
            raise TypeError("Text must be string or list of strings")

        # Determine normalization
        do_normalize = normalize if normalize is not None else self.normalize

        # Encode
        embeddings = self.model.encode(
            text,
            normalize_embeddings=do_normalize,
            show_progress_bar=show_progress,
            convert_to_numpy=True
        )

        return embeddings

    def encode_batch(
        self,
        texts: List[str],
        batch_size: int = 32,
        normalize: Optional[bool] = None,
        show_progress: bool = False
    ) -> List[np.ndarray]:
        """
        Encode multiple texts in batches for efficiency.

        Args:
            texts: List of text strings
            batch_size: Number of texts to process per batch
            normalize: Override normalization setting
            show_progress: Show progress bar

        Returns:
            List of embedding vectors

        Raises:
            ValueError: If texts is empty
        """
        if not texts:
            raise ValueError("Texts list cannot be empty")

        do_normalize = normalize if normalize is not None else self.normalize

        embeddings = self.model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=do_normalize,
            show_progress_bar=show_progress,
            convert_to_numpy=True
        )

        return embeddings

    def similarity(
        self,
        text1: str,
        text2: str
    ) -> float:
        """
        Calculate cosine similarity between two texts.

        Args:
            text1: First text
            text2: Second text

        Returns:
            Similarity score between -1 and 1 (higher is more similar)
        """
        # Encode both texts (always normalize for similarity)
        emb1 = self.encode(text1, normalize=True)
        emb2 = self.encode(text2, normalize=True)

        # Calculate cosine similarity
        similarity = np.dot(emb1, emb2)

        return float(similarity)

    def get_info(self) -> Dict[str, Any]:
        """
        Get information about the embedding service.

        Returns:
            Dictionary with model information
        """
        return {
            "model_name": self.model_name,
            "embedding_dim": self.embedding_dim,
            "normalize": self.normalize,
            "device": self.device,
            "max_seq_length": self.model.max_seq_length
        }

    # Legacy compatibility method
    def embed(self, text: str) -> np.ndarray:
        """
        Legacy method for backward compatibility.
        Alias for encode() with single text.

        Args:
            text: Text to embed

        Returns:
            Embedding vector
        """
        return self.encode(text)
