# USB Keyboard · 手机 USB 键鼠

让已 root 的 Android 手机通过 USB 数据线充当电脑的键盘和鼠标。手机浏览器提供单页 QWERTY 键盘、方向键、功能键、触控板和鼠标栏。电脑使用标准 HID 接口，使用时无需安装配套应用、连接 Wi-Fi 或开启 ADB。

**手机浏览器固定入口** [http://127.0.0.1:8765/](http://127.0.0.1:8765/)

## 快速开始

在手机的 Linux chroot 中以 root 执行。请将代码放在支持执行权限的 Linux 目录中。

```sh
git clone https://github.com/tiewtouwa/usb-keyboard.git
cd usb-keyboard
./keyboard probe
```

确认输出中有可用的 `udc` 和 `spare`。首次使用时，检查 HID 支持后再启动。

```sh
./keyboard check
./keyboard start
```

1. 用手机浏览器打开终端显示的本次快捷链接。也可以收藏固定入口，手动输入快捷链接中 `#` 后的六位连接码。
2. 插入 USB 数据线，点「启用键鼠」。这会暂时中断 USB 调试和文件传输。若正使用虚拟 U 盘，先在电脑上安全弹出并关闭对应模式。
3. 等待页面显示「已连接」。点「退出键鼠」可恢复原来的 USB 模式，保留网页服务。关闭浏览器标签页不会自动停用键鼠。

Python 标准库的 HTTPServer 在本机回环地址监听 8765 端口，只处理手机本机请求。端口被占用会报错。默认每次启动会更新连接码，重复执行 start 会显示已运行服务的地址。请勿公开含连接码的链接。手机重启或 chroot 停止后，重新执行 `./keyboard start`。

## 设备兼容性

**实机验证** OnePlus 13、Android（Linux 6.6 内核）和 Debian 13 chroot。其他机型可先运行 probe 和 check，root 权限本身不能保证兼容。

| 条件 | 检查方式 |
| --- | --- |
| Android 手机具备 USB 设备模式，使用支持数据传输的线缆 | `./keyboard probe` 列出 USB 设备控制器和当前绑定 |
| 内核支持 USB Gadget、ConfigFS 和 HID | `./keyboard check` 在备用配置创建并读取两个 HID 描述符，随后清理，不切换当前绑定 |
| 系统预留一个可用的备用 Gadget | 未绑定，无现有功能或链接，只有一个空配置。仅有主配置 g1 的手机暂不支持 |
| chroot 能访问 /dev、/sys、/proc 和 ConfigFS | 需要 Python 3.9+、mount、umount 和相应系统权限。SELinux 或厂商 USB 服务可能阻止操作 |

`probe` 不改写 USB 属性。默认检查 `/config` 和 `/sys/kernel/config`，必要时在 chroot 内临时挂载 ConfigFS。控制器、备用 Gadget、配置名和 HID 设备号都从系统读取。若多个候选无法自动区分，可在同一终端中按需设置环境变量，再运行 probe、check 和 start。示例中的名称要替换为本机结果。

```sh
export USB_KEYBOARD_UDC='控制器名称'
export USB_KEYBOARD_GADGET='空闲备用名称'
export USB_KEYBOARD_CONFIGFS='/实际挂载点'
```

前两项分别来自 `controllers[].name` 和 `gadgets[].name`，第三项是包含 `usb_gadget` 子目录的挂载点。只需设置存在歧义或默认无法发现的项。要让正在运行的服务改用新参数，先停止服务，再从已设置参数的终端启动。

## 项目内的 Codex Skill

仓库自带 [usb-keyboard Skill](.agents/skills/usb-keyboard/SKILL.md)。在支持项目 Skill 的 Codex 会话中打开仓库，即可输入以下请求。

> 用 $usb-keyboard 检查这台手机是否支持 USB 键鼠。先探测控制器和备用配置，保持当前 USB 连接。

> 用 $usb-keyboard 启动本机控制页，告诉我固定地址。

> 用 $usb-keyboard 停止服务并检查 USB 是否恢复。

## 操作

- 键盘、触控板和鼠标栏在同一页。竖屏时键盘在上，横屏时宽度足够就会左右并排。F1 至 F12、方向键、Esc、Del 和回车均可直接点按。开机时能否使用取决于主板的 USB 支持。
- 按美式 QWERTY 键位发送。先点 Ctrl、Alt、Shift（⇧）或 Win（四格图标），再点目标键。可连续选多个修饰键。点「单发」单独发送选中的修饰键，例如 Win。每次点击后自动松键。中文输入请在电脑上启用拼音输入法。
- 触控板支持单指移动、轻点左击、双指上下滚动。右侧上下按钮控制滚轮。点「拖动」按下左键，再点「松开」结束。拖动停止操作约 4 秒会自动释放。
- 「退出键鼠」恢复原 USB 绑定，保留网页服务，之后可再次启用。只关闭网页不会停用键鼠。

## 工作原理

手机浏览器 → 本机 Python 服务 → 手机内核的 USB HID 接口 → USB 数据线 → 电脑

1. `index.html` 把触摸转换成键位、修饰键、鼠标相对位移、按钮和滚轮事件。键盘和鼠标共用同一页。
2. `keyboard` 只监听手机的 `127.0.0.1:8765`，校验请求来源、连接码和输入参数。HTTP 只用于手机内部通信。
3. `gadget.py` 通过 Linux ConfigFS 在空闲的备用 Gadget 中配置两个 HID 接口。它暂时解绑原 USB 配置，把备用 Gadget 绑定到选定的 USB 设备控制器。电脑随后识别到一把键盘和一个鼠标。
4. 每次按键先写入 8 字节的键盘报告，再写入 8 个零表示松键。例如 Ctrl+C 对应十六进制的 `01 00 06 00 00 00 00 00`。鼠标报告为 4 字节，依次表示按钮、横向位移、纵向位移和滚轮。服务通过对应的 `/dev/hidg*` 设备发送这些报告。
5. 退出键鼠时，服务释放设备并恢复原来的 USB 绑定。chroot 与 Android 共享同一个内核，因此不需要电脑端程序转发输入。

## 管理与排查

在项目根目录运行以下命令。

| 命令 | 用途 |
| --- | --- |
| `./keyboard url` | 只打印固定地址，不启动服务 |
| `./keyboard status` | 查看服务、当前快捷链接、USB 绑定和主机连接状态 |
| `./keyboard start --enable` | 服务未运行时，启动并立即切换 USB 键鼠。请从手机本地终端执行 |
| `./keyboard run` | 前台运行，Ctrl+C 退出并恢复 |
| `./keyboard stop` | 关闭网页并恢复 USB。进程意外退出后也可执行 |
| `python3 -B -m unittest -v` | 使用模拟设备离线测试，不操作手机 USB |

恢复信息位于 `/run/usb-keyboard/`。键鼠工作时请保留此目录，避免同时使用其他 USB 切换工具。如果 USB 状态异常，先执行 `./keyboard stop`，再重新插线。若 Android 的 USB 通知或调试仍异常，可重启手机重建系统 USB 节点。

本项目使用开发测试用的 USB VID/PID。项目不会自动接管正在使用的存储配置，也不会移除 Android 的 Gadget 根目录。

## 许可证

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) · `LicenseRef-MITNC-1.0`

使用 [the-shop/mitnc 的协议文本](https://github.com/the-shop/mitnc/blob/5230ebdd3ca877695d18482a0c079fd1074df595/LICENSE)。该协议包含针对 Anthropic 等特定主体的排除条款，具体权利与限制见 LICENSE。
