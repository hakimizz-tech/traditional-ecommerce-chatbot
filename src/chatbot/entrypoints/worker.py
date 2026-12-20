from __future__ import annotations

import asyncio
import signal
import sys

from chatbot.entrypoints.container import build_container


async def run_worker() -> None:
    container = build_container()
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    sys.stdout.write(
        f"Worker started (flow={container.flow_registry.active_version}, "
        f"queue={container.settings.courier_queue_url})\n"
    )
    sys.stdout.flush()

    await stop_event.wait()

    sys.stdout.write("Worker shutting down gracefully; unacked messages remain on queue.\n")
    sys.stdout.flush()


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
