import asyncio
import logging

logger = logging.getLogger(__name__)

from typing import List, Dict, Any, Optional, Tuple

from .db import (
    SessionPostgres,
    SessionMaria,
    WeaviateSessionLocal
)

from .retrieval import (
    _build_context_maps,
    bm25_search_mariadb,
    bm25_search_postgres,
    find_child_nodes_recursive_mariadb,
    find_child_nodes_recursive_postgres,
    find_leaf_nodes,
    find_parent_nodes_mariadb,
    find_parent_nodes_postgres,
    get_botinfo_by_id,
    get_context_from_nodes,
    get_issue_date_summary_mariadb,
    get_issue_date_summary_postgres,
    search_vector_chunks,
)

from .models import get_reranker_provider, get_embedding_provider

from .helper import get_encoder


# ====== CONSTANTS ======
TIKTOKEN_MODEL = "gpt-4o"
VECTOR_LIMIT = 10
QUESTION_THRESHOLD = 0.2
PRIVATE_BUDGET_RATIO = 0.6


# ====== RAG ====== 

async def retrieve_content_rag(
    query_embedd: Optional[str],
    bot_id: str,
    query: str,
    access_level: str = "public",
    document_ids: Optional[List[str]] = None,
):
    """Retrieve BM25 + vector results from private / public DBs in parallel."""

    if document_ids is not None:
        bot_id = None
    if bot_id is None and document_ids == []:
        document_ids = None

    run_public  = access_level in ("public", "all")
    run_private = access_level in ("private", "all")

    # ===== Build BM25 tasks =====
    bm25_tasks = {}

    if run_public:
        async def bm25_public_task():
            async with SessionPostgres() as db:
                rs = await bm25_search_postgres(
                    db=db, query=query,
                    bot_id=bot_id, document_ids=document_ids,
                )
                return rs
        bm25_tasks["public"] = bm25_public_task()

    if run_private:
        async def bm25_private_task():
            async with SessionMaria() as db:
                rs = await bm25_search_mariadb(
                    db=db, query=query,
                    bot_id=bot_id, document_ids=document_ids,
                )
                return rs
        bm25_tasks["private"] = bm25_private_task()

    # ===== Build vector tasks =====
    vector_tasks = {}

    async with WeaviateSessionLocal() as client:
        if run_public:
            vector_tasks["public"] = asyncio.gather(
                search_vector_chunks(
                    client=client, query_vector=query_embedd, bot_id=bot_id,
                    access_level="public", allowed_docs=document_ids,
                    node_level="leaf", limit=VECTOR_LIMIT,
                ),
                search_vector_chunks(
                    client=client, query_vector=query_embedd, bot_id=bot_id,
                    access_level="public", allowed_docs=document_ids,
                    node_level="parent", limit=VECTOR_LIMIT,
                ),
            )

        if run_private:
            vector_tasks["private"] = asyncio.gather(
                search_vector_chunks(
                    client=client, query_vector=query_embedd, bot_id=bot_id,
                    access_level="private", allowed_docs=document_ids,
                    node_level="leaf", limit=VECTOR_LIMIT,
                ),
                search_vector_chunks(
                    client=client, query_vector=query_embedd, bot_id=bot_id,
                    access_level="private", allowed_docs=document_ids,
                    node_level="parent", limit=VECTOR_LIMIT,
                ),
            )

        results = await asyncio.gather(
            *bm25_tasks.values(),
            *vector_tasks.values(),
        )

    idx = 0
    bm25_results, vector_results = {}, {}
    for k in bm25_tasks:
        bm25_results[k] = results[idx]
        idx += 1
    for k in vector_tasks:
        vector_results[k] = results[idx]
        idx += 1

    return bm25_results, vector_results


# ═══════════════════════════════════════════════
# Helper: extract leaf content from parent_map
# ═══════════════════════════════════════════════
def _extract_leaf_content(leaf_id: str, parent_map: dict) -> str:
    """Build a text representation of a leaf's content from parent_map rows.
    
    parent_map[leaf_id] is a list of row tuples where index 1 = content,
    matching the structure used by path_to_dict_and_root.
    """
    rows = parent_map.get(leaf_id, [])
    contents = []
    for row in rows:
        try:
            # row is a tuple: (node_id, content, bot_id, document_name, ...)
            content = row[1] if row[1] else ""
            contents.append(content)
        except (IndexError, TypeError):
            continue
    return "\n".join(contents)


