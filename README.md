# USB Keyboard · 手机 USB 键鼠 v0.0.3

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

**其他设备访问**：运行 `./keyboard start` 或 `./keyboard status`，在另一台设备上打开显示的手机网络地址（例如 `http://192.168.1.25:8765/`），输入本次六位连接码。手机上的 `127.0.0.1` 地址仅用于手机自身。

服务监听 `0.0.0.0:8765`，不限制客户端 IP。所有能连到该端口的设备都能打开页面。HTTP 明文传输连接码和输入内容，请在可信网络中使用。端口被占用会报错。默认每次启动会更新连接码，重复执行 start 会显示已运行服务的地址。请勿公开含连接码的链接。手机重启或 chroot 停止后，重新执行 `./keyboard start`。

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

### 单接口兼容模式

如果电脑已连接但鼠标持续超时，尤其是内核报告第二个输入端点故障时，可从手机本地运行以下命令。停止服务会恢复原 USB 模式，重新启用键鼠会中断有线 ADB 和文件传输。

```sh
./keyboard stop
USB_KEYBOARD_COMBINED=1 ./keyboard check
USB_KEYBOARD_COMBINED=1 ./keyboard start
```

打开新的快捷链接并点「启用键鼠」。该模式用一个 HID 接口，键盘和鼠标报告分别在原数据前加一个字节的报告 ID 1 和 2。它不提供 BIOS 启动协议。服务重启时需再次指定变量，省略变量则使用默认双接口。网页「退出键鼠」后再次启用会沿用当前服务的模式。

### USB 全速排查

如果鼠标动一下就停，页面仍显示已连接，可检查输入时内核日志中是否反复交替出现 `End Point Request ERROR: -108` 和 `USB_STATE=CONFIGURED`。网页会合并积压的触控板位移并在请求失败后丢弃待发位移，保留松开操作。若 USB 仍反复重新配置，可单独测试 USB 全速（`full-speed`）。此选项需要备用 Gadget 提供 `max_speed`。从手机本地操作，重新启用会中断有线 ADB 和文件传输。

```sh
./keyboard stop
USB_KEYBOARD_FULL_SPEED=1 ./keyboard start
```

打开新链接并点「启用键鼠」，用 `./keyboard status` 查看接口模式和实际协商速率。退出键鼠时会恢复备用 Gadget 原有的速率设置。下次启动省略 `USB_KEYBOARD_FULL_SPEED` 即取消限制。

**本次实机验证通过的组合为单接口加全速**。若要同时启用这两个选项，停止旧服务后用以下命令启动，再打开新链接并点「启用键鼠」。请在电脑上验证连续滑动和按键是否正常。

```sh
USB_KEYBOARD_COMBINED=1 USB_KEYBOARD_FULL_SPEED=1 ./keyboard start
```

## 项目内的 Codex Skill

仓库自带 [usb-keyboard Skill](.agents/skills/usb-keyboard/SKILL.md)。在支持项目 Skill 的 Codex 会话中打开仓库，即可输入以下请求。

> 用 $usb-keyboard 检查这台手机是否支持 USB 键鼠。先探测控制器和备用配置，保持当前 USB 连接。

> 用 $usb-keyboard 启动本机控制页，告诉我固定地址。

> 用 $usb-keyboard 停止服务并检查 USB 是否恢复。

## 操作

- 键盘、触控板和鼠标栏在同一页。竖屏时键盘在上，横屏时宽度足够就会左右并排。F1 至 F12、方向键、Esc、Del 和回车均可直接点按。开机时能否使用取决于主板的 USB 支持。
- 按美式 QWERTY 键位发送。先点 Ctrl、Alt、Shift（⇧）或 Win（四格图标），再点目标键。可连续选多个修饰键。点「单发」单独发送选中的修饰键，例如 Win。每次点击后自动松键。中文输入请在电脑上启用拼音输入法。
- 触控板支持单指移动、轻点左击、双指上下滚动。右侧上下按钮控制滚轮。点「拖动」按下左键，再点「松开」结束。拖动停止操作约 4 秒会自动释放。
- 如果松键或松开鼠标时 USB 写入失败，服务会在键鼠模式下重试释放。重试只发送松开报告，不重复按键或位移。
- 「退出键鼠」恢复原 USB 绑定，保留网页服务，之后可再次启用。只关闭网页不会停用键鼠。

### 从键鼠切换到 USB 网络共享

先在手机本地结束输入、松开拖动，点「退出键鼠」。用 `./keyboard status` 和 `./keyboard probe` 确认原 USB 绑定已恢复，再到手机系统设置打开「USB 网络共享」。恢复失败时先按下文「管理与排查」处理。切换会中断手机键鼠输入和有线 ADB、文件传输，共享可能使用手机流量。

如果电脑要靠这根线联网安装组件，等电脑的 USB 网卡拿到地址和网关、能联网后再开始下载。重连后电脑的 IP 可能变化，请用本次 USB 网卡的地址连接电脑。

## 发送整段文字

点击「文字」，选择**接收输入的电脑系统**。可粘贴、打字或用手机输入法听写。将电脑光标放在空白文本编辑器中，先试发一句短文本，确认目标应用支持再发送长文。点击「键盘」可返回原布局，草稿保留到刷新页面。

