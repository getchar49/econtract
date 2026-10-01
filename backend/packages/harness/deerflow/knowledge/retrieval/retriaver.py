"""
retriaver.py – Tree-based context retrieval for RAG pipelines.

Responsibility:
    1. Build tree structures from parent-row database results.
    2. Merge overlapping trees that share the same root.
    3. Allocate a token budget across documents/nodes (top-N priority).
    4. Render the pruned tree into plain-text context for the LLM.
"""

import logging
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .sql_syntax import find_child_nodes
from ..helper import get_encoder

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════
# 1. Context / Parent Map Building
# ═══════════════════════════════════════════════════════

def _build_context_maps(
    parent_rows,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, list]]:
    """Build lookup maps from the recursive-ancestor query result.

    Each row returned by ``find_parent_nodes_*`` has the columns:
        id, content, bot_id, document, document_title,
        document_id, order_index, parent_id, level, search_node_id

    Args:
        parent_rows: Iterable of ``Row`` objects from the ancestor CTE.

    Returns:
        context_map:
            ``{search_node_id: {"doc_title", "doc_name", "contents": [...]}}``
        parent_map:
            ``{search_node_id: [row_data_without_search_node_id, ...]}``
            Row data has the last column (``search_node_id``) stripped so it
            matches the 8-column tuple expected by ``path_to_dict_and_root``.
    """
    context_map: Dict[str, Dict[str, Any]] = {}
    parent_map: Dict[str, list] = {}

    for row in parent_rows:
        node_id = row.search_node_id
        # Drop the trailing ``search_node_id`` column so the tuple has
        # exactly the 8 positional fields consumed by path_to_dict_and_root.
        row_data = row[:-1]

        if node_id not in context_map:
            context_map[node_id] = {
                "doc_title": row.document_title,
                "doc_name": row.document,
                "contents": [],
            }

        if node_id not in parent_map:
            parent_map[node_id] = []

        context_map[node_id]["contents"].append(row.content)
        parent_map[node_id].append(row_data)

    return context_map, parent_map


# ═══════════════════════════════════════════════════════
# 2. Path → Tree Conversion & Merging
# ═══════════════════════════════════════════════════════

def path_to_dict_and_root(path) -> Tuple[dict, Optional[str]]:
    """Convert an ordered ancestor path into a dict tree and its root id.

    Each element of *path* must be an 8-element tuple/row:
        ``(id, content, bot_id, document_name, document_title,
          document_id, order_index, parent_id)``

    The path is expected to be ordered from **root → leaf** (i.e. the root
    node comes first).  ``parent_id is None`` identifies the root.

    Returns:
        tree_dict: ``{node_id: {content, bot_id, document_name, ...}}``
        root_id:   The id of the root node, or ``None`` if not found.
    """
    tree_dict: dict = {}
    root_id: Optional[str] = None

    for node in path:
        node_id = node[0]
        tree_dict[node_id] = {
            "content": node[1],
            "bot_id": node[2],
            "document_name": node[3],
            "document_title": node[4],
            "document_id": node[5],
            "order_index": node[6],
            "parent_id": node[7],
            "child_id": [],
        }
        if node[7] is None:
            root_id = node_id
        else:
            tree_dict[node[7]]["child_id"].append(node_id)

    return tree_dict, root_id


def merge_tree(
    dict1: dict, dict2: dict, root: str
) -> Tuple[dict, str]:
    """Merge two tree dicts that share the same *root*.

    Nodes present in both dicts have their ``child_id`` lists unified
    (preserving insertion order).  Nodes unique to *dict2* are copied in.

    Args:
        dict1: First tree dict (modified in-place and returned).
        dict2: Second tree dict.
        root:  The shared root id.

    Returns:
        (merged_dict, root)
    """
    merged_dict: dict = {}

    # Copy all nodes from dict1
    merged_dict.update(dict1)

    # Merge nodes from dict2, unifying child lists for shared nodes
    for node_id, data in dict2.items():
        if node_id in merged_dict:
            merged_child_id = merged_dict[node_id]["child_id"]
            for cid in dict2[node_id]["child_id"]:
                if cid not in merged_child_id:
                    merged_child_id.append(cid)
            merged_dict[node_id]["child_id"] = merged_child_id
        else:
            merged_dict[node_id] = data

    return merged_dict, root


