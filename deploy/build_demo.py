"""Open the demo cases and check most of them, so visitors can see proof and money."""

import asyncio

from sqlalchemy import select

from app.api.deps import principal_for
from app.database.session import dispose_engine, new_session
from app.models.cases import Case
from app.orchestration.runner import process_next
from app.services import investigations

LEFT_UNCHECKED = 3  # so the "not checked yet" state is visible too


async def main() -> None:
    async with new_session() as session:
        who = await principal_for(session, "bpc.manager@example.com")
        await investigations.run_monitoring(session, who.tenant_id, who.user_id)
    async with new_session() as session:
        who = await principal_for(session, "bpc.manager@example.com")
        cases = list(await session.scalars(select(Case).order_by(Case.number)))
        for case in cases[:-LEFT_UNCHECKED]:
            who = await principal_for(session, "bpc.manager@example.com")
            await investigations.start(session, who.tenant_id, who.user_id, case)
    while await process_next(lambda: None):  # no language model
        pass
    await dispose_engine()
    print(f"Demo ready: {len(cases)} cases")


asyncio.run(main())
