"""Run queued investigations: python -m app.workers.investigations [--once]"""

import argparse
import asyncio

from app.core.logging import configure_logging
from app.database.session import dispose_engine
from app.orchestration.runner import process_next
from app.workers.stopping import pause, stop_event


async def run(once: bool) -> None:
    stop = stop_event()
    while not stop.is_set():
        if not await process_next():
            if once:
                break
            await pause(stop, 1)
    await dispose_engine()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="stop when the queue is empty")
    configure_logging()
    asyncio.run(run(parser.parse_args().once))
