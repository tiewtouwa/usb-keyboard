"""Offline tests. These use regular files and a loopback-only mock USB server."""
import http.client
import json
from pathlib import Path
import runpy
import tempfile
import threading
import unittest

from gadget import Devices
from http.server import HTTPServer

Handler = runpy.run_path(str(Path(__file__).with_name('keyboard')))['Handler']


class FakeDevices(Devices):
    def __init__(self):
        self.files = [tempfile.TemporaryFile(), tempfile.TemporaryFile()]
        self.fds = [f.fileno() for f in self.files]
        self.drag_until = 0
        self.enabled = True

    def status(self):
        return dict(ready=self.enabled, on=self.enabled, drag=bool(self.drag_until))

    def enable(self):
        self.enabled = True

    def disable(self):
        self.enabled = False

    def data(self, i):
        self.files[i].seek(0)
        return self.files[i].read()


class KeyboardTest(unittest.TestCase):
    def setUp(self):
        self.devices = FakeDevices()
        for f in self.devices.files:
            self.addCleanup(f.close)
        web = self.web = HTTPServer(('127.0.0.1', 0), Handler)
        web.address = '127.0.0.1:' + str(web.server_port)
        web.pin, web.retry_at, web.devices = '000000', 0, self.devices
        worker = threading.Thread(target=web.serve_forever, args=(.01,), daemon=True)
        worker.start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)

    def post(self, path, data, pin='000000', origin=None):
        conn = http.client.HTTPConnection(self.web.address, timeout=3)
        headers = {'Content-Type':'application/json', 'X-Pin':pin,
                   'Origin':origin or 'http://' + self.web.address}
        try:
            conn.request('POST', path, json.dumps(data), headers)
            response = conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()

    def test_shortcut_then_release(self):
        self.assertEqual(self.post('/key', [6, 1]), 200)
        self.assertEqual(self.devices.data(0), bytes([1,0,6])+bytes(13))

    def test_mouse_movement_and_click(self):
        self.post('/mouse', [0,-127,17,-1])
        self.post('/click', [2])
        self.assertEqual(self.devices.data(1), bytes([0,129,17,255,2,0,0,0])+bytes(4))

    def test_drag_timeout(self):
        self.post('/mouse', [1,0,0,0])
        self.devices.drag_until = 1
        self.devices.tick()
        self.assertEqual(self.devices.data(1), bytes([1])+bytes(7))

    def test_invalid_inputs_and_disconnected(self):
        self.assertEqual(self.post('/key', [102,0]), 409)
        self.assertEqual(self.post('/mouse', [0,128,0,0]), 409)
        self.assertEqual(self.post('/disable', []), 200)
        self.assertEqual(self.post('/key', [4,0]), 409)
        self.assertFalse(self.devices.data(0) or self.devices.data(1))

    def test_origin_and_pin(self):
        self.assertEqual(self.post('/key', [4,0], origin='https://example.com'), 403)
        self.assertEqual(self.post('/key', [4,0], pin='111111'), 401)
        self.assertEqual(self.post('/key', [4,0]), 429)
        self.assertFalse(self.devices.data(0))
