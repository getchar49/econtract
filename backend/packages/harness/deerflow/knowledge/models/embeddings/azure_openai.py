from langfuse.openai import AsyncAzureOpenAI
import httpx
from typing import List, Optional, Dict, Any, Union, Tuple
from .base import BaseEmbeddingProvider

class AzureOpenAIEmbeddingProvider(BaseEmbeddingProvider):
    """Azure OpenAI Embedding Provider"""
    
    async def initialize(self) -> None:
        """Khởi tạo Azure OpenAI embedding client"""
        self.client = AsyncAzureOpenAI(
            api_key=self.config.api_key,
            azure_endpoint=self.config.endpoint,
            api_version=self.config.api_version,
            http_client=httpx.AsyncClient(verify=False)
        )
        self.is_initialized = True
    
    async def create_embeddings(
        self, 
        texts: List[str], 
        **kwargs
    ) -> Tuple[List[List[float]], Dict[str, Any]]:
        """Tạo embeddings từ Azure OpenAI"""
        response = await self.client.embeddings.create(
            model=self.config.llm_name,
            input=texts,
            # dimensions=self.config.dimensions,
            **kwargs
        )
        
        embeddings = [data.embedding for data in response.data]
        embeddings_usage = response.usage.model_dump()
        
        if self.config.normalize:
            embeddings = self._normalize_embeddings(embeddings)
        
        return embeddings, embeddings_usage

    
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
        """Kiểm tra kết nối Azure OpenAI"""
        try:
            await self.client.embeddings.create(
                model=self.config.llm_name,
                input=["test"],
                # dimensions=self.config.dimensions
            )
            return True
        except Exception:
            return False