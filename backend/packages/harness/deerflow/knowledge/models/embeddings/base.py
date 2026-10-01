from abc import ABC, abstractmethod
from typing import List, Optional, Dict, Any, Tuple
from .embedding_config import EmbeddingConfig


class BaseEmbeddingProvider(ABC):
    """Base class cho tất cả embedding providers"""
    
    def __init__(self, config: EmbeddingConfig):
        self.config = config
        self.client = None
        self.is_initialized = False
    
    @abstractmethod
    async def initialize(self) -> None:
        """Khởi tạo provider"""
        pass
    
    @abstractmethod
    async def create_embeddings(
        self, 
        texts: List[str], 
        **kwargs
    ) -> Tuple[List[List[float]], Dict[str, Any]]:
        """Tạo embeddings cho danh sách texts"""
        pass
    
    async def create_embedding(
        self, 
        text: str, 
        **kwargs
    ) -> Tuple[List[float], Dict[str, Any]]:
        """Tạo embedding cho một text"""
        embeddings, embedding_usage = await self.create_embeddings([text], **kwargs)
        return embeddings[0], embedding_usage
    
    @abstractmethod
    async def validate_connection(self) -> bool:
        """Kiểm tra kết nối"""
        pass
    
    async def close(self) -> None:
        """Đóng kết nối"""
        if hasattr(self.client, 'close'):
            await self.client.close()
        self.is_initialized = False
    
    async def __aenter__(self):
        if not self.is_initialized:
            await self.initialize()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
    
    def _chunk_texts(self, texts: List[str], chunk_size: int) -> List[List[str]]:
        """Chia texts thành các chunks nhỏ hơn"""
        return [texts[i:i + chunk_size] for i in range(0, len(texts), chunk_size)]
    
    async def create_embeddings_batch(
        self, 
        texts: List[str], 
        batch_size: Optional[int] = None,
        **kwargs
    ) -> List[List[float]]:
        """Tạo embeddings với batch processing"""
        if not batch_size:
            batch_size = self.config.batch_size
        
        if len(texts) <= batch_size:
            return await self.create_embeddings(texts, **kwargs)
        
        # Process in batches
        all_embeddings = []
        chunks = self._chunk_texts(texts, batch_size)
        
        for chunk in chunks:
            embeddings = await self.create_embeddings(chunk, **kwargs)
            all_embeddings.extend(embeddings)
        
        return all_embeddings
