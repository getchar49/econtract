from typing import List, Optional
import json
from sqlalchemy import text, bindparam
from sqlalchemy.ext.asyncio import AsyncSession


# ======= Search BM25 =======

def get_role_filter_clause():
    return """
        AND EXISTS (
            SELECT 1 FROM document_roles dr
            WHERE dr.document_id = n.document_id
              AND dr.role_id = :role_id
        )
    """


async def bm25_search_postgres(
    db,
    query: str,
    bot_id: Optional[str] = None,
    document_ids: Optional[List[str]] = None,
    role_id: str = None,
    document_group_id: str = None,
    topk: int = 10
):
    params = {
        "query": query,
        "topk": topk,
    }

    base_sql = """
        SELECT 
            n.id
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        WHERE 
            n.node_level = 'leaf'
            AND ts_rank(tsv, plainto_tsquery('simple', unaccent(:query))) IS NOT NULL
            AND d.active = true
    """

    if bot_id is None and document_ids is None:
        return []

    if bot_id is not None:
        base_sql += " AND d.bot_id = :bot_id"
        params["bot_id"] = bot_id
    
    if document_ids is not None:
        base_sql += " AND n.document_id = ANY(:document_ids)"
        params["document_ids"] = document_ids   # list OK

    if document_group_id:
        base_sql += " AND d.group_id = :document_group_id"
        params["document_group_id"] = document_group_id

    if role_id:
        base_sql += get_role_filter_clause()
        params["role_id"] = role_id

    base_sql += """
        ORDER BY ts_rank(tsv, plainto_tsquery('simple', unaccent(:query))) DESC
        LIMIT :topk
    """

    stmt = text(base_sql)

    # Chỉ cần expanding bindparam nếu bạn dùng IN (:ids)
    # Ở đây dùng = ANY() nên không cần

    result = await db.execute(stmt, params)
    return result.mappings().all()


async def bm25_search_mariadb(
    db,
    query: str,
    bot_id: Optional[str] = None,
    document_ids: Optional[List[str]] = None,
    role_id: str = None,
    document_group_id: str = None,
    topk: int = 10
):
    params = {
        "query": query,
        "topk": topk
    }

    base_sql = """
        SELECT 
            n.id,
            MATCH(n.content) AGAINST (:query IN NATURAL LANGUAGE MODE) AS score
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        WHERE 
            n.node_level = 'leaf'
            AND
            MATCH(n.content) AGAINST (:query IN NATURAL LANGUAGE MODE)
            AND d.active = 1
    """

    if bot_id is None and document_ids is None:
        return []

    if bot_id is not None:
        base_sql += " AND d.bot_id = :bot_id"
        params["bot_id"] = bot_id

    if document_ids is not None:
        placeholders = ", ".join([f":doc_id_{i}" for i in range(len(document_ids))])
        base_sql += f" AND n.document_id IN ({placeholders})"
        for i, doc_id in enumerate(document_ids):
            params[f"doc_id_{i}"] = doc_id

    if document_group_id:
        base_sql += " AND d.group_id = :document_group_id"
        params["document_group_id"] = document_group_id

    if role_id:
        base_sql += get_role_filter_clause()
        params["role_id"] = role_id

    base_sql += """
        ORDER BY score DESC
        LIMIT :topk
    """

    result = await db.execute(text(base_sql), params)
    return result.mappings().all()


async def find_parent_nodes_postgres(db, node_ids):
    """
    node_ids: List[str] | List[UUID]
    Return: list of rows
    """

    # --- normalize node_ids → all UUID ---
    if not node_ids:
        return []

    # --- normalize everything → string ---
    clean_ids = [str(x) for x in node_ids]

    query = """
    WITH RECURSIVE ancestor_path AS (
        SELECT
            n.id,
            n.content,
            d.bot_id,
            d.name AS document,
            d.title AS document_title,
            n.document_id,
            COALESCE(nl.order_index, 0) AS order_index,
            nl.parent_id,
            1 AS level,
            n.id AS search_node_id
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        LEFT JOIN node_links nl ON nl.child_id = n.id
        WHERE n.id = ANY(:node_ids)

        UNION ALL

        SELECT
            n2.id,
            n2.content,
            d2.bot_id,
            d2.name AS document,
            d2.title AS document_title,
            n2.document_id,
            COALESCE(nl2.order_index, 0) AS order_index,
            nl2.parent_id,
            ap.level + 1 AS level,
            ap.search_node_id
        FROM nodes n2
        JOIN documents d2 ON n2.document_id = d2.id
        LEFT JOIN node_links nl2 ON nl2.child_id = n2.id
        JOIN ancestor_path ap ON ap.parent_id = n2.id
    )
    SELECT
        id,
        content,
        bot_id,
        document,
        document_title,
        document_id,
        order_index,
        parent_id,
        level,
        search_node_id
    FROM ancestor_path
    ORDER BY search_node_id, level DESC;
    """

    result = await db.execute(
        text(query),
        {"node_ids": clean_ids}
    )

    return result.fetchall()


