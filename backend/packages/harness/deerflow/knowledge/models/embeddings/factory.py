from typing import Dict, Type
from .base import BaseEmbeddingProvider
from .azure_openai import AzureOpenAIEmbeddingProvider
from .openai_gpt import OpenAIEmbeddingProvider
from .cohere import CohereEmbeddingProvider
from .huggingface import HuggingFaceEmbeddingProvider
from .sentence_transformers import SentenceTransformersProvider
from .ollama import OllamaEmbeddingProvider
from .embedding_config import EmbeddingProvider, EmbeddingConfig

class EmbeddingProviderFactory:
    """Factory để tạo embedding providers"""
    
    _providers: Dict[str, Type[BaseEmbeddingProvider]] = {
        EmbeddingProvider.AZURE_OPENAI.value: AzureOpenAIEmbeddingProvider,
        EmbeddingProvider.OPENAI.value: OpenAIEmbeddingProvider,
        EmbeddingProvider.COHERE.value: CohereEmbeddingProvider,
        EmbeddingProvider.HUGGINGFACE.value: HuggingFaceEmbeddingProvider,
        EmbeddingProvider.SENTENCE_TRANSFORMERS.value: SentenceTransformersProvider,
        EmbeddingProvider.OLLAMA.value: OllamaEmbeddingProvider,
    }
    
    @classmethod
    def create_provider(cls, config: EmbeddingConfig) -> BaseEmbeddingProvider:
        """Tạo embedding provider từ config"""
        provider_class = cls._providers.get(config.provider.value)
        if not provider_class:
            raise ValueError(f"Unsupported embedding provider: {config.provider}")
        
        return provider_class(config)
    
    @classmethod
    def get_supported_providers(cls) -> list[str]:
        """Lấy danh sách providers được hỗ trợ"""
        return list(cls._providers.keys())