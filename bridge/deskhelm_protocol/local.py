"""Private in-process endpoint for a Bridge and its local peers."""
from queue import Empty, Queue
import socket


class LocalEndpoint:
    def __init__(self) -> None:
        self.pending: Queue[socket.socket] = Queue()

    def connect(self) -> socket.socket:
        client, server = socket.socketpair()
        self.pending.put(server)
        return client

    def accept(self, timeout: float) -> socket.socket:
        try:
            return self.pending.get(timeout=timeout)
        except Empty:
            raise TimeoutError from None
