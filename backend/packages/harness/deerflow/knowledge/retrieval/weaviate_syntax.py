from typing import List, Optional
import weaviate
from weaviate.classes.query import Filter, MetadataQuery


async def search_vector_chunks(
    client: weaviate.WeaviateAsyncClient,
    query_vector: list,
    bot_id: Optional[str] = None,
    access_level: Optional[str] = None,
    allowed_docs: Optional[List[str]] = None,
    node_level: int | None = None,
    limit: int = 10
):
    if bot_id is None and allowed_docs is None:
        allowed_docs = ["error"]

    collection = client.collections.get("DocumentChunk")

    where_filter = Filter.by_property("access_level").equal(access_level)

    where_filter &= Filter.by_property("active").equal(True)

    if bot_id is not None:
        where_filter &= Filter.by_property("bot_id").equal(bot_id)

    if allowed_docs is not None:
        where_filter &= Filter.by_property("doc_id").contains_any(allowed_docs)

    if node_level is not None:
        where_filter &= Filter.by_property("node_level").equal(node_level)

    results = await collection.query.near_vector(
        near_vector=query_vector,
        limit=limit,
        filters=where_filter,
        return_metadata=MetadataQuery(distance=True),
        return_properties=[
            "chunk_id", "access_level"
        ]
    )

    return results

