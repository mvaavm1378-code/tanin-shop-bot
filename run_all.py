# -*- coding: utf-8 -*-
"""Single Render Web Service launcher with isolated, supervised child services."""
import asyncio
import logging
import os
import random

import bot_tanin_payment as telegram_bot
import bale_bot as bale_bot
import sms_outbox_worker as sms_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("tanin-supervisor")

# Telegram/httpx may log full Bot API URLs (which contain the bot token).
# Keep request URLs and credentials out of routine application logs.
for _logger_name in ("httpx", "httpcore", "telegram.ext.ExtBot", "telegram.bot"):
    logging.getLogger(_logger_name).setLevel(logging.WARNING)

RESTART_BASE_SECONDS = max(1, int(os.getenv("SERVICE_RESTART_BASE_SECONDS", "3")))
RESTART_MAX_SECONDS = max(RESTART_BASE_SECONDS, int(os.getenv("SERVICE_RESTART_MAX_SECONDS", "60")))


async def supervise(name, factory):
    """Keep one service alive without taking down its sibling services."""
    failures = 0
    while True:
        try:
            log.info("Starting child service: %s", name)
            await factory()
            # These services are designed to run indefinitely. A clean return is
            # therefore unexpected and should be treated the same as a crash.
            raise RuntimeError("service returned unexpectedly")
        except asyncio.CancelledError:
            log.info("Child service cancellation requested: %s", name)
            raise
        except Exception:
            failures += 1
            delay = min(RESTART_MAX_SECONDS, RESTART_BASE_SECONDS * (2 ** min(failures - 1, 6)))
            # Small jitter avoids synchronized reconnect storms across services.
            delay = min(RESTART_MAX_SECONDS, delay + random.uniform(0, min(2, delay * 0.2)))
            log.exception("Child service %s stopped; restarting in %.1f seconds (failure %s).", name, delay, failures)
            await asyncio.sleep(delay)


async def main():
    services = (
        ("telegram-webhook", telegram_bot.async_main),
        ("bale-polling", bale_bot.main),
        ("sms-outbox-scheduler", sms_worker.run_forever),
    )
    tasks = [asyncio.create_task(supervise(name, factory), name=f"supervisor:{name}")
             for name, factory in services]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Combined service stopped by operator.")
