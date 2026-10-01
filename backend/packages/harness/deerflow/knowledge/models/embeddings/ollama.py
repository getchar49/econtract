import os
import requests
import json
from typing import List, Optional, Dict, Any, Tuple
from .base import BaseEmbeddingProvider
from .embedding_config import EmbeddingConfig

class OllamaEmbeddingProvider(BaseEmbeddingProvider):
    """Ollama Embedding Provider using direct HTTP requests"""
    def __init__(self, config: EmbeddingConfig):
        super().__init__(config)
        self.model_name = config.llm_name
        self.base_url = config.endpoint
        self.config.dimensions = 3072  # embedding dimension of text-embedding-3-large
        self.without_proxy = os.getenv("WITHOUT_PROXY_OLLAMA", "true").lower() == "true"
        self.session = None

    async def initialize(self) -> None:
        """Initialize HTTP session with proxy settings"""
        self.session = requests.Session()
        
        if self.without_proxy:
            # Disable proxy for this session completely
            self.session.proxies = {
                'http': None,
                'https': None,
            }
            # Disable environment variable proxy detection
            self.session.trust_env = False
            
            # Thêm specific no_proxy cho IP của Ollama server
            ollama_host = self.base_url.replace('http://', '').replace('https://', '').split(':')[0]
            self.session.proxies.update({
                'no_proxy': ollama_host
            })
        else:
            # Use environment proxy settings
            self.session.trust_env = True
            
        # Set default headers
        self.session.headers.update({
            'User-Agent': 'OllamaEmbeddingProvider/1.0'
        })
            
        self.is_initialized = True

    def _make_embedding_request(self, texts: List[str]) -> Dict[str, Any]:
        """Make direct HTTP request to Ollama API"""
        if not self.session:
            raise RuntimeError("Session not initialized. Call initialize() first.")
            
        # url = f"{self.base_url}/api/embeddings"
        url = self.base_url
        
        # For multiple texts, we need to make separate requests
        # or use the batch format if supported
        if len(texts) == 1:
            embeddings = []
            payload = {
                "model": self.model_name,
                "input": texts
            }
            single_response = self._make_single_request(url, payload)
            if "data" in single_response:
                embeddings.append(single_response["data"][0]["embedding"])
            else:
                raise RuntimeError("Invalid response format from Ollama API")
            return {"embeddings": embeddings}
        else:
            # For multiple texts, return embeddings for each
            embeddings = []
            for text in texts:
                single_payload = {
                    "model": self.model_name,
                    "input": [text]
                }
                single_response = self._make_single_request(url, single_payload)
                if "data" in single_response:
                    embeddings.append(single_response["data"][0]["embedding"])
                else:
                    raise RuntimeError("Invalid response format from Ollama API")
            return {"embeddings": embeddings}
        
        # return self._make_single_request(url, payload)
    
    def _make_single_request(self, url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Make a single HTTP request to Ollama API"""
        headers = {
            "Content-Type": "application/json"
        }
        
        try:
            # Session đã được cấu hình proxy trong initialize(), không cần context manager
            response = self.session.post(
                url, 
                json=payload, 
                headers=headers,
                timeout=60
            )
            
            response.raise_for_status()
            return response.json()
            
        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"Failed to get embeddings from Ollama: {str(e)}")

    async def create_embeddings(
        self,
        texts: List[str],
        **kwargs
    ) -> Tuple[List[List[float]], Dict[str, Any]]:
        if not self.is_initialized:
            raise RuntimeError("Provider not initialized. Call initialize() first.")
        
        # Make request to Ollama API
        response_data = self._make_embedding_request(texts)
        
        # Extract embeddings from response
        if "embedding" in response_data:
            # Single text case
            embeddings = [response_data["embedding"]]
        elif "embeddings" in response_data:
            # Multiple texts case
            embeddings = response_data["embeddings"]
        else:
            raise RuntimeError("Invalid response format from Ollama API")

        # Calculate tokens if bge-m3 model
        total_tokens = sum(len(text.split()) * 1.3 for text in texts)

        # Pad embeddings if needed
        for emb in embeddings:
            padding_length = self.config.dimensions - len(emb) if self.config.dimensions else 0
            padding = [0.0] * padding_length if padding_length > 0 else []
            emb.extend(padding)

        return embeddings, {"prompt_tokens": int(total_tokens), "total_tokens": int(total_tokens)}

    async def validate_connection(self) -> bool:
        try:
            test_response = self._make_embedding_request(["test"])
            # print("test_response", test_response)
            return "embedding" in test_response or "embeddings" in test_response
        except Exception:
            return False 


# from typing import List, Optional, Dict, Any, Tuple
# from .base import BaseEmbeddingProvider
# from models.embedding_config import EmbeddingConfig
# from transformers import AutoTokenizer

# class OllamaEmbeddingProvider(BaseEmbeddingProvider):
#     """Ollama Embedding Provider (local, sync)"""
#     def __init__(self, config: EmbeddingConfig):
#         super().__init__(config)
#         self.model_name = config.llm_name or "bge-m3"
#         self.model = None
#         self.config.dimensions = 3072  # embedding dimension of text-embedding-3-large

#     async def initialize(self) -> None:
#         from langchain_ollama import OllamaEmbeddings
#         self.model = OllamaEmbeddings(
#             model=self.model_name,
#             base_url=self.config.endpoint
#         )
#         self.is_initialized = True

#     async def create_embeddings(
#         self,
#         texts: List[str],
#         **kwargs
#     ) -> Tuple[List[List[float]], Dict[str, Any]]:
#         if self.model is None:
#             raise RuntimeError("Model not initialized. Call initialize() first.")
#         embeddings = self.model.embed_documents(texts)

#         if self.model_name == "bge-m3":
#             tokenizer = AutoTokenizer.from_pretrained("BAAI/bge-m3")

#         total_tokens = sum(len(tokenizer.encode(s, add_special_tokens=False)) for s in texts)

#         for emb in embeddings:
#             padding_length = self.config.dimensions - len(emb) if self.config.dimensions else 0
#             padding = [0.0] * padding_length if padding_length > 0 else []
#             emb.extend(padding)

#         return embeddings, {"prompt_tokens": total_tokens, "total_tokens": total_tokens}

#     async def validate_connection(self) -> bool:
#         try:
#             _ = self.model.embed_query("test")
#             return True
#         except Exception:
#             return False 