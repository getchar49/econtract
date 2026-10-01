from enum import Enum
from typing import Optional
from pydantic import BaseModel

class RerankerProvider(str, Enum):
    COHERE = "cohere"
    LOCAL = "local"

class RerankerConfig(BaseModel):
    provider: RerankerProvider
    reranker_name: str
    api_key: Optional[str] = None
    endpoint: Optional[str] = None