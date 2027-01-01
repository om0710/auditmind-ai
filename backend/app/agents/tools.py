"""Least-privilege tools. Each agent may call only what is listed here; every call is logged.

All tools are read-only and scoped to the tenant given by the server, never by a model.
"""

import time
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.contracts import Agent
from app.knowledge_graph import repository as graph
from app.rag import citations, search

ALLOWED: dict[Agent, set[str]] = {
    Agent.INVOICE: {"get_document_text"},
    Agent.CONTRACT: {"search_documents", "verify_quote"},
    Agent.POLICY: {"search_documents", "verify_quote"},
    Agent.VENDOR: {"get_vendor_history", "get_graph_signals"},
    Agent.EVIDENCE: {"search_documents", "verify_quote"},
    Agent.VERIFICATION: {"verify_quote"},
}
MAX_CALLS = 24


class ToolError(Exception):
    pass


class Toolbox:
    def __init__(self, session: AsyncSession, tenant_id: uuid.UUID, agent: Agent, case):
        self.session, self.tenant_id, self.agent, self.case = session, tenant_id, agent, case
        self.calls: list[dict] = []

    async def call(self, name: str, **arguments):
        """Every attempt is recorded, including refused and failed ones."""
        started = time.perf_counter()
        entry = {"tool": name, "ok": False,
                 "arguments": {k: str(v)[:120] for k, v in arguments.items()}}
        try:
            if name not in ALLOWED.get(self.agent, set()):
                raise ToolError(f"{self.agent} is not allowed to use {name}")
            if len(self.calls) >= MAX_CALLS:
                raise ToolError("Tool call limit reached")
            result = await getattr(self, f"_{name}")(**arguments)
            entry["ok"] = True
            return result
        except Exception as exc:
            entry["error"] = type(exc).__name__
            raise
        finally:
            entry["ms"] = round((time.perf_counter() - started) * 1000)
            if len(self.calls) <= MAX_CALLS:  # bounded, even if an agent keeps trying
                self.calls.append(entry)

    async def _search_documents(self, query: str, kind: str | None = None,
                                document_id: uuid.UUID | None = None, limit: int = 4):
        return await search.search(self.session, self.tenant_id, query, limit, kind, document_id)

    async def _verify_quote(self, chunk_id: uuid.UUID, quote: str):
        return await citations.verify_quote(self.session, self.tenant_id, chunk_id, quote)

    async def _get_document_text(self, document_id: uuid.UUID) -> str:
        return "\n".join(p.text for p in self.case.pages.get(document_id, []))

    async def _get_vendor_history(self, vendor_id: uuid.UUID) -> dict:
        return self.case.vendor_history(vendor_id)

    async def _get_graph_signals(self, vendor_id: uuid.UUID) -> list[dict]:
        return await graph.vendor_signals(self.session, self.tenant_id, vendor_id)