def merge_trees(
    list_tree: List[dict], list_root: List[str]
) -> Tuple[List[dict], List[str]]:
    """Merge all trees that share the same root into single trees.

    This destructively pops from *list_tree* and *list_root*.
    Callers should pass copies if the originals need to be preserved.

    Args:
        list_tree: Mutable list of tree dicts.
        list_root: Corresponding root ids (same length as *list_tree*).

    Returns:
        (merged_trees, merged_roots) with duplicates collapsed.
    """
    merged_tree: List[dict] = []
    merged_root: List[str] = []

    while list_tree:
        base_tree = list_tree.pop(0)
        base_root = list_root.pop(0)
        indices_to_remove: List[int] = []

        merged = False
        for i, (tree, root) in enumerate(zip(list_tree, list_root)):
            # If they share the same root → merge into base_tree
            if base_root == root:
                base_tree, base_root = merge_tree(base_tree, tree, root)
                indices_to_remove.append(i)
                merged = True

        # Remove consumed entries (reverse order to keep indices valid)
        list_tree = [t for i, t in enumerate(list_tree) if i not in indices_to_remove]
        list_root = [r for i, r in enumerate(list_root) if i not in indices_to_remove]

        if not merged:
            merged_tree.append(base_tree)
            merged_root.append(base_root)
        else:
            # Re-insert the merged result for another pass so it can be
            # merged with further trees that share the same root.
            list_tree = [base_tree] + list_tree
            list_root = [base_root] + list_root

    return merged_tree, merged_root


# ═══════════════════════════════════════════════════════
# 3. Adjacent-Node Lookup
# ═══════════════════════════════════════════════════════

def _get_adjacent_nodes(
    trees: dict,
    node_id: str,
    tokenizer,
    max_left: int = 1,
    max_right: int = 1,
) -> List[Tuple[str, int]]:
    """Return sibling nodes adjacent to *node_id* within its parent.

    Siblings are sorted by ``order_index``.  Up to *max_left* nodes to
    the left and *max_right* nodes to the right are returned, each
    paired with its estimated token length.

    Args:
        trees:     The tree dict containing all nodes.
        node_id:   The target node whose neighbours are requested.
        tokenizer: A tiktoken ``Encoding`` instance used to count tokens.
        max_left:  Maximum number of left (preceding) siblings.
        max_right: Maximum number of right (following) siblings.

    Returns:
        List of ``(adjacent_node_id, token_length)`` tuples.
        Left neighbours are listed first, then right neighbours.
    """
    TOKEN_OVERHEAD = 40

    node_data = trees.get(node_id)
    if not node_data:
        return []

    parent_id = node_data.get("parent_id")
    if parent_id is None or parent_id not in trees:
        return []

    list_child_id = trees[parent_id]["child_id"]
    if node_id not in list_child_id:
        return []

    # Sort children by order_index
    children_with_order = []
    for child_id in list_child_id:
        if child_id in trees:
            children_with_order.append(
                (trees[child_id].get("order_index", 0), child_id)
            )
    children_with_order.sort()
    sorted_child_ids = [cid for _, cid in children_with_order]

    try:
        current_index = sorted_child_ids.index(node_id)
    except ValueError:
        # node_id was filtered out during the order-index resolution
        return []

    adjacent: List[Tuple[str, int]] = []

    # Left neighbours
    for i in range(1, max_left + 1):
        idx = current_index - i
        if idx >= 0:
            adj_id = sorted_child_ids[idx]
            content = trees[adj_id]["content"]
            token_len = len(tokenizer.encode(content)) + TOKEN_OVERHEAD
            adjacent.append((adj_id, token_len))

    # Right neighbours
    for i in range(1, max_right + 1):
        idx = current_index + i
        if idx < len(sorted_child_ids):
            adj_id = sorted_child_ids[idx]
            content = trees[adj_id]["content"]
            token_len = len(tokenizer.encode(content)) + TOKEN_OVERHEAD
            adjacent.append((adj_id, token_len))

    return adjacent


# ═══════════════════════════════════════════════════════
# 4. Context-Length Budget Allocation
# ═══════════════════════════════════════════════════════

