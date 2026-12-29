# Embedding Service Documentation

## Overview

The Embedding Service provides semantic text embedding functionality using sentence-transformers. It converts text into dense vector representations that can be used for similarity search, semantic search, and other NLP tasks.

## Features

- 🚀 **Local Execution**: No external API calls, runs entirely on your infrastructure
- 🌏 **Multi-language Support**: Supports Korean, English, and 50+ languages
- 📊 **Normalized Embeddings**: Unit-normalized vectors for cosine similarity
- ⚡ **Batch Processing**: Efficient batch encoding for multiple texts
- 🎯 **Configurable**: Environment-based configuration for flexibility
- 🔧 **Simple API**: Easy-to-use methods for common embedding tasks

## Installation

### Dependencies

```bash
pip install sentence-transformers==3.* numpy==2.*
```

### Model Download

The service will automatically download the specified model on first use:

```python
from orchestrator.svc_embed import EmbedService

# First initialization downloads the model (one-time)
service = EmbedService()
```

Default model: `jhgan/ko-sroberta-multitask` (~500MB)

## Configuration

Configure the service using environment variables:

```bash
# Model selection (default: jhgan/ko-sroberta-multitask)
export EMB_MODEL_NAME="jhgan/ko-sroberta-multitask"

# Normalization (default: true)
export EMB_NORMALIZE="true"

# Device (default: cpu)
export EMB_DEVICE="cpu"  # or "cuda" for GPU
```

### Available Models

| Model | Language | Dim | Use Case |
|-------|----------|-----|----------|
| `jhgan/ko-sroberta-multitask` | Korean | 768 | Korean semantic search (default) |
| `sentence-transformers/all-MiniLM-L6-v2` | English | 384 | English, fast |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 50+ | 384 | Multilingual |
| `intfloat/multilingual-e5-large` | 100+ | 1024 | High quality, multilingual |

## Usage

### Basic Usage

```python
from orchestrator.svc_embed import EmbedService

# Initialize service
service = EmbedService()

# Encode single text
embedding = service.encode("안녕하세요")
print(f"Embedding shape: {embedding.shape}")  # (768,)

# Encode multiple texts
texts = ["첫 번째 문서", "두 번째 문서", "세 번째 문서"]
embeddings = service.encode(texts)
print(f"Embeddings shape: {embeddings.shape}")  # (3, 768)
```

### Batch Processing

```python
# Efficient batch encoding
documents = [f"문서 {i}" for i in range(100)]
embeddings = service.encode_batch(
    documents,
    batch_size=32,  # Process 32 at a time
    show_progress=True  # Show progress bar
)
```

### Similarity Calculation

```python
# Calculate semantic similarity
similarity = service.similarity(
    "오늘 날씨가 어때요?",
    "오늘은 맑고 화창합니다"
)
print(f"Similarity: {similarity:.3f}")  # 0.750 (example)
```

### Service Information

```python
# Get service configuration
info = service.get_info()
print(info)
# {
#     'model_name': 'jhgan/ko-sroberta-multitask',
#     'embedding_dim': 768,
#     'normalize': True,
#     'device': 'cpu',
#     'max_seq_length': 512
# }
```

## API Reference

### EmbedService

Main embedding service class.

#### `__init__()`

Initialize the embedding service.

**Environment Variables:**
- `EMB_MODEL_NAME`: Model to use (default: "jhgan/ko-sroberta-multitask")
- `EMB_NORMALIZE`: Normalize embeddings (default: "true")
- `EMB_DEVICE`: Device ("cpu" or "cuda", default: "cpu")

#### `encode(text, normalize=None, show_progress=False)`

Encode text into embedding vector(s).

**Parameters:**
- `text` (str | List[str]): Text or list of texts to encode
- `normalize` (bool, optional): Override normalization setting
- `show_progress` (bool): Show progress bar for batch processing

**Returns:**
- `np.ndarray`: Embedding vector (1D) or matrix (2D for batches)

**Raises:**
- `ValueError`: If text is empty
- `TypeError`: If text is not string or list

