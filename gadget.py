"""Android chroot USB keyboard and relative mouse. No changes to Android's functions."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import stat
import subprocess
import time

RUN = Path('/run/usb-keyboard')
STATE = RUN / 'restore.json'
# Android pre-creates a second gadget. Never create/remove gadget roots here.
NAME = 'g2'
CFG = 'configs/b.1'
SETTINGS = {'idVendor': '0x1d6b', 'idProduct': '0x0104',
            'bcdDevice': '0x0101', CFG + '/MaxPower': '100',
            'strings/0x409/product': 'USB Keyboard and Mouse'}
UDCS = Path('/sys/class/udc')
BOOT = Path('/proc/sys/kernel/random/boot_id')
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


def read(path):
    return path.read_text().strip()


def put(path, value):
    data = value if isinstance(value, bytes) else (str(value) + '\n').encode()
    with path.open('wb', buffering=0) as stream:
        if stream.write(data) != len(data):
            raise OSError('USB 配置写入不完整')


@contextmanager
def configfs():
    for base in (Path('/config'), Path('/sys/kernel/config')):
        if (base / 'usb_gadget').is_dir():
            yield base / 'usb_gadget'
            return
    base = RUN / 'config'
    base.mkdir(exist_ok=True)
    if not (base / 'usb_gadget').is_dir():
        subprocess.run(['mount', '-t', 'configfs', '-o', 'nosuid,nodev,noexec',
                        'configfs', str(base)], check=True)
    try:
        yield base / 'usb_gadget'
    finally:
        subprocess.run(['umount', str(base)], check=True)


def controller():
    devices = list(UDCS.iterdir())
    if len(devices) != 1:
        raise RuntimeError('需要一个可用的 USB 设备控制器')
    return devices[0]


def active(root, udc):
    for gadget in root.iterdir():
        if read(gadget / 'UDC') == udc.name:
            return gadget
    return None


def idle_gadget(root):
    g = root / NAME
    if (not (g / CFG).is_dir() or read(g / 'UDC') or
            any((g / 'functions').iterdir()) or
            list((g / 'configs').iterdir()) != [g / CFG] or
            any(p.is_symlink() for p in (g / CFG).iterdir())):
        raise RuntimeError('备用 USB 配置 g2 不存在或已被占用')
    return g


def setup(gadget):
    cfg = gadget / CFG
    devs = []
    for name, protocol, length, desc in FUNCTIONS:
        fn = gadget / 'functions' / name
        fn.mkdir()
        put(fn / 'subclass', 1)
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


def cleanup(gadget):
    cfg = gadget / CFG
    for name, *_ in FUNCTIONS:
        (cfg / name).unlink(missing_ok=True)
        fn = gadget / 'functions' / name
        if fn.is_dir():
            fn.rmdir()


def check():
    with configfs() as root:
        udc = controller()
        old = active(root, udc)
        print(udc.name, read(udc / 'state'), '当前 USB:', old.name if old else '空闲')
        test = idle_gadget(root)
        try:
            print('键盘和鼠标设备号:', setup(test))
        finally:
            cleanup(test)
        if active(root, udc) != old:
            raise RuntimeError('检测时 USB 模式发生变化')
        print('两个 HID 描述符均已写入并回读，未切换 USB。')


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
        with configfs() as root:
            gadget = root / NAME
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
            cleanup(gadget)
            for path, value in data['original'].items():
                if read(gadget / path) != value:
                    put(gadget / path, value)
    for path in RUN.glob('hidg[0-9]*'):
        path.unlink()
    STATE.unlink()


class Devices:
    def __init__(self):
        self.udc = controller()
        self.fds = []
        self.drag_until = 0

    def status(self):
        mode = read(self.udc / 'function')
        state = read(self.udc / 'state')
        on = bool(self.fds) and mode == NAME
        return dict(on=on, ready=on and state == 'configured', state=state,
                    mode=mode, drag=bool(self.drag_until), pending=STATE.exists())

    def enable(self):
        if self.status()['on']:
            return
        self.disable()
        try:
            with configfs() as root:
                gadget = idle_gadget(root)
                original = {path: read(gadget / path) for path in SETTINGS}
                old = active(root, self.udc)
                if old:
                    for link in (old / 'configs').glob('*/*'):
                        if link.is_symlink() and 'mass_storage' in os.readlink(link):
                            raise RuntimeError('虚拟 U 盘正在使用，请先在电脑上安全弹出并关闭 U 盘模式')
                temp = STATE.with_suffix('.tmp')
                temp.write_text(json.dumps(dict(boot=read(BOOT), udc=self.udc.name,
                                                old=old.name if old else None, original=original)))
                temp.replace(STATE)
                for path, value in SETTINGS.items():
                    put(gadget / path, value)
                numbers = setup(gadget)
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
        if self.drag_until:
            try:
                self.mouse(0, 0, 0, 0)
            except (OSError, RuntimeError):
                pass
        self.drag_until = 0
        while self.fds:
            os.close(self.fds.pop())
        restore()

    def require_host(self):
        if not self.status()['ready']:
            raise RuntimeError('请等电脑识别 USB 键鼠后再操作')

    def key(self, code, modifiers):
        if not 0 <= code <= 101 or not 0 <= modifiers <= 15:
            raise ValueError('无效键值')
        self.require_host()
        try:
            write_report(self.fds[0], bytes([modifiers, 0, code, 0, 0, 0, 0, 0]))
            time.sleep(.024)
        finally:
            write_report(self.fds[0], bytes(8))

    def mouse(self, buttons, dx, dy, wheel):
        if not 0 <= buttons <= 7 or any(abs(n) > 127 for n in (dx, dy, wheel)):
            raise ValueError('无效鼠标数据')
        self.require_host()
        write_report(self.fds[1], bytes([buttons, dx & 255, dy & 255, wheel & 255]))
        self.drag_until = time.monotonic() + 4 if buttons else 0

    def tick(self):
        if self.drag_until and time.monotonic() >= self.drag_until:
            try:
                self.mouse(0, 0, 0, 0)
            except (OSError, RuntimeError):
                self.drag_until = 0