def validate_tree_with_context_length(
    merged_tree: List[dict],
    merged_root: List[str],
    list_node_id: List[str],
    context_length: int,
    docs_info: Optional[dict] = None,
    top_n: int = 3,
    include_remaining_nodes: bool = False,
) -> Tuple[List[dict], List[str], dict]:
    """Allocate a token budget across documents by re-ranking priority.

    **Algorithm outline:**

    1. Group *list_node_id* by their ``document_id``, ordering documents
       by the highest-ranked node they contain.
    2. **Top N documents** — greedily fit: main nodes → summary →
       adjacent sibling nodes, each consuming from a shared budget.
    3. **Remaining documents** — fit summary only (and optionally nodes
       if *include_remaining_nodes* is ``True``).
    4. Prune the merged trees so only allocated nodes (plus their
       ancestor chains) remain.

    Args:
        merged_tree:            List of tree dicts (mutated in-place).
        merged_root:            Corresponding root ids.
        list_node_id:           Node ids ordered by re-ranking score
                                (highest first).
        context_length:         Total token budget.
        docs_info:              ``{doc_id: {"summary": str, ...}}``.
        top_n:                  Number of top documents to get full
                                treatment.
        include_remaining_nodes: Whether to include nodes from lower-
                                ranked documents after their summaries.

    Returns:
        (merged_tree, merged_root, context_allocation)

        ``context_allocation`` maps ``doc_id`` → ``{nodes_to_keep,
        summary, adjacent_nodes, tree_idx, root_id}``.
    """
    tokenizer = get_encoder("gpt-4o")
    remaining_budget = context_length if context_length is not None else float("inf")
    TOKEN_OVERHEAD = 40

    if docs_info is None:
        docs_info = {}

    # ------------------------------------------------------------------
    # Step 1: Group nodes by document_id, rank documents by best node
    # ------------------------------------------------------------------
    doc_node_groups: Dict[str, List[str]] = {}
    doc_first_rank: Dict[str, int] = {}
    doc_tree_info: Dict[str, Tuple[int, str]] = {}

    for rank_idx, node_id in enumerate(list_node_id):
        for tree_idx, trees in enumerate(merged_tree):
            if node_id in trees:
                node_data = trees[node_id]
                root_id = (
                    merged_root[tree_idx]
                    if tree_idx < len(merged_root)
                    else None
                )
                if root_id and root_id in trees:
                    doc_id = trees[root_id].get("document_id")
                else:
                    doc_id = node_data.get("document_id")

                if doc_id is not None:
                    if doc_id not in doc_node_groups:
                        doc_node_groups[doc_id] = []
                        doc_first_rank[doc_id] = rank_idx
                        doc_tree_info[doc_id] = (tree_idx, root_id)
                    doc_node_groups[doc_id].append(node_id)
                break

    # Sort documents by their best (lowest) rank index
    sorted_doc_ids = sorted(
        doc_node_groups.keys(), key=lambda d: doc_first_rank[d]
    )

    context_allocation: Dict[str, dict] = {}

    # ------------------------------------------------------------------
    # Step 2: Top N documents — main nodes → summary → adjacent nodes
    # ------------------------------------------------------------------
    top_doc_ids = sorted_doc_ids[:top_n]
    rest_doc_ids = sorted_doc_ids[top_n:]

    for doc_id in top_doc_ids:
        tree_idx, root_id = doc_tree_info[doc_id]
        trees = merged_tree[tree_idx]
        node_ids_in_doc = doc_node_groups[doc_id]

        alloc: Dict[str, Any] = {
            "nodes_to_keep": set(),
            "summary": None,
            "adjacent_nodes": set(),
            "tree_idx": tree_idx,
            "root_id": root_id,
        }

        # 2a: Add main nodes in re-ranking order
        added_main_nodes: List[str] = []
        for nid in node_ids_in_doc:
            if nid not in trees:
                continue
            content = trees[nid]["content"]
            token_len = len(tokenizer.encode(content)) + TOKEN_OVERHEAD
            if remaining_budget >= token_len:
                alloc["nodes_to_keep"].add(nid)
                added_main_nodes.append(nid)
                remaining_budget -= token_len

                # Include parent node to preserve tree structure
                parent_id = trees[nid].get("parent_id")
                if (
                    parent_id
                    and parent_id in trees
                    and parent_id not in alloc["nodes_to_keep"]
                ):
                    parent_content = trees[parent_id]["content"]
                    parent_token_len = (
                        len(tokenizer.encode(parent_content)) + TOKEN_OVERHEAD
                    )
                    if remaining_budget >= parent_token_len:
                        alloc["nodes_to_keep"].add(parent_id)
                        remaining_budget -= parent_token_len
            else:
                # Budget exceeded — stop adding nodes for this document
                break

        # 2b: Summary (higher priority than adjacent nodes)
        summary_text = (
            docs_info.get(doc_id, {}).get("summary") if docs_info else None
        )
        if summary_text and remaining_budget > 0:
            summary_tokens = (
                len(tokenizer.encode(summary_text)) + TOKEN_OVERHEAD
            )
            if remaining_budget >= summary_tokens:
                alloc["summary"] = summary_text
                remaining_budget -= summary_tokens

        # 2c: Adjacent sibling nodes with remaining budget
        if remaining_budget > 0:
            for nid in added_main_nodes:
                adj_nodes = _get_adjacent_nodes(
                    trees, nid, tokenizer, max_left=1, max_right=1
                )
                for adj_id, adj_token_len in adj_nodes:
                    if (
                        adj_id not in alloc["nodes_to_keep"]
                        and adj_id not in alloc["adjacent_nodes"]
                    ):
                        if remaining_budget >= adj_token_len:
                            alloc["adjacent_nodes"].add(adj_id)
                            remaining_budget -= adj_token_len

        context_allocation[doc_id] = alloc

    # ------------------------------------------------------------------
    # Step 3: Remaining documents — summary (+ optionally nodes)
    # ------------------------------------------------------------------
    for doc_id in rest_doc_ids:
        tree_idx, root_id = doc_tree_info[doc_id]
        trees = merged_tree[tree_idx]
        node_ids_in_doc = doc_node_groups[doc_id]

        alloc = {
            "nodes_to_keep": set(),
            "summary": None,
            "adjacent_nodes": set(),
            "tree_idx": tree_idx,
            "root_id": root_id,
        }

        # 3a: Summary only
        summary_text = (
            docs_info.get(doc_id, {}).get("summary") if docs_info else None
        )
        if summary_text and remaining_budget > 0:
            summary_tokens = (
                len(tokenizer.encode(summary_text)) + TOKEN_OVERHEAD
            )
            if remaining_budget >= summary_tokens:
                alloc["summary"] = summary_text
                remaining_budget -= summary_tokens

        # 3b: Optionally add nodes (no adjacent expansion)
        if include_remaining_nodes and remaining_budget > 0:
            for nid in node_ids_in_doc:
                if nid not in trees:
                    continue
                content = trees[nid]["content"]
                token_len = len(tokenizer.encode(content)) + TOKEN_OVERHEAD
                if remaining_budget >= token_len:
                    alloc["nodes_to_keep"].add(nid)
                    remaining_budget -= token_len

                    parent_id = trees[nid].get("parent_id")
                    if (
                        parent_id
                        and parent_id in trees
                        and parent_id not in alloc["nodes_to_keep"]
                    ):
                        parent_content = trees[parent_id]["content"]
                        parent_token_len = (
                            len(tokenizer.encode(parent_content))
                            + TOKEN_OVERHEAD
                        )
                        if remaining_budget >= parent_token_len:
                            alloc["nodes_to_keep"].add(parent_id)
                            remaining_budget -= parent_token_len
                else:
                    break

        context_allocation[doc_id] = alloc

    # ------------------------------------------------------------------
    # Step 4: Prune trees based on allocation
    # ------------------------------------------------------------------
    for doc_id, alloc in context_allocation.items():
        tree_idx = alloc["tree_idx"]
        trees = merged_tree[tree_idx]

        # All nodes to keep: main + adjacent
        all_keep: Set[str] = alloc["nodes_to_keep"] | alloc["adjacent_nodes"]

        # Always keep the root if any descendant is kept
        root_id = alloc["root_id"]
        if all_keep and root_id and root_id in trees:
            all_keep.add(root_id)

        # Walk up the ancestor chain so intermediate nodes stay connected
        ancestors_to_add: Set[str] = set()
        for nid in list(all_keep):
            current = nid
            while current in trees:
                pid = trees[current].get("parent_id")
                if pid and pid in trees and pid not in all_keep:
                    ancestors_to_add.add(pid)
                    current = pid
                else:
                    break
        all_keep.update(ancestors_to_add)

        # Remove leaf nodes that are not in the keep-set
        nodes_to_remove = [
            nid
            for nid, value in trees.items()
            if nid not in all_keep and len(value.get("child_id", [])) == 0
        ]

        for nid in nodes_to_remove:
            trees.pop(nid, None)

        for nid, value in trees.items():
            value["child_id"] = [
                cid for cid in value.get("child_id", []) if cid not in nodes_to_remove
            ]

    # Rebuild merged_root to reflect any removed roots
    new_merged_root: List[str] = []
    for root_id in merged_root:
        for trees in merged_tree:
            if root_id in trees:
                new_merged_root.append(root_id)
                break

    return merged_tree, new_merged_root, context_allocation


