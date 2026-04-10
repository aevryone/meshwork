"""Unix domain socket transport for inter-process messaging."""

from __future__ import annotations

import json
import os
import socket
import struct
import threading
from typing import Callable

from meshwork.transport import TransportBase

_HEADER_FMT = "!I"
_HEADER_SIZE = struct.calcsize(_HEADER_FMT)


class SocketTransport(TransportBase):
    def __init__(self, socket_path: str = "/tmp/meshwork.sock", **kwargs):
        self._socket_path = socket_path
        self._subscribers: dict[str, list[Callable[[bytes], None]]] = {}
        self._lock = threading.Lock()
        self._server_sock: socket.socket | None = None
        self._running = False
        self._accept_thread: threading.Thread | None = None
        self._clients: list[socket.socket] = []

    def publish(self, channel: str, data: bytes) -> None:
        with self._lock:
            callbacks = list(self._subscribers.get(channel, []))
        for cb in callbacks:
            cb(data)

        frame = self._make_frame(channel, data)
        with self._lock:
            dead = []
            for client in self._clients:
                try:
                    client.sendall(frame)
                except OSError:
                    dead.append(client)
            for c in dead:
                self._clients.remove(c)

    def subscribe(self, channel: str, callback: Callable[[bytes], None]) -> None:
        with self._lock:
            if channel not in self._subscribers:
                self._subscribers[channel] = []
            self._subscribers[channel].append(callback)

    def unsubscribe(self, channel: str, callback: Callable[[bytes], None]) -> None:
        with self._lock:
            if channel in self._subscribers:
                try:
                    self._subscribers[channel].remove(callback)
                except ValueError:
                    pass

    def start(self) -> None:
        if os.path.exists(self._socket_path):
            os.unlink(self._socket_path)

        self._server_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server_sock.bind(self._socket_path)
        self._server_sock.listen(16)
        self._server_sock.settimeout(1.0)
        self._running = True

        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()

    def stop(self) -> None:
        self._running = False
        if self._server_sock:
            self._server_sock.close()
        with self._lock:
            for c in self._clients:
                try:
                    c.close()
                except OSError:
                    pass
            self._clients.clear()
            self._subscribers.clear()
        if os.path.exists(self._socket_path):
            os.unlink(self._socket_path)

    def _accept_loop(self) -> None:
        while self._running:
            try:
                client, _ = self._server_sock.accept()
                with self._lock:
                    self._clients.append(client)
                threading.Thread(target=self._client_loop, args=(client,), daemon=True).start()
            except socket.timeout:
                continue
            except OSError:
                break

    def _client_loop(self, client: socket.socket) -> None:
        try:
            while self._running:
                header = self._recv_exact(client, _HEADER_SIZE)
                if not header:
                    break
                length = struct.unpack(_HEADER_FMT, header)[0]
                payload = self._recv_exact(client, length)
                if not payload:
                    break
                try:
                    frame = json.loads(payload)
                    channel = frame["channel"]
                    data = frame["data"].encode()
                    with self._lock:
                        callbacks = list(self._subscribers.get(channel, []))
                    for cb in callbacks:
                        cb(data)
                except (json.JSONDecodeError, KeyError):
                    pass
        except OSError:
            pass
        finally:
            with self._lock:
                if client in self._clients:
                    self._clients.remove(client)
            client.close()

    @staticmethod
    def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
        data = b""
        while len(data) < n:
            chunk = sock.recv(n - len(data))
            if not chunk:
                return None
            data += chunk
        return data

    @staticmethod
    def _make_frame(channel: str, data: bytes) -> bytes:
        payload = json.dumps({"channel": channel, "data": data.decode()}).encode()
        return struct.pack(_HEADER_FMT, len(payload)) + payload
