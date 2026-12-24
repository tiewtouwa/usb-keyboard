"""Android chroot USB keyboard and relative mouse. No changes to Android's functions."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import stat
import subprocess
import time
import tempfile

RUN = Path('/run/usb-keyboard')
STATE = RUN / 'restore.json'
UDCS = Path('/sys/class/udc')
BOOT = Path('/proc/sys/kernel/random/boot_id')
RELEASE_RETRY = .5
# Boot keyboard: 8 modifier bits, reserved byte, six key slots and LED output.
KEYBOARD = bytes.fromhex("""
05 01 09 06 a1 01 05 07 19 e0 29 e7 15 00 25 01
75 01 95 08 81 02 95 01 75 08 81 03 95 05 75 01
05 08 19 01 29 05 91 02 95 01 75 03 91 03 95 06
75 08 15 00 25 65 05 07 19 00 29 65 81 00 c0
""")
# Three buttons, signed relative X/Y and vertical wheel.
MOUSE = bytes.fromhex("""
05 01 09 02 a1 01 09 01 a1 00 05 09 19 01 29 03
15 00 25 01 95 03 75 01 81 02 95 01 75 05 81 03
05 01 09 30 09 31 09 38 15 81 25 7f 75 08 95 03
81 06 c0 c0
""")
FUNCTIONS = [('hid.keyboard', 1, 8, KEYBOARD), ('hid.mouse', 2, 4, MOUSE)]


# Report IDs inside each application collection share one interrupt IN endpoint.
COMBINED = (KEYBOARD[:6] + bytes([0x85, 1]) + KEYBOARD[6:] +
            MOUSE[:6] + bytes([0x85, 2]) + MOUSE[6:])
SHARED = [('hid.combined', 0, 9, COMBINED)]


def read(path):
    return path.read_text().strip()


def put(path, value):
    data = value if isinstance(value, bytes) else (str(value) + '\n').encode()
    with path.open('wb', buffering=0) as stream:
        if stream.write(data) != len(data):
            raise OSError('USB 配置写入不完整')


@contextmanager
def configfs(base_override=None):
    custom = base_override or os.environ.get('USB_KEYBOARD_CONFIGFS')
    if custom:
        base = Path(custom)
        if not base.is_absolute() or not (base / 'usb_gadget').is_dir():
            raise RuntimeError('USB_KEYBOARD_CONFIGFS 必须指向包含 usb_gadget 的 ConfigFS 挂载点')
        yield base / 'usb_gadget'
        return
    for base in (Path('/config'), Path('/sys/kernel/config')):
        if (base / 'usb_gadget').is_dir():
            yield base / 'usb_gadget'
            return
    # Each invocation gets its own mount so a concurrent probe cannot unmount
    # the configuration being used by the web service.
    base = Path(tempfile.mkdtemp(prefix='cfg-', dir=RUN))
    try:
        subprocess.run(['mount', '-t', 'configfs', '-o', 'nosuid,nodev,noexec',
                        'configfs', str(base)], check=True)
        try:
            if not (base / 'usb_gadget').is_dir():
                raise RuntimeError('内核未提供 USB Gadget ConfigFS')
            yield base / 'usb_gadget'
        finally:
            subprocess.run(['umount', str(base)], check=True)
    finally:
        if not base.is_mount():
            base.rmdir()


def controller(name=None):
    devices = list(UDCS.iterdir()) if UDCS.is_dir() else []
    name = name or os.environ.get('USB_KEYBOARD_UDC')
    if name:
        devices = [dev for dev in devices if dev.name == name]
    if not devices:
        raise RuntimeError('未找到匹配的 USB 设备控制器，请检查 /sys/class/udc 和数据线模式')
    if len(devices) > 1:
        raise RuntimeError('检测到多个控制器，请用 USB_KEYBOARD_UDC 指定 probe 中的名称')
    return devices[0]


def active(root, udc):
    for gadget in root.iterdir():
        if read(gadget / 'UDC') == udc.name:
            return gadget
    return None


def spare_config(gadget):
    """Return the only empty configuration, leaving populated gadgets alone."""
    if (not (gadget / 'configs').is_dir() or not (gadget / 'functions').is_dir()
            or read(gadget / 'UDC') or any((gadget / 'functions').iterdir())):
        return None
    configs = list((gadget / 'configs').iterdir())
    if len(configs) != 1 or not configs[0].is_dir():
        return None
    if any(p.is_symlink() for p in configs[0].iterdir()):
        return None
    return configs[0]


def idle_gadget(root):
    """Reuse a spare. Removing a gadget root can break Android USB reporting."""
    name = os.environ.get('USB_KEYBOARD_GADGET')
    candidates = []
    for g in root.iterdir():
        if (name and g.name != name) or g.name == 'g1':
            continue
        cfg = spare_config(g)
        if cfg is not None:
            candidates.append((g, cfg))
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        raise RuntimeError('多个空闲 Gadget，请用 USB_KEYBOARD_GADGET 指定 probe 中的备用名称')
    raise RuntimeError('无匹配的空闲备用 Gadget，不能使用主配置 g1 或已占用的配置')


def uses_storage(gadget):
    return any(link.is_symlink() and 'mass_storage' in os.readlink(link)
               for link in (gadget / 'configs').glob('*/*'))


def probe():
    """Inspect names and bindings without writing USB attributes or reading serials."""
    info = {'controllers': [], 'gadgets': [], 'issues': []}
    if UDCS.is_dir():
        for dev in sorted(UDCS.iterdir()):
            info['controllers'].append(dict(name=dev.name, mode=read(dev / 'function'),
                                            state=read(dev / 'state')))
    try:
        info['udc'] = controller().name
    except RuntimeError as error:
        info['issues'].append(str(error))
    with configfs() as root:
        info['configfs'] = ('temporary' if root.parent.parent == RUN else str(root.parent))
        for g in sorted(root.iterdir()):
            cfg = spare_config(g)
            info['gadgets'].append(dict(name=g.name, bound=read(g / 'UDC'),
                                        configs=[c.name for c in (g / 'configs').iterdir()],
                                        empty_config=cfg.name if cfg else None,
                                        mass_storage=uses_storage(g)))
        try:
            g, cfg = idle_gadget(root)
            info['spare'] = g.name
            info['config'] = cfg.name
        except RuntimeError as error:
            info['issues'].append(str(error))
    return info


def settings(gadget, cfg):
    # Test VID/PID for local development, not a commercial allocation.
    values = {'idVendor': '0x1d6b', 'idProduct': '0x0104', 'bcdDevice': '0x0101',
              str(cfg.relative_to(gadget) / 'MaxPower'): '100'}
    if os.environ.get('USB_KEYBOARD_FULL_SPEED') == '1':
        if not (gadget / 'max_speed').is_file():
            raise RuntimeError('备用 Gadget 缺少 max_speed，不能限制为 USB 全速')
        values['max_speed'] = 'full-speed'
    product = 'strings/0x409/product'
    if (gadget / product).is_file() and read(gadget / product):
        values[product] = 'USB Keyboard and Mouse'
    return values


def setup(gadget, cfg, combined=False):
    devs = []
    for name, protocol, length, desc in (SHARED if combined else FUNCTIONS):
        fn = gadget / 'functions' / name
        fn.mkdir()
        put(fn / 'subclass', 0 if combined else 1)
        put(fn / 'protocol', protocol)
        put(fn / 'report_length', length)
        if (fn / 'no_out_endpoint').exists():
            put(fn / 'no_out_endpoint', 1)
        put(fn / 'report_desc', desc)
        if (fn / 'report_desc').read_bytes() != desc or int(read(fn / 'report_length')) != length:
            raise RuntimeError(f'{name} 描述符校验失败')
        devs.append(tuple(map(int, read(fn / 'dev').split(':'))))
        (cfg / name).symlink_to(fn)
    return devs


def cleanup(gadget, cfg, combined=False):
    for name, *_ in (SHARED if combined else FUNCTIONS):
        (cfg / name).unlink(missing_ok=True)
        fn = gadget / 'functions' / name
        if fn.is_dir():
            fn.rmdir()


def combined_mode():
    return os.environ.get('USB_KEYBOARD_COMBINED') == '1'


def check():
    combined = combined_mode()
    with configfs() as root:
        udc = controller()
        old = active(root, udc)
        print(udc.name, read(udc / 'state'), '当前 USB:', old.name if old else '空闲')
        test, cfg = idle_gadget(root)
        print('空闲 USB 配置:', cfg.relative_to(root))
        try:
            print('键盘和鼠标设备号:', setup(test, cfg, combined))
        finally:
            cleanup(test, cfg, combined)
        if active(root, udc) != old:
            raise RuntimeError('检测时 USB 模式发生变化')
        print('HID 描述符已写入并回读，未切换 USB。')


def open_device(numbers):
    major, minor = numbers
    device = Path(f'/dev/hidg{minor}')
    for _ in range(60):
        if device.exists():
            break
        time.sleep(.01)
    if not device.exists():
        # Android ueventd may not have a rule for this device class.
        device = RUN / f'hidg{minor}'
        device.unlink(missing_ok=True)
        os.mknod(device, stat.S_IFCHR | 0o600, os.makedev(major, minor))
    fd = os.open(device, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    info = os.fstat(fd)
    if not stat.S_ISCHR(info.st_mode) or info.st_rdev != os.makedev(major, minor):
        os.close(fd)
        raise RuntimeError('HID 设备号不匹配')
    return fd


def write_report(fd, data):
    deadline = time.monotonic() + .35
    while True:
        try:
            if os.write(fd, data) != len(data):
                raise OSError('HID 写入不完整')
            return
        except BlockingIOError:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [fd], [], remaining)[1]:
                raise TimeoutError('电脑暂未接收 USB 输入')


def restore():
    if not STATE.exists():
        return
    data = json.loads(STATE.read_text())
    if data['boot'] == read(BOOT):
        with configfs(data.get('configfs')) as root:
            # Older restore records used g2/configs/b.1 exclusively.
            gadget = root / data.get('gadget', 'g2')
            cfg = gadget / 'configs' / data.get('config', 'b.1')
            udc = UDCS / data['udc']
            if gadget.exists() and read(gadget / 'UDC') == udc.name:
                put(gadget / 'UDC', '')
            if data['old'] and not active(root, udc):
                old = root / data['old']
                if not read(old / 'UDC'):
                    for attempt in range(8):
                        try:
                            put(old / 'UDC', udc.name)
                            break
                        except OSError:
                            if active(root, udc):
                                break
                            if attempt == 7:
                                raise
                            time.sleep(.15)
            if data['old'] and active(root, udc) != root / data['old']:
                raise RuntimeError(f"未能恢复 {data['old']} 到 {udc.name}，请检查 USB 绑定冲突")
            if gadget.exists() and read(gadget / 'UDC'):
                raise RuntimeError(f"备用配置 {gadget.name} 正在使用，已保留恢复记录")
            cleanup(gadget, cfg, data.get('combined', False))
            for path, value in data['original'].items():
                if read(gadget / path) != value:
                    put(gadget / path, value)
    for path in RUN.glob('hidg[0-9]*'):
        path.unlink()
    STATE.unlink()


class Devices:
    def __init__(self, udc=None):
        self.udc = controller(udc)
        self.combined = combined_mode()
        self.fds = []
        self.name = None
        self.drag_until = 0
        self.release_due = {}

    def status(self):
        mode = read(self.udc / 'function')
        state = read(self.udc / 'state')
        on = bool(self.fds) and mode == self.name
        return dict(on=on, ready=on and state == 'configured', state=state,
                    mode=mode, drag=bool(self.drag_until), pending=STATE.exists())

    def enable(self):
        if self.status()['on']:
            return
        self.disable()
        try:
            with configfs() as root:
                gadget, cfg = idle_gadget(root)
                self.name = gadget.name
                values = settings(gadget, cfg)
                original = {path: read(gadget / path) for path in values}
                old = active(root, self.udc)
                if old and uses_storage(old):
                    raise RuntimeError('虚拟 U 盘正在使用，请先在电脑上安全弹出并关闭 U 盘模式')
                temp = STATE.with_suffix('.tmp')
                temp.write_text(json.dumps({
                    'boot': read(BOOT), 'udc': self.udc.name,
                    'gadget': gadget.name, 'config': cfg.name,
                    'configfs': os.environ.get('USB_KEYBOARD_CONFIGFS'),
                    'combined': self.combined, 'old': old.name if old else None, 'original': original,
                }))
                temp.replace(STATE)
                for path, value in values.items():
                    put(gadget / path, value)
                numbers = setup(gadget, cfg, self.combined)
                if active(root, self.udc) != old:
                    raise RuntimeError('Android 正在切换 USB，请稍后再试')
                if old:
                    put(old / 'UDC', '')
                put(gadget / 'UDC', self.udc.name)
                for dev in numbers:
                    self.fds.append(open_device(dev))
                if not self.status()['on']:
                    raise RuntimeError('Android 已接管 USB，请重试')
        except BaseException:
            self.disable()
            raise

    def disable(self):
        self.tick(force=True)
        self.release_due.clear()
        while self.fds:
            os.close(self.fds.pop())
        restore()

    def require_host(self):
        if not self.status()['ready']:
            raise RuntimeError('请等电脑识别 USB 键鼠后再操作')

    def report(self, report_id, payload):
        if self.combined:
            write_report(self.fds[0], bytes([report_id]) + payload)
        else:
            write_report(self.fds[report_id - 1], payload)

    def release(self, report_id):
        # Keep a retry scheduled until the neutral report has been written.
        if report_id == 2:
            self.drag_until = 0
        self.release_due[report_id] = time.monotonic() + RELEASE_RETRY
        self.require_host()
        self.report(report_id, bytes(8 if report_id == 1 else 4))
        del self.release_due[report_id]

    def prepare_input(self):
        # A failed modifier release must not turn the next click into a shortcut.
        self.require_host()
        for report_id in list(self.release_due):
            self.release(report_id)

    @contextmanager
    def keystroke(self):
        self.prepare_input()
        try:
            yield
        finally:
            self.release(1)

    def key(self, code, modifiers):
        if not 0 <= code <= 101 or not 0 <= modifiers <= 15:
            raise ValueError('无效键值')
        with self.keystroke():
            self.report(1, bytes([modifiers, 0, code, 0, 0, 0, 0, 0]))
            time.sleep(.024)

    def unicode_char(self, system, point):
        # One request per character keeps held modifiers local to this operation.
        if system not in (0, 1, 2) or not 32 <= point <= (0x10ffff if system == 0 else 0xffff):
            raise ValueError('系统或 Unicode 码位不受支持')
        if 0x7f <= point <= 0x9f or 0xd800 <= point <= 0xdfff:
            raise ValueError('不支持控制字符或代理码位')
        digits = '0123456789abcdef'
        codes = [39, *range(30, 39), *range(4, 10)]
        if system == 1:  # Windows Alt+Hex uses keypad plus and keypad digits.
            codes[:10] = [98, *range(89, 98)]
        keys = [codes[digits.index(c)] for c in f'{point:04x}']
        if system == 0:  # Linux Ctrl+Shift+U, hex, Space.
            self.key(24, 3)
            for code in keys:
                self.key(code, 0)
            self.key(44, 0)
            return
        if system == 1:
            keys.insert(0, 87)
        alt = bytes([4]) + bytes(7)  # Left Alt / Option
        with self.keystroke():
            self.report(1, alt)
            for code in keys:
                time.sleep(.012)
                self.report(1, bytes([4, 0, code]) + bytes(5))
                time.sleep(.024)
                self.report(1, alt)

    def mouse(self, buttons, dx, dy, wheel):
        if not 0 <= buttons <= 7 or any(abs(n) > 127 for n in (dx, dy, wheel)):
            raise ValueError('无效鼠标数据')
        if not buttons and (self.drag_until or 2 in self.release_due):
            self.release(2)
            if not (dx or dy or wheel):
                return
        self.prepare_input()
        self.report(2, bytes([buttons, dx & 255, dy & 255, wheel & 255]))
        self.drag_until = time.monotonic() + 4 if buttons else 0

    def tick(self, force=False):
        now = time.monotonic()
        if self.drag_until and (force or now >= self.drag_until):
            self.release_due[2] = now
        for report_id, deadline in list(self.release_due.items()):
            if not force and now < deadline:
                continue
            try:
                self.release(report_id)
            except (OSError, RuntimeError):
                pass  # release() already scheduled the next attempt.
