from __future__ import annotations

import asyncio
import signal
import sys

from chatbot.entrypoints.container import build_container


async def run_poller(interval_seconds: float = 60.0) -> None:
    container = build_container()
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    sys.stdout.write(
        f"Poller started (flow={container.flow_registry.active_version}, "
        f"interval={interval_seconds}s)\n"
    )
    sys.stdout.flush()

    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except TimeoutError:
            pass

    sys.stdout.write("Poller shutting down gracefully.\n")
    sys.stdout.flush()


def main() -> None:
    asyncio.run(run_poller())


if __name__ == "__main__":
    main()