**Example:**
```python
# Single text
emb = service.encode("텍스트")  # shape: (768,)

# Multiple texts
embs = service.encode(["텍스트 1", "텍스트 2"])  # shape: (2, 768)

# Disable normalization for this call
emb = service.encode("텍스트", normalize=False)
```

#### `encode_batch(texts, batch_size=32, normalize=None, show_progress=False)`

Encode multiple texts in batches.

**Parameters:**
- `texts` (List[str]): List of texts to encode
- `batch_size` (int): Texts per batch (default: 32)
- `normalize` (bool, optional): Override normalization
- `show_progress` (bool): Show progress bar

**Returns:**
- `List[np.ndarray]`: List of embedding vectors

**Example:**
```python
docs = ["문서 1", "문서 2", ..., "문서 100"]
embeddings = service.encode_batch(
    docs,
    batch_size=16,
    show_progress=True
)
```

#### `similarity(text1, text2)`

Calculate cosine similarity between two texts.

**Parameters:**
- `text1` (str): First text
- `text2` (str): Second text

**Returns:**
- `float`: Similarity score between -1 and 1 (higher = more similar)

**Example:**
```python
score = service.similarity("질문", "답변")
if score > 0.7:
    print("High semantic similarity")
```

#### `get_info()`

Get service configuration information.

**Returns:**
- `dict`: Configuration dictionary with model details

#### `embed(text)` (Legacy)

Legacy method for backward compatibility. Alias for `encode()`.

## Use Cases

### 1. Semantic Search

```python
from orchestrator.svc_embed import EmbedService
import numpy as np

service = EmbedService()

# Index documents
documents = [
    "파이썬 프로그래밍 기초",
    "자바스크립트 웹 개발",
    "데이터 과학 입문",
    "머신러닝 실전"
]
doc_embeddings = service.encode_batch(documents)

# Search query
query = "프로그래밍 배우기"
query_emb = service.encode(query)

# Calculate similarities
similarities = np.dot(doc_embeddings, query_emb)
best_match_idx = np.argmax(similarities)

print(f"Best match: {documents[best_match_idx]}")
print(f"Similarity: {similarities[best_match_idx]:.3f}")
```

### 2. Duplicate Detection

```python
# Find duplicate or similar documents
threshold = 0.85

for i in range(len(documents)):
    for j in range(i + 1, len(documents)):
        sim = service.similarity(documents[i], documents[j])
        if sim > threshold:
            print(f"Similar docs: {documents[i]} ≈ {documents[j]} ({sim:.3f})")
```

### 3. Clustering

```python
from sklearn.cluster import KMeans

# Embed documents
embeddings = service.encode_batch(documents)

# Cluster
kmeans = KMeans(n_clusters=3)
clusters = kmeans.fit_predict(embeddings)

# Group by cluster
for cluster_id in range(3):
    cluster_docs = [doc for doc, c in zip(documents, clusters) if c == cluster_id]
    print(f"Cluster {cluster_id}: {cluster_docs}")
```

### 4. Question Answering

```python
# Knowledge base
qa_pairs = [
    {"q": "파이썬이란?", "a": "파이썬은 프로그래밍 언어입니다"},
    {"q": "인공지능이란?", "a": "AI는 기계의 지능을 의미합니다"},
]

# Embed questions
questions = [pair["q"] for pair in qa_pairs]
q_embeddings = service.encode_batch(questions)

# User query
user_query = "AI에 대해 알려줘"
query_emb = service.encode(user_query)

# Find best match
similarities = np.dot(q_embeddings, query_emb)
best_idx = np.argmax(similarities)

print(f"Answer: {qa_pairs[best_idx]['a']}")
```

## Performance

### Benchmarks

Tested on: MacBook Pro M1, 16GB RAM

| Operation | Batch Size | Time | Throughput |
|-----------|-----------|------|------------|
| Single encode | 1 | ~50ms | 20 texts/sec |
| Batch encode | 32 | ~400ms | 80 texts/sec |
| Similarity | 1 pair | ~100ms | 10 pairs/sec |

### Optimization Tips

1. **Use Batch Processing**: 3-4x faster than individual encoding
   ```python
   # ❌ Slow
   for text in texts:
       emb = service.encode(text)

   # ✅ Fast
   embs = service.encode_batch(texts, batch_size=32)
   ```

