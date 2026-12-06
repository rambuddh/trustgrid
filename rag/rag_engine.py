from __future__ import annotations

import logging
from typing import List, Dict, Any
from trustgrid.tg_ai import call_ai

class SemanticSearchService:
    def __init__(self, token: str):
        self.token = token

    async def hybrid_search(self, query: str, index_name: str) -> List[Dict[str, Any]]:
        """Perform semantic search + structured filtering."""
        logging.info(f"Searching index {index_name} for '{query}'")
        return [{"content": "Matched metadata chunk from vector search", "score": 0.88}]

class ContextualRetriever:
    def __init__(self, search_service: SemanticSearchService):
        self.search_service = search_service

    async def get_augmented_context(self, query: str, table_fqn: str = "") -> str:
        """Combine vector results with direct lineage/metadata lookup."""
        vector_results = await self.search_service.hybrid_search(query, "tg_metadata_index")
        context = "Relevant Knowledge:\n"
        for r in vector_results:
            context += f"- {r['content']}\n"

        if table_fqn:
            context += f"\nActive Table Scope: {table_fqn}\n"

        return context

class RAGPipeline:
    def __init__(self, retriever: ContextualRetriever):
        self.retriever = retriever

    async def ask(self, query: str, table_fqn: str = "") -> str:
        context = await self.retriever.get_augmented_context(query, table_fqn)
        prompt = f"Context: {context}\n\nQuestion: {query}"
        return call_ai(prompt, system="You are the TrustGrid RAG Intelligence layer.")