async def find_parent_nodes_mariadb(db, node_ids):
    """
    node_ids: List[str] | List[int]
    Return format: same as postgres version
    """

    if not node_ids:
        return []

    # normalize → string → tuple (IMPORTANT for asyncmy)
    node_ids = tuple(str(x) for x in node_ids)

    query = """
    WITH RECURSIVE ancestor_path AS (
        SELECT
            n.id,
            n.content,
            d.bot_id,
            d.name AS document,
            d.title AS document_title,
            n.document_id,
            COALESCE(nl.order_index, 0) AS order_index,
            nl.parent_id,
            1 AS level,
            n.id AS search_node_id
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        LEFT JOIN node_links nl ON nl.child_id = n.id
        WHERE n.id IN :node_ids

        UNION ALL

        SELECT
            n2.id,
            n2.content,
            d2.bot_id,
            d2.name AS document,
            d2.title AS document_title,
            n2.document_id,
            COALESCE(nl2.order_index, 0) AS order_index,
            nl2.parent_id,
            ap.level + 1 AS level,
            ap.search_node_id
        FROM nodes n2
        JOIN documents d2 ON n2.document_id = d2.id
        LEFT JOIN node_links nl2 ON nl2.child_id = n2.id
        JOIN ancestor_path ap ON ap.parent_id = n2.id
    )
    SELECT
        id,
        content,
        bot_id,
        document,
        document_title,
        document_id,
        order_index,
        parent_id,
        level,
        search_node_id
    FROM ancestor_path
    ORDER BY search_node_id, level DESC;
    """
    stmt = text(query).bindparams(
        bindparam("node_ids", expanding=True)
    )

    result = await db.execute(stmt, {"node_ids": node_ids})
    return result.fetchall()


async def find_leaf_nodes(db, ids):
    query = text("""
    WITH RECURSIVE tree AS (
        SELECT 
            n.id, 
            n.content,
            d.bot_id,
            d.name AS document,
            d.title AS document_title,
            n.document_id
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        WHERE n.id IN :ids

        UNION ALL

        SELECT 
            n.id, 
            n.content,
            d.bot_id,
            d.name AS document,
            d.title AS document_title,
            n.document_id
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        INNER JOIN node_links nl ON n.id = nl.child_id
        INNER JOIN tree t ON t.id = nl.parent_id
    )
    SELECT 
        t.id
    FROM tree t
    LEFT JOIN node_links nl ON t.id = nl.parent_id
    WHERE nl.parent_id IS NULL
    ORDER BY t.id;
    """).bindparams(bindparam("ids", expanding=True))

    results = await db.execute(query, {"ids": ids})
    return results.fetchall()


async def find_child_nodes(db, parent_id):
    query = """
    SELECT 
        n.id, 
        n.content, 
        d.bot_id, 
        d.name AS document,
        d.title AS document_title,
        n.document_id,
        nl.order_index
    FROM nodes n
    JOIN documents d ON n.document_id = d.id
    JOIN node_links nl ON n.id = nl.child_id
    WHERE nl.parent_id = :parent_id
    ORDER BY nl.order_index;
    """

    results = await db.execute(text(query), {"parent_id": parent_id})
    return results.fetchall()


