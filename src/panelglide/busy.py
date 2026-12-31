"""How much hard work goes on at the same time. The rest waits a little, and is then refused, so that the server stays free for all else."""
import contextvars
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


class NotKept(Exception):
    """This picture has to be made first."""


ONLY_KEPT = contextvars.ContextVar("only_kept", default=False)      # whether a picture may not be made now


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

    def pictures(self, call):
        """The same, but what is in the cache does not wait for what is not."""
        def kept(*args, **values):
            ONLY_KEPT.set(True)     # in a context of its own, which each call in a thread gets
            return call(*args, **values)
        make = self.work(call)

        @functools.wraps(call)
        async def first(*args, **values):
            try:
                return await run_in_threadpool(kept, *args, **values)
            except NotKept:
                return await make(*args, **values)
        return first


BOOKS = Room(4, 20)         # reading the text of books
EXPORTS = Room(1, 60)       # reading many books, for the notes in them. Those who read a book do not wait for it
READING = Turns(4, 3, 4)    # as BOOKS, where it is only a part of what is asked
COPIES = Turns(4, 20, 8)       # copies of a file with its details in it
FETCHING = Turns(4, 10, 4)      # pictures from the internet
PICTURES = Room(8, 60)      # pages and covers
