"""Document-level metrics shared by the retrieval evaluation tests."""

from __future__ import annotations

from collections.abc import Sequence


def compute_retrieval_metrics(
    retrieved_doc_ids: Sequence[str],
    expected_doc_ids: Sequence[str],
    k_cutoffs: tuple[int, ...] = (1, 3, 5),
) -> dict[str, float]:
    """Calculate document-level Recall@K, Precision@K, and reciprocal rank."""
    relevant_doc_ids = set(expected_doc_ids)
    if not relevant_doc_ids:
        raise ValueError("expected_doc_ids must contain at least one document.")

    unique_ranked_doc_ids = list(dict.fromkeys(retrieved_doc_ids))
    metrics: dict[str, float] = {}

    for k in k_cutoffs:
        relevant_retrieved = sum(doc_id in relevant_doc_ids for doc_id in unique_ranked_doc_ids[:k])
        metrics[f"recall@{k}"] = relevant_retrieved / len(relevant_doc_ids)
        metrics[f"precision@{k}"] = relevant_retrieved / k

    first_relevant_rank = next(
        (
            rank
            for rank, doc_id in enumerate(unique_ranked_doc_ids, start=1)
            if doc_id in relevant_doc_ids
        ),
        None,
    )
    metrics["mrr"] = 1.0 / first_relevant_rank if first_relevant_rank else 0.0
    return metrics
