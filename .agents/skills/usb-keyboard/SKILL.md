---
name: usb-keyboard
description: 在已 root 的 Android 手机 Linux chroot 中，探测 USB Gadget 和 HID 兼容性，适配不同 USB 控制器及备用配置，启动本机触控键鼠网页，诊断连接或恢复原 USB 模式。用于手机通过数据线模拟实体键盘和鼠标。
---

# 手机 USB 键鼠

在本项目根目录执行命令。可通过此 SKILL.md 的实际路径向上三级定位项目，确认同目录有 `keyboard`、`gadget.py` 和 `index.html`。没有手机内核和设备节点的开发机只能运行离线测试。

## 根据用户目标操作

- 只问兼容性时先执行 `./keyboard probe`。它输出 JSON，不写 USB 属性，必要时会临时挂载 ConfigFS。要求保持 USB 不变时只做探测，不执行 check、不拔线。检查 `controllers`、`gadgets`、`issues`，以及选出的 `udc`、`spare`、`config`。临时挂载标记 `temporary` 无需配置为路径。若键鼠已在运行，备用配置正被占用属于正常现象，结合 `./keyboard status` 判断。
- 需要验证 HID 支持且后台服务停止时，执行 `./keyboard check`。它在空闲配置上临时创建、回读并清理两个 HID 接口，保留当前绑定。不要为了检测而打断正在使用的服务。
- 需要打开网页时执行 `./keyboard start`。固定入口由 `./keyboard url` 返回。只向当前用户提供本次连接信息，不把含连接码的快捷链接写进项目或公开日志。
- 用户要求立即启用时，先说明切换会中断有线 ADB 和文件传输。确保可从手机本地操作。服务未启动可用 `./keyboard start --enable`。已有服务时，网页上的「启用键鼠」使用现有会话，重复 start 只显示状态。用户只想启动网页时保留当前 USB 模式。
- 用 `./keyboard status` 区分服务运行、键鼠已绑定、主机已配置。只有键鼠已绑定且状态为 `configured` 才表示电脑接受了该配置。由用户在目标电脑验证实际输入，状态检查不需要发送按键。
- 网页「退出键鼠」保留网页服务。用户要求停止整个服务或恢复异常退出留下的绑定时，执行 `./keyboard stop`，用 probe 对照原控制器和绑定。恢复异常时保留运行状态文件，报告具体失败项。

## 适配设备

按本机探测结果选择，避免套用其他机型的名称。单个控制器和唯一空闲的备用配置可自动选中。多个候选时，利用当前绑定、线缆插拔前后的状态和实际设备用途判断，仍无法区分时请用户指出目标端口。按需在 probe、check 和 start 前设置以下环境变量。

- `USB_KEYBOARD_UDC` 取自 `controllers[].name`。
- `USB_KEYBOARD_GADGET` 取自 `gadgets[].name`，只选未绑定且有唯一空配置的备用 Gadget。仅有主配置 g1、已有功能或配置不明确时说明限制，保留原配置。
- `USB_KEYBOARD_CONFIGFS` 为现有挂载点绝对路径，其中应有 usb_gadget 子目录。默认会检查常见挂载点，再尝试在 chroot 内临时挂载。

探测到活动虚拟 U 盘时不要通过拔线判断端口。挂载或配置受限时检查 root、内核 ConfigFS、USB Gadget、HID 和 SELinux 拒绝信息。发现活动虚拟 U 盘，先请用户在电脑上安全弹出并关闭对应模式。避免删除 Android 的 Gadget 根目录、停用系统安全机制或改写其他 USB 功能。端口冲突时报告占用进程，保持本机地址和固定端口。
