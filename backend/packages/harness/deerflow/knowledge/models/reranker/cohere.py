import httpx
import cohere

from .base import BaseRerankerProvider


import logging
logger = logging.getLogger(__name__)

class CohereRerankerProvider(BaseRerankerProvider):
    """Cohere Reranker Provider"""
        
    async def initialize(self) -> None:
        """Initialize Cohere client"""
        self.model_name = self.config.reranker_name
        self.client = cohere.Client(
            api_key=self.config.api_key,
            base_url=self.config.endpoint,
            timeout=60,
            httpx_client=httpx.Client(verify=False)
        )
    
    async def documents_ranking(
        self, 
        query: str, 
        documents: list[str], 
        topk: int,
        **kwargs
    ) -> str:
        """Rerank documents"""
        parsed_documents = []
        for content in documents:
            parsed_documents.append({"Content": content})
        response = self.client.rerank(documents=parsed_documents, query=query, rank_fields=["Content"], top_n=topk, model=self.model_name)
        result_rerank = []
        for doc in response.results:
            if doc.relevance_score > 0.5:
                result_rerank.append(doc.index)
        if result_rerank == []:
            result_rerank = [doc.index for doc in response.results]
        return result_rerank
    
    async def validate_connection(self) -> bool:
        """
        Validates connection to Azure Cohere endpoint.
        Uses a lightweight GET request to check if the server is reachable.
        """
        try:
            # Azure endpoints often require the API Key even for health checks
            # to pass the initial gateway security layer.
            headers = {
                "Authorization": f"Bearer {self.config.api_key}",
                "api-key": self.config.api_key  # Azure sometimes uses this header
            }

            async with httpx.AsyncClient(verify=False, timeout=3.0) as client:
                # We send a GET request to the exact endpoint you provided.
                # Expected result: 405 (Method Not Allowed) or 404 (Not Found).
                # This confirms the server is UP but rejecting the wrong HTTP method (which is good).
                response = await client.get(self.config.endpoint, headers=headers)
                
                # If status is < 500, the server replied (even if it's an error like 404/405).
                # If status is 5xx, the server is down/crashing.
                is_alive = response.status_code < 500
                
                if not is_alive:
                    logger.error(f"Endpoint returned server error: {response.status_code}")
                return is_alive

        except httpx.RequestError as e:
            # This catches timeout, connection refused, DNS errors
            logger.error(f"Connection failed: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error in health check: {e}")
            return False

    async def close(self) -> None:
        """Đóng kết nối client"""
        if hasattr(self.client, 'aclose'):
            await self.client.aclose()