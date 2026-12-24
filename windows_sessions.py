"""Windows Codex stdio transport and local session picker."""
import json
from pathlib import Path
from queue import Empty, Queue
import subprocess
from threading import Thread
import time


class StdioTransport:
    def __init__(self, executable, cwd):
        self.executable = executable
        self.cwd = cwd
        self.process = None
        self.lines = Queue()

    def connect(self):
        self.process = subprocess.Popen(
            [self.executable, "app-server", "--listen", "stdio://"],
            creationflags=subprocess.CREATE_NO_WINDOW,
            cwd=self.cwd, stderr=subprocess.DEVNULL, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def send_message(self, message):
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        self.process.stdin.flush()

    def receive_message(self, timeout_seconds):
        try:
            line = self.lines.get(timeout=timeout_seconds)
        except Empty:
            return None
        if line is None:
            raise EOFError("Codex app-server stopped")
        return json.loads(line)

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait()


def list_sessions(exe: str) -> list[tuple[str, str, Path]]:
    """Ask Codex for recent interactive threads without loading their conversations."""
    server = StdioTransport(exe, Path.cwd())
    server.connect()
    try:
        for request_id, method, params in (
            (1, "initialize", {"clientInfo": {"name": "deskhelm", "version": "0.11.0"},
                               "capabilities": {"experimentalApi": True}}),
            (2, "thread/list", {"limit": 50, "sortKey": "updated_at", "modelProviders": [],
                                "currentAccountOnly": True}),
        ):
            server.send_message({"method": method, "params": params, "id": request_id})
            deadline = time.monotonic() + 12
            while True:
                reply = server.receive_message(max(0, deadline - time.monotonic()))
                if reply is None:
                    raise TimeoutError(f"Codex {method} timed out")
                if reply.get("id") == request_id:
                    break
            if "error" in reply:
                raise RuntimeError(reply["error"]["message"])
            if method == "initialize":
                server.send_message({"method": "initialized", "params": {}})
        sessions = []
        for thread in reply["result"]["data"]:
            cwd = Path(thread["cwd"])
            if thread["status"]["type"] == "active" or not cwd.is_absolute() or not cwd.is_dir():
                continue
            title = thread.get("name") or thread.get("preview") or thread["id"]
            sessions.append((thread["id"], " ".join(title.split())[:90], cwd))
        return sessions
    finally:
        server.close()
