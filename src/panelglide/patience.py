"""How long a connection may take to say what it wants. One that never finishes would else stay open, until there is no room for others."""
from uvicorn.protocols.http.h11_impl import H11Protocol

HEADERS = 30        # seconds for the first line and the headers of a request
MOST = 1000         # connections at the same time. The others are told to come back


class Patient(H11Protocol):
    due = None

    def _waits(self):
        """Whether no request is being answered."""
        return self.cycle is None or self.cycle.response_complete

    def _expect(self):
        if not self._waits():
            self._forget()
        elif self.due is None:
            self.due = self.loop.call_later(HEADERS, self._late)

    def _forget(self):
        if self.due:
            self.due.cancel()
            self.due = None

    def _late(self):
        self.due = None
        if self._waits():
            self.transport.close()

    def connection_made(self, transport):
        super().connection_made(transport)
        self._expect()

    def data_received(self, data):
        super().data_received(data)
        self._expect()

    def connection_lost(self, exc):
        self._forget()
        super().connection_lost(exc)
