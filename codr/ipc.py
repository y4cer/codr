"""Bounded, per-user Unix socket. JSON contains counters only."""

import fcntl
import json
import os
from pathlib import Path
import queue
import selectors
import socket
import stat
import threading


def socket_path():
    base = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return Path(base) / f"little-coder-{os.getuid()}" / "activity.sock"


class ActivityServer:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else socket_path()
        self.events = queue.Queue(maxsize=256)
        self.stop_event = threading.Event()
        self.thread = None
        self.listener = None
        self.lock_fd = None

    def start(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.path.parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError(f"socket directory must be owned by you and mode 0700: {self.path.parent}")
        self.lock_fd = os.open(self.path.parent / "instance.lock",
                               os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.lock_fd)
            self.lock_fd = None
            raise RuntimeError("Little Coder is already running") from None
        try:
            if self.path.is_symlink():
                raise RuntimeError("refusing a symlink at the socket path")
            if self.path.exists():
                if not stat.S_ISSOCK(self.path.stat().st_mode):
                    raise RuntimeError("socket path is occupied by a regular file")
                self.path.unlink()
            self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.listener.bind(str(self.path))
            os.chmod(self.path, 0o600)
            self.listener.listen(8)
            self.listener.setblocking(False)
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
        except Exception:
            if self.listener:
                self.listener.close()
            os.close(self.lock_fd)
            self.lock_fd = None
            raise
        return self

    def _run(self):
        with selectors.DefaultSelector() as selector:
            selector.register(self.listener, selectors.EVENT_READ, None)
            try:
                while not self.stop_event.is_set():
                    for key, _ in selector.select(timeout=0.1):
                        if key.fileobj is self.listener:
                            conn, _ = self.listener.accept()
                            conn.setblocking(False)
                            if len(selector.get_map()) > 16:
                                conn.close()
                            else:
                                selector.register(conn, selectors.EVENT_READ, bytearray())
                            continue
                        conn, buffer = key.fileobj, key.data
                        try:
                            chunk = conn.recv(4096)
                            if not chunk:
                                raise ConnectionError()
                            buffer.extend(chunk)
                            if len(buffer) > 4096:
                                raise ConnectionError()
                            while b"\n" in buffer:
                                line, _, rest = buffer.partition(b"\n")
                                buffer[:] = rest
                                try:
                                    event = json.loads(line)
                                    self.events.put_nowait(event)
                                except (ValueError, UnicodeError, queue.Full):
                                    pass
                        except (OSError, ConnectionError):
                            selector.unregister(conn)
                            conn.close()
            finally:
                for key in list(selector.get_map().values()):
                    if key.fileobj is not self.listener:
                        key.fileobj.close()

    def drain(self, game):
        # tick BEFORE new events, so the first heartbeat cannot credit past idle time.
        game.tick()
        for _ in range(256):
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            game.receive(event)

    def close(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=2)
        if self.listener:
            self.listener.close()
        if self.lock_fd is not None:
            self.path.unlink(missing_ok=True)
            os.close(self.lock_fd)
            self.lock_fd = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *_):
        self.close()