| 系统 | 电脑端准备 | 发送方式 |
| --- | --- | --- |
| 任意系统 · 英文直打 | 切到美式英文键盘，关闭 Caps Lock | 逐键发送可打印 ASCII，自动配合 Shift，英文弯引号转为直引号，发现其他不支持的字符会在发送前提示 |
| Linux | 使用支持 Unicode 快捷键的应用，例如 GNOME 文本编辑器，切换到英文布局 | Ctrl+Shift+U、十六进制码位、空格 |
| Windows · 微软拼音（默认） | 切换到微软拼音的中文全拼模式，开启 V 模式并关闭 Caps Lock | 逐字输入 `vuc` 和四位十六进制码，再用空格选字。无需 Alt 和小键盘 |
| Windows · Alt + 小键盘 | 将当前用户的 `HKEY_CURRENT_USER\Control Panel\Input Method` 下字符串值 `EnableHexNumpad` 设为 `1`，注销再登录，打开 Num Lock，使用英文布局 | 按住左 Alt，按小键盘 +，输入十六进制，再松开 Alt |
| macOS | 在键盘设置中添加并切换到 Unicode Hex Input（Unicode 十六进制输入法） | 按住 Option 输入四位十六进制 |

**Notepad++ 等应用弹出菜单或出现乱码时**，在「Windows」下选「微软拼音（免 Alt）」。在电脑的空白文档里手动输入 `vuc4f60` 再按空格，应得到「你」。若原样显示字母数字，请检查任务栏是否为「中」，以及[微软拼音高级设置中的 V 模式](https://support.microsoft.com/zh-cn/windows/hardware/input-devices/microsoft-simplified-chinese-ime)。此模式按码位选字，无需输入汉字读音。若中途断线，请检查有无尚未提交的候选字，必要时按 Esc 取消后再发。

应用可能拦截快捷键。Windows 和 macOS 模式仅发送基本多文种平面字符（U+FFFF 以内），遇到不支持的字符会在整段发送前提示。换行和制表符转为空格。点「停止」或切到后台会在当前字符结束后停止。进度只表示已发送的按键，无法读取电脑输入结果。发送期间请保持电脑焦点，避免同时使用其他控制页。旧版服务需要重启，刷新页面后使用新的连接码。

**往 PowerShell 输入命令时**，先确认光标在目标窗口的空白提示符后，用「英文直打」一次发一条。多行一起粘贴会把命令连在一起。看清整行后切回「键盘」单独按回车，等出结果再发下一条。请勿通过明文网页发送密码。

## 工作原理

浏览器 → 手机 Python 服务 → 手机内核的 USB HID 接口 → USB 数据线 → 电脑

1. `index.html` 把触摸转换成键位、修饰键、鼠标相对位移、按钮和滚轮事件。键盘和鼠标共用同一页。
2. `keyboard` 监听手机所有 IPv4 接口的 8765 端口，校验请求来源、连接码和输入参数。
3. `gadget.py` 通过 Linux ConfigFS 默认在空闲的备用 Gadget 中配置两个 HID 接口。它暂时解绑原 USB 配置，把备用 Gadget 绑定到选定的 USB 设备控制器。电脑随后识别到一把键盘和一个鼠标。
4. 每次按键先写入 8 字节的键盘报告，再写入 8 个零表示松键。例如 Ctrl+C 对应十六进制的 `01 00 06 00 00 00 00 00`。鼠标报告为 4 字节，依次表示按钮、横向位移、纵向位移和滚轮。服务通过对应的 `/dev/hidg*` 设备发送这些报告。
5. 退出键鼠时，服务释放设备并恢复原来的 USB 绑定。chroot 与 Android 共享同一个内核，因此不需要电脑端程序转发输入。

## 管理与排查

在项目根目录运行以下命令。

| 命令 | 用途 |
| --- | --- |
| `./keyboard url` | 只打印固定地址，不启动服务 |
| `./keyboard status` | 查看服务、网络地址、当前快捷链接、USB 绑定和主机连接状态，启用后显示 HID 接口模式和可用的协商速率 |
| `./keyboard start --enable` | 服务未运行时，启动并立即切换 USB 键鼠。请从手机本地终端执行 |
| `./keyboard run` | 前台运行，Ctrl+C 退出并恢复 |
| `./keyboard stop` | 关闭网页并恢复 USB。进程意外退出后也可执行 |
| `python3 -B -m unittest -v` | 使用模拟设备离线测试，不操作手机 USB |
| `node test_ui.cjs` | 可选的网页交互测试，开发机需有 Node.js 和 jsdom。服务运行无需安装这些工具 |

恢复信息位于 `/run/usb-keyboard/`。键鼠工作时请保留此目录，避免同时使用其他 USB 切换工具。如果 USB 状态异常，先执行 `./keyboard stop`，再重新插线。若 Android 的 USB 通知或调试仍异常，可重启手机重建系统 USB 节点。

本项目使用开发测试用的 USB VID/PID。项目不会自动接管正在使用的存储配置，也不会移除 Android 的 Gadget 根目录。

## 许可证

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) · `LicenseRef-MITNC-1.0`

使用 [the-shop/mitnc 的协议文本](https://github.com/the-shop/mitnc/blob/5230ebdd3ca877695d18482a0c079fd1074df595/LICENSE)。该协议包含针对 Anthropic 等特定主体的排除条款，具体权利与限制见 LICENSE。