# ═══════════════════════════════════════════════════════
# 5. Tree → Plain-Text Rendering
# ═══════════════════════════════════════════════════════

def get_text_from_tree(tree_dict: dict, root_id: str, cite: bool = False) -> str:
    """Render a tree dict as a depth-first plain-text string.

    Args:
        tree_dict: ``{node_id: {content, child_id, order_index, ...}}``.
        root_id:   The node id to start traversal from.
        cite:      If ``True``, wrap **leaf** content in
                   ``<cite>node_id</cite>`` tags.

    Returns:
        Concatenated text of all nodes in depth-first order.
    """

    def dfs(node_id: str) -> str:
        node = tree_dict[node_id]
        content = node["content"].strip()
        child_ids = node["child_id"]

        if content:
            if cite and not child_ids:
                content = f"<cite>{node_id}</cite>\n{content}\n\n"
            else:
                content = f"{content}\n"

        # Sort children by order_index before recursing
        order_indices = [tree_dict[cid]["order_index"] for cid in child_ids]
        sorted_children = [
            cid for _, cid in sorted(zip(order_indices, child_ids))
        ]
        for cid in sorted_children:
            content += dfs(cid)

        return content

    return dfs(root_id)


# ═══════════════════════════════════════════════════════
# 6. High-Level Context Assembly
# ═══════════════════════════════════════════════════════