async def retrieve_content(
    original_message: str,
    list_message: List[str],
    reranker,
    bot_id: str,
    list_query_embedd: List,
    access_level: str,
    document_ids: Optional[List[str]],
    citing: bool,
    level: int,
    context_length: int,
):
    """
    Returns: (context_str, final_leaf_ids)
    """

    # ──────────────────────────────────────────
    # Step 1: Retrieve from both DBs in parallel
    # ──────────────────────────────────────────
    tasks = [
        retrieve_content_rag(
            query_embedd=qe, bot_id=bot_id, query=msg,
            access_level=access_level, document_ids=document_ids,
        )
        for msg, qe in zip(list_message, list_query_embedd)
    ]
    results = await asyncio.gather(*tasks)

    # Merge results across all sub-queries
    bm25_results_final: Dict[str, list] = {}
    vector_results_final: Dict[str, Tuple] = {}

    for bm25_result, vector_result in results:
        for k, v in bm25_result.items():
            bm25_results_final.setdefault(k, []).extend(v)
        for k, v in vector_result.items():
            leaf, parent = v
            if k not in vector_results_final:
                vector_results_final[k] = ([], [])
            vector_results_final[k][0].extend(leaf.objects)
            vector_results_final[k][1].extend(parent.objects)

    run_public  = access_level in ("public", "all")
    run_private = access_level in ("private", "all")

    # ──────────────────────────────────────────
    # Step 2: Merge context per side (NO per-type re-ranking)
    #   → combine BM25 + vector leaf IDs
    #   → find parents, build parent_map
    #   → handle question chunks
    # ──────────────────────────────────────────

    async def _merge_results_for_side(
        bm25_results_list, vector_leaf, vector_parent,
        db_session_factory, find_parent_func, find_leaf_func,
    ):
        """Combine BM25 + vector results, find parents, handle question chunks.
        Returns (leaf_ids, parent_map) WITHOUT re-ranking."""

        # Combine BM25 + Vector leaf IDs (dedup preserving order)
        top_leaf_ids = []
        seen = set()
        for bm25_obj in bm25_results_list:
            lid = bm25_obj['id']
            if lid not in seen:
                top_leaf_ids.append(lid)
                seen.add(lid)
        for vector_obj in vector_leaf:
            lid = str(vector_obj.properties['chunk_id'])
            if lid not in seen:
                top_leaf_ids.append(lid)
                seen.add(lid)

        if not top_leaf_ids:
            return [], {}

        # Find parent nodes and build context
        async with db_session_factory() as db:
            parent_rows = await find_parent_func(db, top_leaf_ids)

        _context_map, parent_map = _build_context_maps(parent_rows)
        final_leaf_ids = list(_context_map.keys())

        # Handle parent (question) chunks under threshold
        parent_chunks_under_threshold = [
            str(obj.properties['chunk_id'])
            for obj in vector_parent
            if obj.metadata.distance < QUESTION_THRESHOLD
        ]

        if parent_chunks_under_threshold:
            async with db_session_factory() as db:
                leaf_tuples = await find_leaf_func(db, parent_chunks_under_threshold)

            leaf_ids_from_parents = [leaf_id for (leaf_id,) in leaf_tuples]
            final_leaf_ids.extend(leaf_ids_from_parents)

            # Find parents for any new leaf IDs not in parent_map
            missing_ids = [lid for lid in final_leaf_ids if lid not in parent_map]
            if missing_ids:
                async with db_session_factory() as db:
                    missing_parent_rows = await find_parent_func(db, missing_ids)
                for row in missing_parent_rows:
                    node_id = row.search_node_id
                    row_data = row[:-1]
                    if node_id not in parent_map:
                        parent_map[node_id] = []
                    parent_map[node_id].append(row_data)

        return final_leaf_ids, parent_map
    
    # ── Per-side: merge results → leaf_ids + parent_map (no re-ranking) ──
    final_leaf_public, parent_map_public = [], {}
    final_leaf_private, parent_map_private = [], {}

    if run_public and "public" in vector_results_final:
        vector_leaf, vector_parent = vector_results_final["public"]
        final_leaf_public, parent_map_public = await _merge_results_for_side(
            bm25_results_list=bm25_results_final.get("public", []),
            vector_leaf=vector_leaf,
            vector_parent=vector_parent,
            db_session_factory=SessionPostgres,
            find_parent_func=find_parent_nodes_postgres,
            find_leaf_func=find_leaf_nodes,
        )

    if run_private and "private" in vector_results_final:
        vector_leaf, vector_parent = vector_results_final["private"]
        final_leaf_private, parent_map_private = await _merge_results_for_side(
            bm25_results_list=bm25_results_final.get("private", []),
            vector_leaf=vector_leaf,
            vector_parent=vector_parent,
            db_session_factory=SessionMaria,
            find_parent_func=find_parent_nodes_mariadb,
            find_leaf_func=find_leaf_nodes,
        )

    if not final_leaf_public and not final_leaf_private:
        return "", []

    # ──────────────────────────────────────────
    # Step 4: Deduplication + Single Global Re-ranking
    # ──────────────────────────────────────────

    # 4a. Build content for each leaf & deduplicate by content hash
    all_items: List[Dict[str, Any]] = []   # [{leaf_id, source, content}]
    seen_hashes: set = set()

    for leaf_id in final_leaf_private:
        content = _extract_leaf_content(leaf_id, parent_map_private)
        h = hash(content.strip())
        if h not in seen_hashes:
            seen_hashes.add(h)
            all_items.append({"leaf_id": leaf_id, "source": "private", "content": content})

    for leaf_id in final_leaf_public:
        content = _extract_leaf_content(leaf_id, parent_map_public)
        h = hash(content.strip())
        if h not in seen_hashes:
            seen_hashes.add(h)
            all_items.append({"leaf_id": leaf_id, "source": "public", "content": content})

    if not all_items:
        return "", []

    # 4b. Single global re-ranking with reranker across ALL items (private + public)
    all_documents = [item["content"] for item in all_items]
    global_topk = len(all_documents)

    try:
        ranked_results = await reranker.documents_ranking(
            query=original_message,
            documents=all_documents,
            topk=global_topk,
        )
        # ranked_results: [{index, relevance_score}] sorted by score desc
        ranked_items = []
        for r in ranked_results:
            item = all_items[r].copy()
            ranked_items.append(item)
    except Exception as e:
        logger.error(f"Global reranking failed, fallback to original order: {e}")
        ranked_items = []
        for i, item in enumerate(all_items):
            c = item.copy()
            ranked_items.append(c)

    logger.info(f"Global rerank: {len(ranked_items)} items | "
                f"private={sum(1 for i in ranked_items if i['source']=='private')} "
                f"public={sum(1 for i in ranked_items if i['source']=='public')}")

    # ──────────────────────────────────────────
    # Step 5: Token budgeting + Context assembly
    # ──────────────────────────────────────────
    budget_total = context_length

    has_private = any(i["source"] == "private" for i in ranked_items)
    has_public  = any(i["source"] == "public"  for i in ranked_items)

    # If only one DB type → use full budget_total
    if has_private and has_public:
        ratio_private = PRIVATE_BUDGET_RATIO   # 0.6
    elif has_private:
        ratio_private = 1.0
    else:
        ratio_private = 0.0

    budget_private = int(budget_total * ratio_private)
    budget_public  = budget_total - budget_private

    # Split ranked items by source, keep global-rank order (score high → low)
    ordered_private_ids = [i["leaf_id"] for i in ranked_items if i["source"] == "private"]
    ordered_public_ids  = [i["leaf_id"] for i in ranked_items if i["source"] == "public"]

    # ── Render contexts via get_context_from_nodes ──
    # The leaf IDs order matters: validate_tree_with_context_length processes them
    # in order, so highest-score leaves get priority within the budget.

    context_parts: List[str] = []
    all_final_leaf: List[str] = []
    tokenizer = get_encoder(TIKTOKEN_MODEL)

    # --- Private side first (higher priority) ---
    if ordered_private_ids:
        async with SessionMaria() as db:
            private_text = await get_context_from_nodes(
                db=db,
                final_leaf=ordered_private_ids,
                parent_map=parent_map_private,
                find_child_nodes_recursive_func=find_child_nodes_recursive_mariadb,
                get_issue_date_summary_func=get_issue_date_summary_mariadb,
                citing=citing,
                level=level,
                context_length=budget_private,
            )
        if private_text:
            private_tokens_used = len(tokenizer.encode(private_text))
            # Overflow: if private used less than its budget, give remainder to public
            overflow = max(0, budget_private - private_tokens_used)
            budget_public += overflow
            logger.info(f"Private budget: {budget_private} | used: {private_tokens_used} | overflow→public: {overflow}")

            context_parts.append(f"[SOURCE: PRIVATE] \n {private_text}")
            all_final_leaf.extend(ordered_private_ids)
        else:
            # Private returned nothing → full budget goes to public
            budget_public += budget_private
    else:
        budget_public += budget_private

    # --- Public side (gets any overflow from private) ---
    if ordered_public_ids:
        async with SessionPostgres() as db:
            public_text = await get_context_from_nodes(
                db=db,
                final_leaf=ordered_public_ids,
                parent_map=parent_map_public,
                find_child_nodes_recursive_func=find_child_nodes_recursive_postgres,
                get_issue_date_summary_func=get_issue_date_summary_postgres,
                citing=citing,
                level=level,
                context_length=budget_public,
            )
        if public_text:
            public_tokens_used = len(tokenizer.encode(public_text))
            logger.info(f"Public budget: {budget_public} | used: {public_tokens_used}")

            context_parts.append(f"[SOURCE: PUBLIC] \n{public_text}")
            all_final_leaf.extend(ordered_public_ids)

    final_context = "\n\n".join(context_parts)
    return final_context


async def rag_engine(bot_id: str, query: str, context_length: int = 4000):
    # get bot_info
    async with SessionPostgres() as db:
        bot_info = await get_botinfo_by_id(db, bot_id)
        if not bot_info:
            return "Don't have information about this bot."
    
    settings = bot_info["settings"]

    embedding_client = await get_embedding_provider(
        provider=settings["embedding_provider"],
        llm_name=settings["embedding_model"],
        custom_config=settings.get("embedding_setting")
    )

    reranker_client = await get_reranker_provider(
        provider=settings["reranker_provider"],
        reranker_name=settings["reranker_model"],
        custom_config=settings.get("reranker_setting")
    )
    
    query_embedd, _ = await embedding_client.create_embedding(text=query)
    
    result_retrieve = await retrieve_content(
        original_message=query,
        list_message=[query],
        list_query_embedd=[query_embedd],
        reranker=reranker_client,
        bot_id=bot_id,
        document_ids=None,
        access_level="all",
        citing=True,
        level=2,
        context_length=context_length,
    )

    return result_retrieve

