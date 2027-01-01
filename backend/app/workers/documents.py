"""Process waiting documents: python -m app.workers.documents [--once]"""

import argparse
import asyncio
import logging

from sqlalchemy import select, text

from app.core.logging import configure_logging
from app.database.session import dispose_engine, new_session, set_tenant
from app.models.records import Document
from app.rag.pipeline import process
from app.workers.stopping import pause, stop_event

log = logging.getLogger("auditmind.worker")


async def process_next() -> bool:
    """Claim and process one document. False when nothing is waiting."""
    async with new_session() as session:
        claimed = (await session.execute(text("SELECT * FROM claim_document()"))).first()
        await session.commit()  # the claim is visible to other workers from here
    if claimed is None:
        return False
    async with new_session() as session:
        await set_tenant(session, claimed.tenant_id)
        query = select(Document).where(Document.id == claimed.document_id)
        try:
            document = await session.scalar(query)
            await process(session, document)
            await session.commit()
        except Exception:
            log.exception("Processing failed for document %s", claimed.document_id)
            await session.rollback()
            document = await session.scalar(query)
            document.status = "uploaded" if document.attempts < 3 else "failed"
            document.note = "Processing error" if document.status == "failed" else None
            await session.commit()
    return True


async def run(once: bool) -> None:
    done, stop = 0, stop_event()
    while not stop.is_set():
        if await process_next():
            done += 1
            if done % 50 == 0:
                log.info("Processed %d documents", done)
        elif once:
            break
        else:
            await pause(stop, 2)
    log.info("Stopping after %d documents", done)
    await dispose_engine()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="stop when the queue is empty")
    configure_logging()
    asyncio.run(run(parser.parse_args().once))