2. **GPU Acceleration**: Use CUDA for large-scale processing
   ```bash
   export EMB_DEVICE="cuda"
   ```

3. **Model Selection**: Smaller models are faster
   ```bash
   # Fast (384 dim)
   export EMB_MODEL_NAME="sentence-transformers/all-MiniLM-L6-v2"

   # Quality (768 dim)
   export EMB_MODEL_NAME="jhgan/ko-sroberta-multitask"
   ```

4. **Normalization**: Enable for similarity tasks (default)
   ```python
   service = EmbedService()  # normalize=True by default
   ```

## Troubleshooting

### Model Download Issues

**Problem**: Model download fails or is too slow

**Solution**:
```python
# Pre-download model
from sentence_transformers import SentenceTransformer
model = SentenceTransformer('jhgan/ko-sroberta-multitask')

# Or use local path
export EMB_MODEL_NAME="/path/to/local/model"
```

### Memory Issues

**Problem**: Out of memory with large batches

**Solution**:
```python
# Reduce batch size
embeddings = service.encode_batch(texts, batch_size=8)

# Or use smaller model
export EMB_MODEL_NAME="sentence-transformers/all-MiniLM-L6-v2"
```

### CUDA Errors

**Problem**: CUDA out of memory or not available

**Solution**:
```bash
# Use CPU instead
export EMB_DEVICE="cpu"

# Or reduce batch size for GPU
```

### Slow Performance

**Problem**: Encoding is slower than expected

**Solutions**:
1. Use GPU if available
2. Increase batch size (if memory allows)
3. Use smaller/faster model
4. Check CPU usage (ensure not throttled)

## Integration Examples

### With FastAPI

```python
from fastapi import FastAPI
from orchestrator.svc_embed import EmbedService

app = FastAPI()
service = EmbedService()

@app.post("/embed")
async def embed_text(text: str):
    embedding = service.encode(text)
    return {
        "embedding": embedding.tolist(),
        "dimension": len(embedding)
    }

@app.post("/similarity")
async def calculate_similarity(text1: str, text2: str):
    score = service.similarity(text1, text2)
    return {"similarity": score}
```

### With Weaviate Vector Database

```python
import weaviate
from orchestrator.svc_embed import EmbedService

client = weaviate.Client("http://localhost:8080")
embed_service = EmbedService()

# Add document with embedding
text = "문서 내용"
embedding = embed_service.encode(text)

client.data_object.create(
    {
        "text": text,
    },
    "Document",
    vector=embedding.tolist()
)

# Search
query = "검색 쿼리"
query_emb = embed_service.encode(query)

results = client.query.get("Document", ["text"]).with_near_vector({
    "vector": query_emb.tolist()
}).with_limit(5).do()
```

## Testing

Run the test suite:

```bash
# Install test dependencies
pip install pytest pytest-cov

# Run tests
pytest tests/test_embedding.py -v

# With coverage
pytest tests/test_embedding.py --cov=svc_embed --cov-report=term
```

Expected output:
```
======================== test session starts =========================
collected 40 items

tests/test_embedding.py::TestEmbedServiceInit::test_init_default_config PASSED
tests/test_embedding.py::TestSingleTextEncoding::test_encode_korean_text PASSED
...
======================== 40 passed in 2.34s ==========================

Coverage: 95%+ expected
```

## Best Practices

1. **Normalize for Similarity**: Always use normalized embeddings for cosine similarity
2. **Batch Processing**: Use `encode_batch()` for multiple texts
3. **Model Selection**: Choose model based on language and quality requirements
4. **Caching**: Cache embeddings for frequently accessed texts
5. **Dimension Awareness**: Ensure downstream systems match embedding dimension

## References

- [sentence-transformers Documentation](https://www.sbert.net/)
- [Hugging Face Models](https://huggingface.co/models?library=sentence-transformers)
- [Cosine Similarity](https://en.wikipedia.org/wiki/Cosine_similarity)
- [Semantic Search](https://www.sbert.net/examples/applications/semantic-search/README.html)

## License

This implementation uses sentence-transformers library under Apache 2.0 license.