async def find_child_nodes_recursive_postgres(db, parent_id):
    query = """
    WITH RECURSIVE child_nodes AS (
        SELECT 
            n.id, 
            n.content, 
            d.bot_id, 
            d.name AS document,
            d.title AS document_title,
            n.document_id,
            nl.order_index,
            nl.parent_id,
            0 AS depth,
            LPAD(nl.order_index::TEXT, 10, '0') AS path 
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        JOIN node_links nl ON n.id = nl.child_id
        WHERE nl.parent_id = :parent_id

        UNION ALL

        SELECT 
            n.id, 
            n.content, 
            d.bot_id, 
            d.name AS document,
            d.title AS document_title,
            n.document_id,
            nl.order_index,
            nl.parent_id,
            cn.depth + 1,
            cn.path || '.' || LPAD(nl.order_index::TEXT, 10, '0')
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        JOIN node_links nl ON n.id = nl.child_id
        JOIN child_nodes cn ON nl.parent_id = cn.id 
    )
    SELECT 
        id, 
        content, 
        bot_id, 
        document, 
        document_title,
        document_id,
        order_index,
        parent_id,
        depth
    FROM child_nodes
    ORDER BY path;
    """

    results = await db.execute(text(query), {"parent_id": parent_id})
    return results.fetchall()


async def find_child_nodes_recursive_mariadb(db, parent_id):
    print(f"DELETE - find_child_nodes_recursive_mariadb")
    query = """
    WITH RECURSIVE child_nodes AS (
        SELECT 
            n.id, 
            n.content, 
            d.bot_id, 
            d.name AS document,
            d.title AS document_title,
            n.document_id,
            nl.order_index,
            nl.parent_id,
            0 AS depth,
            CAST(LPAD(CAST(nl.order_index AS CHAR), 10, '0') AS CHAR(2000)) AS path 
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        JOIN node_links nl ON n.id = nl.child_id
        WHERE nl.parent_id = :parent_id

        UNION ALL

        SELECT 
            n.id, 
            n.content, 
            d.bot_id, 
            d.name AS document,
            d.title AS document_title,
            n.document_id,
            nl.order_index,
            nl.parent_id,
            cn.depth + 1,
            CAST(CONCAT(cn.path, '.', LPAD(CAST(nl.order_index AS CHAR), 10, '0')) AS CHAR(2000))
        FROM nodes n
        JOIN documents d ON n.document_id = d.id
        JOIN node_links nl ON n.id = nl.child_id
        JOIN child_nodes cn ON nl.parent_id = cn.id 
    )
    SELECT 
        id, 
        content, 
        bot_id, 
        document, 
        document_title,
        document_id,
        order_index,
        parent_id,
        depth
    FROM child_nodes
    ORDER BY path;
    """

    result = await db.execute(text(query), {"parent_id": str(parent_id)})
    print(f"DELETE - {result=}")
    return result.fetchall()


# === Document issue date ===
async def get_issue_date_summary_postgres(db, doc_ids):
    result = await db.execute(
        text("""
            SELECT id, issue_date, summary
            FROM documents
            WHERE id = ANY(:ids)
        """),
        {"ids": doc_ids}
    )
    rows = result.fetchall()
    issue_date_map = {}
    for row in rows:
        summary_val = row.summary
        if summary_val is None:
            summary_val = {}
        if isinstance(summary_val, str):
            try:
                summary_val = json.loads(summary_val)
            except Exception:
                summary_val = {}
        issue_date_map[row.id] = {"issue_date": row.issue_date, "summary": summary_val.get("summary", "")}
    return issue_date_map

async def get_issue_date_summary_mariadb(db, doc_ids):
    if not doc_ids:
        return {}

    # normalize → string → tuple (IMPORTANT for asyncmy)
    doc_ids = tuple(str(x) for x in doc_ids)

    query = """
        SELECT id, issue_date, summary
        FROM documents
        WHERE id IN :ids
    """

    stmt = text(query).bindparams(
        bindparam("ids", expanding=True)
    )

    result = await db.execute(stmt, {"ids": doc_ids})
    rows = result.fetchall()

    issue_date_map = {}
    for row in rows:
        summary_val = row.summary
        if summary_val is None:
            summary_val = {}
        if isinstance(summary_val, str):
            try:
                summary_val = json.loads(summary_val)
            except Exception:
                summary_val = {}
        issue_date_map[row.id] = {"issue_date": row.issue_date, "summary": summary_val.get("summary", "")}
    return issue_date_map


async def get_botinfo_by_id(session: AsyncSession, bot_id: str):
    stmt = text("""
        SELECT *
        FROM bot_info
        WHERE id = :bot_id
    """)
    
    result = await session.execute(stmt, {"bot_id": bot_id})
    row = result.fetchone()
    
    return dict(row._mapping) if row else None

