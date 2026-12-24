"""Offline tests. These use regular files and a loopback-only mock USB server."""
import http.client
import json
import os
from pathlib import Path
import runpy
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import gadget

from gadget import Devices
from http.server import HTTPServer

cli = runpy.run_path(str(Path(__file__).with_name('keyboard')))
Handler = cli['Handler']


class FakeDevices(Devices):
    def __init__(self):
        self.combined = False
        self.files = [tempfile.TemporaryFile(), tempfile.TemporaryFile()]
        self.fds = [f.fileno() for f in self.files]
        self.drag_until = 0
        self.release_due = {}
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
        web.pin, web.retry_at, web.devices = '000000', {}, self.devices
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

    def test_shared_reports(self):
        d = self.devices
        d.combined = True
        d.fds = d.fds[:1]
        d.key(4, 2)
        d.mouse(1, -1, 2, -3)
        d.mouse(0, 0, 0, 0)
        self.assertEqual(d.data(0), bytes([1, 2, 0, 4]) + bytes(5) +
                         bytes([1]) + bytes(8) + bytes([2, 1, 255, 2, 253, 2]) + bytes(4))

    def test_shared_release_on_failure(self):
        self.devices.combined = True
        with patch('gadget.write_report', side_effect=[TimeoutError(), None]) as write:
            with self.assertRaises(TimeoutError):
                self.devices.key(4, 0)
            self.assertEqual(write.call_args.args[1], bytes([1]) + bytes(8))

    @patch('gadget.time.sleep')
    def test_retry_only_failed_release(self, sleep):
        d = self.devices
        d.combined = True
        d.fds = d.fds[:1]
        for action, before_release in ((lambda: d.key(4, 1), 1),
                                       (lambda: d.unicode_char(2, 65), 9)):
            with patch('gadget.time.monotonic', return_value=10) as clock, \
                 patch('gadget.write_report', side_effect=[None]*before_release + [TimeoutError(), None]) as write:
                with self.assertRaises(TimeoutError):
                    action()
                d.tick()
                self.assertEqual(write.call_count, before_release + 1)
                clock.return_value += gadget.RELEASE_RETRY
                d.tick()
                self.assertEqual(write.call_args.args, (d.fds[0], bytes([1]) + bytes(8)))
                self.assertEqual(write.call_count, before_release + 2)
                self.assertFalse(d.release_due)

    def test_retry_drag_release_after_disconnect(self):
        d = self.devices
        d.combined = True
        d.fds = d.fds[:1]
        with patch('gadget.time.monotonic', return_value=10) as clock:
            d.mouse(1, 0, 0, 0)
            clock.return_value += 4
            with patch('gadget.write_report', side_effect=TimeoutError()):
                d.tick()
            self.assertFalse(d.status()['drag'])
            d.enabled = False
            clock.return_value += gadget.RELEASE_RETRY
            d.tick()
            d.enabled = True
            clock.return_value += gadget.RELEASE_RETRY
            d.tick()
            self.assertFalse(d.release_due)
            self.assertEqual(d.data(0), bytes([2, 1, 0, 0, 0, 2, 0, 0, 0, 0]))

    def test_failed_release_before_next_drag(self):
        d = self.devices
        d.mouse(1, 0, 0, 0)
        with patch('gadget.write_report', side_effect=TimeoutError()):
            with self.assertRaises(TimeoutError):
                d.mouse(0, 0, 0, 0)
        d.mouse(1, 0, 0, 0)
        self.assertFalse(d.release_due)
        self.assertEqual(d.data(1), bytes([1]) + bytes(7) + bytes([1, 0, 0, 0]))

    @patch('gadget.time.sleep')
    def test_failed_modifier_release_before_click(self, sleep):
        d = self.devices
        d.combined = True
        d.fds = d.fds[:1]
        with patch('gadget.write_report', side_effect=[None, TimeoutError()]):
            with self.assertRaises(TimeoutError):
                d.key(4, 1)
        self.assertEqual(self.post('/click', [1]), 200)
        self.assertEqual(d.data(0), bytes([1]) + bytes(8) + bytes([2, 1, 0, 0, 0, 2, 0, 0, 0, 0]))
        self.assertFalse(d.release_due)

    @patch('gadget.time.sleep')
    def test_key_preserves_active_drag(self, sleep):
        d = self.devices
        d.mouse(1, 0, 0, 0)
        d.key(4, 0)
        self.assertTrue(d.status()['drag'])
        self.assertEqual(d.data(1), bytes([1, 0, 0, 0]))

    def test_network_address(self):
        self.assertEqual(cli['LISTEN'], '0.0.0.0')
        handler = Handler.__new__(Handler)
        handler.connection = Mock()
        handler.connection.getsockname.return_value = ('192.168.1.25', 8765)
        handler.client_address = ('10.1.2.3', 45678)
        handler.server = self.web
        handler.respond = Mock()
        handler.path = '/'
        handler.headers = http.client.HTTPMessage()
        handler.headers['Host'] = '192.168.1.25:8765'
        handler.do_GET()
        self.assertEqual(handler.respond.call_args.kwargs['mime'], 'text/html')
        handler.path = '/state'
        handler.headers['Origin'] = 'http://192.168.1.25:8765'
        handler.headers['Content-Type'] = 'application/json'
        handler.headers['Content-Length'] = '2'
        handler.headers['X-Pin'] = self.web.pin
        handler.rfile = Mock()
        handler.rfile.read.return_value = b'[]'
        self.assertEqual(self.post('/state', [], pin='111111'), 401)
        self.assertEqual(self.post('/state', []), 429)
        handler.do_POST()
        handler.respond.assert_called_with(dict(self.devices.status(), version=cli['VERSION']))
        handler.headers.replace_header('Host', 'example.com:8765')
        handler.do_POST()
        handler.respond.assert_called_with({}, 403)

    @patch('gadget.time.sleep')
    def test_unicode_linux(self, sleep):
        self.assertEqual(self.post('/unicode', [0, ord('你')]), 200)
        data = self.devices.data(0)
        self.assertEqual(data[::16], bytes([3, 0, 0, 0, 0, 0]))
        self.assertEqual(data[2::16], bytes([24, 33, 9, 35, 39, 44]))
        for i in range(8, len(data), 16):
            self.assertEqual(data[i:i+8], bytes(8))

    @patch('gadget.time.sleep')
    def test_unicode_alt(self, sleep):
        for mode, keys in [(1, [87, 92, 9, 94, 98]), (2, [33, 9, 35, 39])]:
            self.devices.files[0].seek(0)
            self.devices.files[0].truncate()
            self.assertEqual(self.post('/unicode', [mode, ord('你')]), 200)
            data = self.devices.data(0)
            self.assertEqual(data[::8], bytes([4]*(1+2*len(keys))+[0]))
            self.assertEqual(data[10::16][:-1], bytes(keys))
            self.assertEqual(data[-8:], bytes(8))

    def test_unicode_reject(self):
        for args in ([3, 65], [1, 0x10000], [2, 0x1f600], [0, 0xd800],
                     [0, 0x110000], [0, 13], [0, True]):
            self.assertEqual(self.post('/unicode', args), 409)
        self.assertFalse(self.devices.data(0))

    def test_unicode_release_on_error(self):
        with patch('gadget.write_report', side_effect=[None, OSError(), None]) as write:
            self.assertEqual(self.post('/unicode', [1, 65]), 409)
            self.assertEqual(write.call_args.args[1], bytes(8))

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


