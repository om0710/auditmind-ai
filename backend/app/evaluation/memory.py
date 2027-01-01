"""Turn a generated dataset into the agents' `Records` without a database.

It runs the real seed loader against a stand-in session. Document text is taken from the
generator's lines, so file rendering, extraction and OCR are NOT exercised here.
"""

import uuid

from app.agents.data import TABLES, Records
from app.demo import render, seed
from app.demo.generator import Dataset
from app.models import records as m


class _Collector:
    def __init__(self):
        self.rows: list = []

    def add_all(self, objects) -> None:
        self.rows += objects

    async def flush(self) -> None:
        for row in self.rows:
            row.id = row.id or uuid.uuid4()


async def records_from(data: Dataset, monkey_tenant: uuid.UUID) -> tuple[Records, dict]:
    session, names = _Collector(), {d["filename"]: d for d in data.documents}
    documents: dict[uuid.UUID, dict] = {}

    async def store(_session, _tenant, _user, filename, _content, _kind):
        row = m.Document(id=uuid.uuid5(monkey_tenant, filename))
        documents[row.id] = names.get(filename)
        return row, False

    original, renderers = seed.documents.store, dict(render.RENDERERS)
    seed.documents.store = store
    render.RENDERERS.update({k: lambda lines: b"" for k in renderers})
    try:
        ids = await seed.load(session, monkey_tenant, data, uuid.uuid4())
    finally:
        seed.documents.store = original
        render.RENDERERS.update(renderers)

    tables = {model: [r for r in session.rows if type(r) is model] for model in TABLES}
    chunks, pages = [], []
    for document_id, document in documents.items():
        if document:
            text = "\n".join(document["lines"])
            chunks.append(m.DocumentChunk(id=uuid.uuid4(), document_id=document_id, ordinal=0,
                                          text=text))
            pages.append(m.DocumentPage(id=uuid.uuid4(), document_id=document_id, ordinal=0,
                                        text=text))
    return Records(tables, chunks, pages), ids
