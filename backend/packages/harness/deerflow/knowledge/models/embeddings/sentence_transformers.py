from typing import List, Optional, Dict, Any, Tuple
from .base import BaseEmbeddingProvider
from .embedding_config import EmbeddingConfig

class SentenceTransformersProvider(BaseEmbeddingProvider):
    """Sentence Transformers Embedding Provider (local, sync)"""
    def __init__(self, config: EmbeddingConfig):
        super().__init__(config)
        self.model_name = config.llm_name or "VoVanPhuc/sup-SimCSE-VietNamese-phobert-base"
        self.model = None

    async def initialize(self) -> None:
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(self.model_name)
        self.is_initialized = True

    async def create_embeddings(
        self,
        texts: List[str],
        **kwargs
    ) -> Tuple[List[List[float]], Dict[str, Any]]:
        if self.model is None:
            raise RuntimeError("Model not initialized. Call initialize() first.")
        embeddings = self.model.encode(texts, convert_to_numpy=True, normalize_embeddings=self.config.normalize).tolist()
        return embeddings, {}

    async def validate_connection(self) -> bool:
        try:
            _ = self.model.encode(["test"])
            return True
        except Exception:
            return False 