async def get_context(
    conn,
    list_node: List[str],
    parent_map: dict,
    find_child_nodes_recursive_func: Callable,
    docs_info: dict,
    cite: bool = False,
    level: int = 2,
    context_length: Optional[int] = None,
) -> Dict[str, list]:
    """Build context data for a list of matched nodes.

    For each node, the function reconstructs its tree (ancestor path +
    recursive children), merges overlapping trees, applies the token-
    budget allocation, and returns parallel lists of context text,
    document metadata, and summaries.

    Args:
        conn:   Database connection (async SQLAlchemy session).
        list_node: Node ids ordered by relevance (highest first).
        parent_map: ``{node_id: [row_tuple, ...]}``, output of
                    ``_build_context_maps``.
        find_child_nodes_recursive_func:
                    Async function ``(conn, parent_id) → [child_rows]``.
        docs_info:  ``{doc_id: {"summary": str, "issue_date": ...}}``.
        cite:       Whether to wrap leaf content in ``<cite>`` tags.
        level:      Tree expansion depth. ``2`` checks if the node is a
                    branch before expanding; ``1`` always expands.
        context_length: Total token budget (``None`` = unlimited).

    Returns:
        ``{"context": [...], "document_name": [...],
          "department": [...], "document_title": [...],
          "document_id": [...], "summary": [...]}``
    """
    list_tree: List[dict] = []
    list_root: List[str] = []

    for node_id in list_node:
        path = parent_map[node_id]
        if len(path) > 1:
            if level == 2:
                is_branch = await find_child_nodes(conn, node_id)
                if len(is_branch) == 0:
                    path = path[:-1]
                path += await find_child_nodes_recursive_func(conn, path[-1][0])
            elif level == 1:
                path += await find_child_nodes_recursive_func(conn, path[-1][0])

            tree_dict, root_id = path_to_dict_and_root(path)
        else:
            path += await find_child_nodes_recursive_func(conn, path[0][0])
            tree_dict, root_id = path_to_dict_and_root(path)

        list_tree.append(tree_dict)
        list_root.append(root_id)

    # Keep backup copies because merge_trees mutates via pop(0)
    list_tree_backup = [dict(t) for t in list_tree]
    list_root_backup = list(list_root)

    merged_tree, merged_root = merge_trees(list_tree, list_root)

    context_allocation: dict = {}
    try:
        merged_tree, merged_root, context_allocation = (
            validate_tree_with_context_length(
                merged_tree=merged_tree,
                merged_root=merged_root,
                list_node_id=list_node,
                context_length=context_length,
                docs_info=docs_info,
            )
        )
    except Exception as e:
        logger.error(
            "validate_tree_with_context_length error: %s with list_node_id: %s",
            e,
            list_node,
        )
        merged_tree, merged_root = merge_trees(list_tree_backup, list_root_backup)

    data: Dict[str, list] = {
        "context": [],
        "document_name": [],
        "department": [],
        "document_title": [],
        "document_id": [],
        "summary": [],
    }

    for tree_dict, root in zip(merged_tree, merged_root):
        if root not in tree_dict:
            logger.warning("Root %s not found in tree_dict, skipping", root)
            continue

        document_id = tree_dict[root]["document_id"]
        alloc = context_allocation.get(document_id)

        context = get_text_from_tree(tree_dict, root, cite)
        summary = alloc["summary"] if alloc else None

        # Skip if there is neither context text nor summary
        if not context and not summary:
            continue

        data["context"].append(context)
        data["document_name"].append(tree_dict[root]["document_name"])
        data["department"].append(tree_dict[root]["bot_id"])
        data["document_title"].append(tree_dict[root]["document_title"])
        data["document_id"].append(document_id)
        data["summary"].append(summary)

    return data


