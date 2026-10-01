from typing import Dict, Type, List
from .base import BaseRerankerProvider
from .cohere import CohereRerankerProvider
from .local import LocalRerankerProvider
from .reranker_config import RerankerConfig, RerankerProvider

class RerankerProviderFactory:
    """Factory create reranker provider"""
    
    _providers: Dict[str, Type[BaseRerankerProvider]] = {
        RerankerProvider.COHERE.value: CohereRerankerProvider,
        RerankerProvider.LOCAL.value: LocalRerankerProvider
    }
    
    @classmethod
    def create_provider(cls, config: RerankerConfig) -> RerankerProvider:
        """Create provider based on config"""
        provider_class = cls._providers.get(config.provider)
        if not provider_class:
            raise ValueError(f"Unsupported provider: {config.provider}")
        
        return provider_class(config)
    
    @classmethod
    def register_provider(
        cls, 
        provider_name: str, 
        provider_class: Type[BaseRerankerProvider]
    ) -> None:
        """Register new provider"""
        cls._providers[provider_name] = provider_class
    
    @classmethod
    def get_available_providers(cls) -> List[str]:
        """Get available providers"""
        return list(cls._providers.keys())