import httpx
from typing import List
from .base import BaseEmbeddingProvider

class HuggingFaceEmbeddingProvider(BaseEmbeddingProvider):
    """HuggingFace Inference API Embedding Provider"""
    
    async def initialize(self) -> None:
        """Khởi tạo HuggingFace embedding client"""
        self.client = httpx.AsyncClient(
            base_url=self.config.endpoint,
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json"
            },
            timeout=self.config.timeout
        )
        self.is_initialized = True
    
    async def create_embeddings(
        self, 
        texts: List[str], 
        **kwargs
    ) -> List[List[float]]:
        """Tạo embeddings từ HuggingFace"""
        
        # HuggingFace API endpoint for the specific model
        url = f"/{self.config.llm_name}"
        
        response = await self.client.post(
            url,
            json={
                "inputs": texts,
                "options": {
                    "wait_for_model": True,
                    "use_cache": True
                },
                **kwargs
            }
        )
        
        if response.status_code != 200:
            raise Exception(f"HuggingFace API error: {response.status_code} - {response.text}")
        
        embeddings = response.json()
        
        # HuggingFace trả về format khác nhau tùy model
        if isinstance(embeddings, list) and len(embeddings) > 0:
            if isinstance(embeddings[0], list):
                # Trường hợp embeddings là list of lists
                result = embeddings
            else:
                # Trường hợp embeddings là single list cho một text
                result = [embeddings] if len(texts) == 1 else embeddings
        else:
            raise Exception(f"Unexpected response format from HuggingFace: {embeddings}")
        
        if self.config.normalize:
            result = self._normalize_embeddings(result)
        
        return result
    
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
        """Kiểm tra kết nối HuggingFace"""
        try:
            await self.create_embeddings(["test"])
            return True
        except Exception:
            return False