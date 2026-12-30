import asyncio
import os
import queue
import random
import threading
import time
import uuid


def put(into: queue.Queue[tuple[int, int]], me: int) -> None:
    for i in range(300):
        into.put((me, i))
        time.sleep(random.random() / 10000)


async def shell(me: int) -> bytes:
    process = await asyncio.create_subprocess_exec("sh", "-c", f"echo {me}; date", stdout=asyncio.subprocess.PIPE)
    return (await process.communicate())[0]


async def shells() -> None:
    print(await asyncio.gather(*map(shell, range(5))))


into: queue.Queue[tuple[int, int]] = queue.Queue()
threads = [threading.Thread(target=put, args=(into, me)) for me in range(4)]
for thread in threads:
    thread.start()
order = [into.get() for _ in range(1200)]
print(hash(tuple(order)), uuid.uuid4(), time.time(), os.getpid())
asyncio.run(shells())
