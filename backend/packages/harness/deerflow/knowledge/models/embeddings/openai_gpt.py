from langfuse.openai import AsyncOpenAI
from typing import List
from .base import BaseEmbeddingProvider

class OpenAIEmbeddingProvider(BaseEmbeddingProvider):
    """OpenAI Embedding Provider"""
    
    async def initialize(self) -> None:
        """Khởi tạo OpenAI embedding client"""
        self.client = AsyncOpenAI(
            api_key=self.config.api_key,
            base_url=self.config.endpoint
        )
        self.is_initialized = True
    
    async def create_embeddings(
        self, 
        texts: List[str], 
        **kwargs
    ) -> List[List[float]]:
        """Tạo embeddings từ OpenAI"""
        response = await self.client.embeddings.create(
            model=self.config.llm_name,
            input=texts,
            dimensions=self.config.dimensions,
            **kwargs
        )
        
        embeddings = [data.embedding for data in response.data]
        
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
        """Kiểm tra kết nối OpenAI"""
        try:
            await self.client.embeddings.create(
                model=self.config.llm_name,
                input=["test"]
            )
            return True
        except Exception:
            return False