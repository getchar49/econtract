import cohere
from typing import List, Optional, Dict, Any, Union
from .base import BaseEmbeddingProvider

class CohereEmbeddingProvider(BaseEmbeddingProvider):
    """Cohere Embedding Provider"""
    
    async def initialize(self) -> None:
        """Khởi tạo Cohere embedding client"""
        self.client = cohere.AsyncClient(
            api_key=self.config.api_key,
            base_url=self.config.endpoint
        )
        self.is_initialized = True
    
    async def create_embeddings(
        self, 
        texts: List[str], 
        **kwargs
    ) -> List[List[float]]:
        """Tạo embeddings từ Cohere"""
        response = await self.client.embed(
            model=self.config.llm_name,
            texts=texts,
            input_type="search_document",  # hoặc "search_query", "classification"
            **kwargs
        )
        
        embeddings = response.embeddings
        
        if self.config.normalize:
            embeddings = self._normalize_embeddings(embeddings)
        
        return embeddings
    
    def _normalize_embeddings(self, embeddings: List[List[float]]) -> List[List[float]]:
        """Normalize embeddings to unit vectors"""
        import numpy as np
        normalized = []
        for embedding in embeddings:
            arr = np.array(embedding)
            norm = np.linalg.norm(arr)
            if norm > 0:
                normalized.append((arr / norm).tolist())
            else:
                normalized.append(embedding)
        return normalized
    
    async def validate_connection(self) -> bool:
        """Kiểm tra kết nối Cohere"""
        try:
            await self.client.embed(
                model=self.config.llm_name,
                texts=["test"]
            )
            return True
        except Exception:
            return False