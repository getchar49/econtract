from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, AsyncGenerator
import os
import httpx
import cohere

from .base import BaseRerankerProvider

class LocalRerankerProvider(BaseRerankerProvider):
    """Local Reranker Provider"""
        
    async def initialize(self) -> None:
        """Initialize Local client"""

        self.base_url = self.config.endpoint  # Ví dụ: "http://localhost:8000"
        self.reranker_name = self.config.reranker_name 
        self.without_proxy = os.getenv("WITHOUT_PROXY_RERANKER", "true").lower() == "true"
        
        # Configure httpx client settings
        # Note: httpx uses trust_env to control proxy behavior
        # trust_env=False disables all environment proxy settings
        if self.without_proxy:
            # Disable proxy for this client
            self.http_config = {
                "trust_env": False
            }
        else:
            # Use environment proxy settings
            self.http_config = {
                "trust_env": True
            }
        
        self.client = "initialized"
    
    async def documents_ranking(
        self, 
        query: str, 
        documents: list[str], 
        topk: int,
        **kwargs
    ) -> str:
        """Rerank documents"""
        # Prepare the request payload
        payload = {
            "model": self.reranker_name,
            "query": query,
            "documents": documents,
            "top_n": topk,
        }
        
        # Make HTTP request to local reranker service with proxy configuration
        async with httpx.AsyncClient(**self.http_config) as client:
            response = await client.post(
                f"{self.base_url}/rerank",
                json=payload,
                headers={"Content-Type": "application/json"}
            )
            response.raise_for_status()
            result = response.json()
        
        # Extract indices from response
        result_rerank = []
        for doc in result["results"]:
            if doc.get("relevance_score", 1) > 0.5:
                result_rerank.append(doc["index"])
        if result_rerank == []:
            result_rerank = [doc["index"] for doc in result["results"]]
        return result_rerank
    
    async def validate_connection(self) -> bool:
        """Validate connection to Local Reranker"""
        try:
            async with httpx.AsyncClient(**self.http_config) as client:
                response = await client.post(
                    f"{self.base_url}/rerank",
                    json={
                        "model": self.reranker_name, 
                        "query": "test", 
                        "documents": ["test"], 
                        "top_n": 1
                    },
                    headers={"Content-Type": "application/json"}
                )
                response.raise_for_status()
            return True
        except Exception as e:
            print(f"Connection validation failed: {str(e)}")
            return False
        
    async def close(self) -> None:
        """Close connection"""
        pass