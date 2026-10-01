from abc import ABC, abstractmethod
from .reranker_config import RerankerConfig
import httpx

class BaseRerankerProvider(ABC):
    """Base class for all reranker providers"""
    
    def __init__(self, config: RerankerConfig):
        self.config = config
        self.client = None
        
    @abstractmethod
    async def initialize(self) -> None:
        """Initialize client for provider"""
        pass
    
    @abstractmethod
    async def documents_ranking(
        self, 
        query: str, 
        documents: list[str], 
        topk: int,
        **kwargs
    ) -> str:
        """Rerank documents"""
        pass
    
    @abstractmethod
    async def validate_connection(self) -> bool:
        """Kiểm tra kết nối với provider"""
        pass
    
    async def close(self) -> None:
        """Đóng kết nối client"""
        if hasattr(self.client, 'aclose'):
            await self.client.aclose()