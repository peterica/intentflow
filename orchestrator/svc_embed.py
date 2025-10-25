import onnxruntime as ort
import numpy as np
import os

class EmbedService:
    def __init__(self):
        self.path = os.getenv("EMB_MODEL_PATH","/models/bge-small-ko.onnx")
        self.sess = ort.InferenceSession(self.path, providers=["CPUExecutionProvider"])
        self.dim = int(os.getenv("EMB_DIM","384"))

    def encode(self, text: str) -> np.ndarray:
        # TODO: 실제 토크나이즈/전처리. 여기선 임시 더미 벡터.
        vec = np.random.rand(self.dim).astype(np.float32)
        return vec / (np.linalg.norm(vec) + 1e-8)
