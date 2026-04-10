"""Tests for Unix socket transport."""

import os
import tempfile
import time
import threading

import pytest

from meshwork.transport.socket import SocketTransport


class TestSocketTransport:
    def setup_method(self):
        self._sock_path = os.path.join(tempfile.gettempdir(), f"meshwork_test_{os.getpid()}.sock")

    def teardown_method(self):
        if os.path.exists(self._sock_path):
            os.unlink(self._sock_path)

    def test_start_stop(self):
        transport = SocketTransport(socket_path=self._sock_path)
        transport.start()
        assert os.path.exists(self._sock_path)
        transport.stop()
        assert not os.path.exists(self._sock_path)

    def test_local_publish_subscribe(self):
        """In-process pub/sub still works (without remote clients)."""
        transport = SocketTransport(socket_path=self._sock_path)
        transport.start()
        received = []

        transport.subscribe("ch1", lambda d: received.append(d))
        transport.publish("ch1", b"hello")

        assert len(received) == 1
        assert received[0] == b"hello"
        transport.stop()

    def test_multi_subscriber(self):
        transport = SocketTransport(socket_path=self._sock_path)
        transport.start()
        r1, r2 = [], []

        transport.subscribe("ch1", lambda d: r1.append(d))
        transport.subscribe("ch1", lambda d: r2.append(d))
        transport.publish("ch1", b"msg")

        assert len(r1) == 1
        assert len(r2) == 1
        transport.stop()

    def test_unsubscribe(self):
        transport = SocketTransport(socket_path=self._sock_path)
        transport.start()
        received = []
        cb = lambda d: received.append(d)

        transport.subscribe("ch1", cb)
        transport.unsubscribe("ch1", cb)
        transport.publish("ch1", b"msg")

        assert len(received) == 0
        transport.stop()

    def test_separate_channels(self):
        transport = SocketTransport(socket_path=self._sock_path)
        transport.start()
        r1, r2 = [], []

        transport.subscribe("ch1", lambda d: r1.append(d))
        transport.subscribe("ch2", lambda d: r2.append(d))
        transport.publish("ch1", b"for ch1")

        assert len(r1) == 1
        assert len(r2) == 0
        transport.stop()

    def test_client_connection(self):
        """Test a client connecting and sending a message."""
        import socket as sock_mod
        import struct
        import json

        transport = SocketTransport(socket_path=self._sock_path)
        transport.start()
        received = []
        transport.subscribe("remote_ch", lambda d: received.append(d))

        # Give server time to start accepting
        time.sleep(0.1)

        # Connect as a client
        client = sock_mod.socket(sock_mod.AF_UNIX, sock_mod.SOCK_STREAM)
        client.connect(self._sock_path)

        # Send a framed message
        payload = json.dumps({"channel": "remote_ch", "data": "from_client"}).encode()
        frame = struct.pack("!I", len(payload)) + payload
        client.sendall(frame)
        time.sleep(0.2)

        client.close()
        transport.stop()

        assert len(received) == 1
        assert received[0] == b"from_client"
