"""The factory's workforce: a Temporal worker hosting workflows + activities."""

from __future__ import annotations

import asyncio
import concurrent.futures
import os

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Worker

from factory.orchestration.activities import ALL_ACTIVITIES
from factory.orchestration.workflows import ProjectWorkflow, TicketWorkflow

TASK_QUEUE = "factory"


def temporal_address() -> str:
    return os.environ.get("TEMPORAL_ADDRESS", "localhost:7233")


async def connect() -> Client:
    return await Client.connect(temporal_address(), data_converter=pydantic_data_converter)


async def run_worker(stop_event: asyncio.Event | None = None) -> None:
    client = await connect()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        worker = Worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[ProjectWorkflow, TicketWorkflow],
            activities=ALL_ACTIVITIES,
            activity_executor=executor,
        )
        if stop_event is None:
            await worker.run()
        else:
            async with worker:
                await stop_event.wait()


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
