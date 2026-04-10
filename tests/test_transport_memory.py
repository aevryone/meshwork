"""Tests for InProcessTransport."""

import threading
import time

from meshwork.transport.memory import InProcessTransport


class TestInProcessTransport:
    def test_publish_subscribe(self):
        transport = InProcessTransport()
        transport.start()
        received = []

        transport.subscribe("ch1", lambda data: received.append(data))
        transport.publish("ch1", b"hello")

        assert len(received) == 1
        assert received[0] == b"hello"
        transport.stop()

    def test_multi_subscriber(self):
        transport = InProcessTransport()
        transport.start()
        r1, r2 = [], []

        transport.subscribe("ch1", lambda d: r1.append(d))
        transport.subscribe("ch1", lambda d: r2.append(d))
        transport.publish("ch1", b"msg")

        assert len(r1) == 1
        assert len(r2) == 1
        transport.stop()

    def test_unsubscribe(self):
        transport = InProcessTransport()
        transport.start()
        received = []
        cb = lambda d: received.append(d)

        transport.subscribe("ch1", cb)
        transport.unsubscribe("ch1", cb)
        transport.publish("ch1", b"msg")

        assert len(received) == 0
        transport.stop()

    def test_separate_channels(self):
        transport = InProcessTransport()
        transport.start()
        r1, r2 = [], []

        transport.subscribe("ch1", lambda d: r1.append(d))
        transport.subscribe("ch2", lambda d: r2.append(d))
        transport.publish("ch1", b"for ch1")

        assert len(r1) == 1
        assert len(r2) == 0
        transport.stop()

    def test_stop_clears(self):
        transport = InProcessTransport()
        transport.start()
        transport.subscribe("ch1", lambda d: None)
        transport.stop()

        received = []
        transport.publish("ch1", b"msg")
        assert len(received) == 0
