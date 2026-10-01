from enum import Enum
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field

class EmbeddingProvider(Enum):
    AZURE_OPENAI = "azure_openai"
    OPENAI = "openai"
    COHERE = "cohere"
    HUGGINGFACE = "huggingface"
    SENTENCE_TRANSFORMERS = "sentence_transformers"
    OLLAMA = "ollama"
    

class EmbeddingConfig(BaseModel):
    provider: EmbeddingProvider
    llm_name: str
    api_key: Optional[str] = None
    endpoint: Optional[str] = None
    api_version: Optional[str] = None
    max_input_tokens: int = Field(default=8192, description="Maximum input tokens")
    batch_size: int = Field(default=100, description="Batch size for processing")
    timeout: int = Field(default=60, description="Request timeout in seconds")
    dimensions: Optional[int] = None
    normalize: bool = Field(default=True, description="Normalize embeddings")
    extra_params: Dict[str, Any] = Field(default_factory=dict)