async def get_context_from_nodes(
    db,
    final_leaf: List[str],
    parent_map: dict,
    find_child_nodes_recursive_func: Callable,
    get_issue_date_summary_func: Callable,
    citing: bool = False,
    level: int = 2,
    context_length: Optional[int] = None,
) -> str:
    """Orchestrate context retrieval and format it as a single string.

    This is the top-level entry-point called by the engine.  It:
      1. Extracts unique ``document_ids`` from ``parent_map``.
      2. Fetches issue dates and summaries for those documents.
      3. Delegates to ``get_context`` for tree building / budget allocation.
      4. Formats each document's context into a human-readable block
         grouped by source (``bot_id``).

    Args:
        db:         Database connection (async SQLAlchemy session).
        final_leaf: Leaf node ids ordered by relevance (highest first).
        parent_map: ``{node_id: [row_tuple, ...]}``.
        find_child_nodes_recursive_func:
                    Async ``(conn, parent_id) → [child_rows]``.
        get_issue_date_summary_func:
                    Async ``(conn, doc_ids) → {doc_id: {issue_date, summary}}``.
        citing:     Wrap leaf content in ``<cite>`` tags.
        level:      Tree expansion depth (see ``get_context``).
        context_length: Total token budget (``None`` = unlimited).

    Returns:
        A single formatted string containing all document contexts,
        grouped by source/department.
    """
    # Collect unique document_ids from the parent map
    doc_ids: List[str] = []
    for node_id in final_leaf:
        path = parent_map[node_id]
        doc_ids.append(path[-1][5])

    doc_ids = list(set(doc_ids))
    logger.info("doc_ids: %s", doc_ids)

    # Fetch issue dates and summaries
    docs_info = await get_issue_date_summary_func(db, doc_ids)

    data = await get_context(
        conn=db,
        list_node=final_leaf,
        parent_map=parent_map,
        find_child_nodes_recursive_func=find_child_nodes_recursive_func,
        docs_info=docs_info,
        cite=citing,
        level=level,
        context_length=context_length,
    )

    contexts = data["context"]
    document_names = data["document_name"]
    sources = data["department"]
    document_titles = data["document_title"]
    document_ids = data["document_id"]
    summaries = data["summary"]

    # Build per-document items with metadata
    items: List[Dict[str, Any]] = []
    for context, document_name, source, document_title, document_id, summary in zip(
        contexts, document_names, sources, document_titles, document_ids, summaries
    ):
        issue_date = None
        if document_id in docs_info:
            issue_date = docs_info[document_id]["issue_date"]
            logger.info("Document id: %s, issue date: %s", document_id, issue_date)

        items.append(
            {
                "context": context,
                "document_name": document_name,
                "source": source,
                "document_title": document_title,
                "document_id": document_id,
                "issue_date": issue_date,
                "summary": summary,
            }
        )

    # Group formatted blocks by source (bot_id / department)
    source_blocks: Dict[str, str] = {}
    for item in items:
        block = "===== Document =====\n"
        block += f'### Document Name: {item["document_name"]}\n'
        if item["issue_date"]:
            block += f'### Issue Date: {item["issue_date"]}\n'
        if item["summary"]:
            block += f'### Summary: \n{item["summary"]}\n'
        if item["context"]:
            block += "### Content: \n"
            block += item["context"] + "\n"

        if item["source"] not in source_blocks:
            source_blocks[item["source"]] = "--------------------\n"
        source_blocks[item["source"]] += block + "\n"

    # Combine all source blocks into a single output string
    final_cont = ""
    for value in source_blocks.values():
        final_cont += value + "\n\n"

    return final_cont
