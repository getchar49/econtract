from fastapi import HTTPException
from typing import Optional, Dict, Any
from .reranker import (
    BaseRerankerProvider, 
    RerankerConfig, 
    RerankerProviderFactory, 
    RerankerProvider
)

from .embeddings import (
    BaseEmbeddingProvider,
    EmbeddingConfig,
    EmbeddingProviderFactory,
    EmbeddingProvider
)


async def get_reranker_provider(
    provider: Optional[str] = None,
    reranker_name: Optional[str] = None,
    custom_config: Optional[Dict[str, Any]] = None
) -> BaseRerankerProvider:
    """Dependency to get Reranker provider"""
    
    config = RerankerConfig(
        provider=provider,
        reranker_name=reranker_name,
        api_key=custom_config.get("api_key") if custom_config else None,
        endpoint=custom_config.get("endpoint") if custom_config else None,
    )
    
    # Validate required fields (except local which doesn't need API key)
    if config.provider != RerankerProvider.LOCAL and not config.api_key:
        raise HTTPException(
            status_code=400,
            detail=f"API key is required for provider: {config.provider}"
        )
    
    if config.provider == RerankerProvider.COHERE and not config.endpoint:
        raise HTTPException(
            status_code=400,
            detail="Cohere reranking URL is required for Cohere provider"
        )
    
    # Create provider
    provider_instance = RerankerProviderFactory.create_provider(config)
    
    try:
        await provider_instance.initialize()
        
        # Validate connection
        if not await provider_instance.validate_connection():
            raise HTTPException(
                status_code=400,
                detail=f"Failed to connect to {config.provider}"
            )
        
        return provider_instance
        
    except Exception as e:
        await provider_instance.close()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to initialize {config.provider}: {str(e)}"
        )


async def get_embedding_provider(
    provider: Optional[str] = None,
    llm_name: Optional[str] = None,
    custom_config: Optional[Dict[str, Any]] = None
) -> BaseEmbeddingProvider:
    """Dependency để lấy Embedding provider"""
    
    config = EmbeddingConfig(
        provider=provider,
        llm_name=llm_name,
        api_key=custom_config.get("api_key") if custom_config else None,
        endpoint=custom_config.get("endpoint") if custom_config else None,
        api_version=custom_config.get("api_version") if custom_config else None
    )
    
    # Validate required fields (trừ local providers)
    if config.provider not in [EmbeddingProvider.OLLAMA] and not config.api_key:
        raise HTTPException(
            status_code=400,
            detail=f"API key is required for embedding provider: {config.provider}"
        )

    # Tạo provider
    provider_instance = EmbeddingProviderFactory.create_provider(config)
    
    try:
        await provider_instance.initialize()
        
        # Validate connection
        if not await provider_instance.validate_connection():
            raise HTTPException(
                status_code=400,
                detail=f"Failed to connect to embedding provider {config.provider}"
            )
        
        return provider_instance
        
    except Exception as e:
        await provider_instance.close()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to initialize embedding provider {config.provider}: {str(e)}"
        )