class DiscoveryTest(unittest.TestCase):
    """A synthetic sysfs / configfs tree, with no calls to mount or real USB."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base / 'usb_gadget'
        self.udcs = base / 'udcs'
        self.udcs.mkdir()
        self.root.mkdir()
        self.add_controller('port.a')
        for change in (patch.dict(os.environ, {'USB_KEYBOARD_CONFIGFS': str(base)}, clear=True),
                       patch.object(gadget, 'UDCS', self.udcs),
                       patch.object(gadget, 'RUN', base),
                       patch.object(gadget, 'STATE', base / 'state.json'),
                       patch.object(gadget, 'BOOT', base / 'boot')):
            change.start()
            self.addCleanup(change.stop)
        gadget.BOOT.write_text('test-boot')

    def add_controller(self, name):
        d = self.udcs / name
        d.mkdir()
        (d / 'function').write_text('')
        (d / 'state').write_text('not attached')
        return d

    def slot(self, name, config='c.1', bound=''):
        g = self.root / name
        cfg = g / 'configs' / config
        cfg.mkdir(parents=True)
        (cfg / 'MaxPower').write_text('2')
        (g / 'functions').mkdir()
        (g / 'UDC').write_text(bound)
        for attr in ('idVendor', 'idProduct', 'bcdDevice'):
            (g / attr).write_text('0x0000')
        return g, cfg

    def test_bookmark(self):
        self.assertEqual(cli['URL'], 'http://127.0.0.1:8765/')

    def test_detect_nonstandard_names(self):
        self.slot('g1', bound='port.a')
        spare, cfg = self.slot('keyboard_spare', 'device.9')
        info = gadget.probe()
        self.assertEqual((info['spare'], info['config']), (spare.name, cfg.name))
        self.assertEqual(info['issues'], [])
        self.assertEqual(gadget.settings(spare, cfg)['configs/device.9/MaxPower'], '100')
        self.assertFalse(any((spare / 'functions').iterdir()))

    def test_ambiguous_and_manual_selection(self):
        self.add_controller('aux')
        self.slot('g2')
        self.slot('other')
        self.assertEqual(len(gadget.probe()['issues']), 2)
        os.environ.update(USB_KEYBOARD_UDC='aux', USB_KEYBOARD_GADGET='other')
        result = gadget.probe()
        self.assertEqual((result['udc'], result['spare']), ('aux', 'other'))
        os.environ['USB_KEYBOARD_GADGET'] = '../other'
        with self.assertRaises(RuntimeError):
            gadget.idle_gadget(self.root)

    def test_reject_primary_or_occupied(self):
        self.slot('g1')
        self.slot('busy', bound='port.a')
        g, _ = self.slot('reserved')
        (g / 'functions/ffs.adb').mkdir()
        _, cfg = self.slot('linked')
        (cfg / 'f1').symlink_to('missing')
        for name in ('', 'g1', 'busy', 'reserved', 'linked'):
            os.environ['USB_KEYBOARD_GADGET'] = name
            with self.assertRaises(RuntimeError):
                gadget.idle_gadget(self.root)

    def test_active_storage_never_unbound(self):
        old, cfg = self.slot('main', bound='port.a')
        (cfg / 'f1').symlink_to(old / 'functions/mass_storage.0')
        self.slot('spare')
        with self.assertRaisesRegex(RuntimeError, '虚拟 U 盘'):
            Devices().enable()
        self.assertEqual(gadget.read(old / 'UDC'), 'port.a')
        self.assertFalse(gadget.STATE.exists())

    def test_full_speed_requires_support_before_unbind(self):
        old, _ = self.slot('main', bound='port.a')
        spare, cfg = self.slot('spare')
        self.assertNotIn('max_speed', gadget.settings(spare, cfg))
        with patch.dict(os.environ, USB_KEYBOARD_FULL_SPEED='1'):
            with self.assertRaisesRegex(RuntimeError, 'max_speed'):
                Devices().enable()
        self.assertEqual(gadget.read(old / 'UDC'), 'port.a')
        self.assertFalse(gadget.STATE.exists())

    def test_full_speed_restore(self):
        old, _ = self.slot('main', bound='port.a')
        spare, cfg = self.slot('spare')
        speed = spare / 'max_speed'
        speed.write_text('super-speed-plus')
        self.assertNotIn('max_speed', gadget.settings(spare, cfg))
        (self.udcs / 'port.a/function').write_text('spare')
        with patch.dict(os.environ, USB_KEYBOARD_FULL_SPEED='1'), \
             patch.object(gadget, 'setup', return_value=[(1, 2), (1, 3)]), \
             patch.object(gadget, 'open_device', side_effect=lambda dev: os.open(os.devnull, os.O_WRONLY)):
            devices = Devices()
            devices.enable()
        try:
            self.assertEqual(gadget.read(speed), 'full-speed')
            self.assertEqual(gadget.read(spare / 'UDC'), 'port.a')
        finally:
            devices.disable()
        self.assertEqual(gadget.read(old / 'UDC'), 'port.a')
        self.assertEqual(gadget.read(speed), 'super-speed-plus')
        self.assertFalse(gadget.STATE.exists())

    def test_restore_conflict_preserves_record(self):
        old, _ = self.slot('main')
        self.slot('backup')
        busy, _ = self.slot('busy', bound='port.a')
        gadget.STATE.write_text(json.dumps(dict(boot='test-boot', udc='port.a',
            old='main', gadget='backup', config='c.1', original={})))
        with self.assertRaisesRegex(RuntimeError, '绑定冲突'):
            gadget.restore()
        self.assertTrue(gadget.STATE.exists())
        self.assertEqual(gadget.read(busy / 'UDC'), 'port.a')
        gadget.put(busy / 'UDC', '')
        gadget.restore()
        self.assertEqual(gadget.read(old / 'UDC'), 'port.a')
        self.assertFalse(gadget.STATE.exists())

    def test_shared_restore_after_open_failure(self):
        old, _ = self.slot('main', bound='port.a')
        spare, cfg = self.slot('backup')
        (spare / 'max_speed').write_text('high-speed')
        def setup_shared(g, c, combined):
            self.assertTrue(combined)
            self.assertEqual(gadget.read(g / 'max_speed'), 'full-speed')
            fn = g / 'functions/hid.combined'
            fn.mkdir()
            (c / fn.name).symlink_to(fn)
            return [(1, 2)]
        with patch.dict(os.environ, USB_KEYBOARD_COMBINED='1', USB_KEYBOARD_FULL_SPEED='1'), \
             patch.object(gadget, 'setup', setup_shared), \
             patch.object(gadget, 'open_device', side_effect=OSError('missing')):
            with self.assertRaisesRegex(OSError, 'missing'):
                Devices().enable()
        self.assertEqual(gadget.spare_config(spare), cfg)
        self.assertEqual(gadget.read(spare / 'max_speed'), 'high-speed')
        self.assertEqual(gadget.read(old / 'UDC'), 'port.a')
        self.assertFalse(gadget.STATE.exists())

    def test_restore_after_open_failure(self):
        old, _ = self.slot('main', bound='port.a')
        spare, cfg = self.slot('backup', 'usb.7')
        with patch.object(gadget, 'setup', return_value=[(1, 2)]), \
             patch.object(gadget, 'open_device', side_effect=OSError('device missing')):
            with self.assertRaisesRegex(OSError, 'device missing'):
                Devices().enable()
        self.assertEqual(gadget.read(old / 'UDC'), 'port.a')
        self.assertEqual(gadget.read(spare / 'UDC'), '')
        self.assertEqual(gadget.read(cfg / 'MaxPower'), '2')
        self.assertEqual(gadget.read(spare / 'idProduct'), '0x0000')
        self.assertFalse(gadget.STATE.exists())
