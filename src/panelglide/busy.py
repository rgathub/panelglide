"""How much hard work goes on at the same time. The rest waits a little, and is then refused, so that the server stays free for all else."""
import functools
import threading
import weakref
from asyncio import get_running_loop
from contextlib import contextmanager

import anyio
from fastapi.concurrency import run_in_threadpool

BUSY = "The server is busy. Try again in a moment"


class Busy(Exception):
    """Too much is going on already."""


class Turns:
    """At most `most` at the same time. Others wait up to `wait` seconds, of which no more than `waiting` can."""

    def __init__(self, most, wait=0, waiting=100):
        self.free, self.wait, self.waiting = threading.BoundedSemaphore(most), wait, threading.BoundedSemaphore(waiting)

    @contextmanager
    def turn(self):
        if not self.free.acquire(blocking=False):
            if not self.waiting.acquire(blocking=False):
                raise Busy(BUSY)
            try:
                if not self.free.acquire(timeout=self.wait):
                    raise Busy(BUSY)
            finally:
                self.waiting.release()
        try:
            yield
        finally:
            self.free.release()


class Room:
    """For the functions behind addresses. Those that wait here take none of the threads that all requests share."""

    def __init__(self, most, wait):
        self.most, self.wait = most, wait
        self.limits = weakref.WeakKeyDictionary()       # one for each event loop, of which only tests have several

    def work(self, call):
        @functools.wraps(call)
        async def waits(*args, **values):
            limit = self.limits.setdefault(get_running_loop(), anyio.CapacityLimiter(self.most))
            me = object()
            try:
                with anyio.fail_after(self.wait):
                    await limit.acquire_on_behalf_of(me)
            except TimeoutError:
                raise Busy(BUSY) from None
            try:
                return await run_in_threadpool(call, *args, **values)
            finally:
                limit.release_on_behalf_of(me)
        return waits


BOOKS = Room(4, 20)         # reading the text of books
READING = Turns(4, 3, 8)    # the same, where it is only a part of what is asked
FETCHING = Turns(4, 10, 8)      # pictures from the internet
PICTURES = Room(8, 30)      # pages and covers
