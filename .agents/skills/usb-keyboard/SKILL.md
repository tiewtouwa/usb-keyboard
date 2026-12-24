---
name: usb-keyboard
description: 在已 root 的 Android 手机 Linux chroot 中，探测 USB Gadget 和 HID 兼容性，适配不同 USB 控制器及备用配置，启动本机和网络可访问的触控键鼠网页，诊断连接或恢复原 USB 模式。用于手机通过数据线模拟实体键盘和鼠标。
---

# 手机 USB 键鼠

在本项目根目录执行命令。可通过此 SKILL.md 的实际路径向上三级定位项目，确认同目录有 `keyboard`、`gadget.py` 和 `index.html`。没有手机内核和设备节点的开发机只能运行离线测试。

## 根据用户目标操作

- 只问兼容性时先执行 `./keyboard probe`。它输出 JSON，不写 USB 属性，必要时会临时挂载 ConfigFS。要求保持 USB 不变时只做探测，不执行 check、不拔线。检查 `controllers`、`gadgets`、`issues`，以及选出的 `udc`、`spare`、`config`。临时挂载标记 `temporary` 无需配置为路径。若键鼠已在运行，备用配置正被占用属于正常现象，结合 `./keyboard status` 判断。
- 需要验证 HID 支持且后台服务停止时，执行 `./keyboard check`。它在空闲配置上临时创建、回读并清理两个 HID 接口，保留当前绑定。不要为了检测而打断正在使用的服务。
- 需要打开网页时执行 `./keyboard start`。服务监听 `0.0.0.0:8765`，不限制客户端 IP。
- 打开控制页或向用户提供访问地址时，默认使用带六位连接码的可点击快捷链接。用 `./keyboard start` 或 `./keyboard status` 获取「本次快捷链接」，本机直接使用该链接，局域网优先用 wlan0 地址替换其中的主机 IP。每个地址都要保留完整的 `/#六位连接码`（包括前导零），不要把码拆开单列。服务重启后重新获取。只有用户明确要求无连接码的收藏地址时才使用 `./keyboard url`。
- HTTP 为明文传输。只向当前用户提供本次连接信息，不把含连接码的快捷链接写进项目或公开日志。
- 用户要求立即启用时，先说明切换会中断有线 ADB 和文件传输。确保可从手机本地操作。服务未启动可用 `./keyboard start --enable`。已有服务时，网页上的「启用键鼠」使用现有会话，重复 start 只显示状态。用户只想启动网页时保留当前 USB 模式。
- 用 `./keyboard status` 区分服务运行、键鼠已绑定、主机已配置。只有键鼠已绑定且状态为 `configured` 才表示电脑接受了该配置。由用户在目标电脑验证实际输入，状态检查不需要发送按键。
- 网页「退出键鼠」保留网页服务。用户要求停止整个服务或恢复异常退出留下的绑定时，执行 `./keyboard stop`，用 probe 对照原控制器和绑定。恢复异常时保留运行状态文件，报告具体失败项。

## 单接口兼容模式

鼠标持续超时且第二个输入端点异常时，可选用共享 HID 接口。确认用户允许切换、可从手机本地操作并说明有线 ADB 和文件传输会中断。先停止旧服务并核对原绑定。用 `USB_KEYBOARD_COMBINED=1 ./keyboard check` 验证单个描述符，再用 `USB_KEYBOARD_COMBINED=1 ./keyboard start` 启动网页，用户要求立即启用时追加 `--enable`。重新提供本次快捷链接。该模式用报告 ID 1 和 2 区分键盘与鼠标，不支持 BIOS 启动协议。以后重启需重新指定变量，默认仍使用双接口。

## USB 全速排查

若 `./keyboard status` 显示已配置且为高速，输入时主机反复重新配置设备，可测试 `USB_KEYBOARD_FULL_SPEED=1 ./keyboard start`。沿用单接口时同时指定 `USB_KEYBOARD_COMBINED=1`。先确认用户允许切换、可从手机本地操作，说明有线 ADB 和文件传输会中断，再停止旧服务、核对原绑定。仅在用户要求立即启用时追加 `--enable`。启用后用 status 确认实际速率是否为 `full-speed`，由用户验证输入。该选项需要备用 Gadget 提供 `max_speed`，退出键鼠时恢复原值，重启服务后需重新指定变量。

## 发送文字

在「文字」面板选择接收端系统，支持手机输入法听写。英文逐键输入选「英文直打」，接收端切到美式英文键盘，关闭大写锁定。中文切回对应系统的输入方式。按 README 的「发送整段文字」检查目标应用和输入源，Windows 默认使用「微软拼音（免 Alt）」，电脑需使用微软拼音中文全拼、开启 V 模式、关闭大写锁定。Notepad++ 等应用触发快捷键时，先请用户在空白文档中试打 `vuc4f60` 再按空格，确认得到「你」。仅「Alt + 小键盘」方式需要 EnableHexNumpad 与 Num Lock。macOS 需要 Unicode Hex Input，Linux 需要应用支持 Ctrl+Shift+U。建议用户先在空白编辑器试发短句。服务只能确认按键发送，不能确认电脑显示的文字。

## 适配设备

按本机探测结果选择，避免套用其他机型的名称。单个控制器和唯一空闲的备用配置可自动选中。多个候选时，利用当前绑定、线缆插拔前后的状态和实际设备用途判断，仍无法区分时请用户指出目标端口。按需在 probe、check 和 start 前设置以下环境变量。

- `USB_KEYBOARD_UDC` 取自 `controllers[].name`。
- `USB_KEYBOARD_GADGET` 取自 `gadgets[].name`，只选未绑定且有唯一空配置的备用 Gadget。仅有主配置 g1、已有功能或配置不明确时说明限制，保留原配置。
- `USB_KEYBOARD_CONFIGFS` 为现有挂载点绝对路径，其中应有 usb_gadget 子目录。默认会检查常见挂载点，再尝试在 chroot 内临时挂载。

探测到活动虚拟 U 盘时不要通过拔线判断端口。挂载或配置受限时检查 root、内核 ConfigFS、USB Gadget、HID 和 SELinux 拒绝信息。发现活动虚拟 U 盘，先请用户在电脑上安全弹出并关闭对应模式。避免删除 Android 的 Gadget 根目录、停用系统安全机制或改写其他 USB 功能。端口冲突时报告占用进程，保持所有 IPv4 接口监听和固定端口。
