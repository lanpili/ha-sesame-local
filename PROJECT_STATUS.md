# 项目续作状态

更新时间：2026-07-18

## 当前状态

- SESAME Local `0.1.0-alpha.3` 已完成、提交并部署到 Home Assistant。
- 当前已验证代码基线：`8b3eb85c43c2`。
- 68 项测试通过；覆盖率 85.91%；Ruff、格式、Mypy、Python 3.14 编译与构建检查通过。
- 多轮独立 fail-closed 审查完成；最终未发现安全或逻辑阻断问题。
- HA 容器已挂载只读 `/run/dbus`，具备 `NET_ADMIN`、`NET_RAW`；蓝牙权限错误为 0。
- 当前尚未创建 `sesame_local` 配置项，也没有本地 SESAME 门锁实体。
- 现有 Hub 3 + Matter 门锁实体 `lock.xuan_guan_men_suo` 未被 SESAME Local 修改或控制。
- 当前任务因 USB 蓝牙适配器无法发现 SESAME 5 广播而暂停，等待更换适配器或增加主动 Bluetooth Proxy。

## 已完成的协议与集成修复

1. 登录后不再向 Item 80/81 发送不受支持的空 payload 读取命令，改为等待加密 MechSettings/MechStatus Publish。
2. WAIT_INITIAL 仅接受明文 Initial；Login response 与 READY 业务流量必须加密；Login payload 至少 4 字节。
3. BLE notification/disconnect 回调绑定具体 client、session 和 generation，旧连接延迟回调无法污染新会话。
4. 传输、分片、封包、密码或超时异常立即废弃当前加密会话并清理 waiter。
5. 每次物理连接尝试前重新向 HA 获取 connectable BLEDevice。
6. 修复机械终态通知丢失唤醒竞态，运动状态优先于静态锁定标志。
7. 仅明确的 Login INVALID_SIGNATURE 归类为永久认证失败；BUSY、断连、SessionInvalid、Crypto 等按可重试故障处理。
8. 平台初始化 ValueError 不再误判为密钥错误。
9. Config Flow 校验 FD81 Service UUID，并按官方 19 字节 SS5 广播布局匹配 UUID。
10. 缓存未匹配时主动扫描并等待最多 20 秒，不再因历史发现卡和瞬时广播消失而立即失败。
11. 诊断数据完整脱敏 secret、device_id 和 BLE address，不导出标识后缀。

## 实机蓝牙证据与当前阻塞

- 当前适配器：无品牌 CSR `0a12:0001 Cambridge Silicon Radio` USB 蓝牙棒。
- BlueZ 控制器能够启动，状态为 Powered/Discovering，也能扫描到部分 Apple 手机广播。
- 曾间歇扫描到 CANDY HOUSE `model=13`，官方 SDK 确认为 Hub 3；此前“已发现 SESAME Local”卡片很可能由 Hub 3 广播触发。
- 官方 SDK 已核对：SESAME 5 为 `model=5`、SESAME 5 Pro 为 `model=7`、Hub 3 为 `model=13`。
- Hub 3 断电、芝麻 App 关闭、手机蓝牙关闭、SESAME 5 重装电池后，连续 3 分钟 30 轮扫描仍无 `model=5`。
- 后续 60 秒扫描全部 CANDY HOUSE 型号也为 0。
- 扫描结果的 RSSI 均为 `-127`；这可能是 BlueZ/Bleak 路径未提供 RSSI，不能单独证明硬件损坏，但该适配器对 SESAME 5 的发现已实测不可靠。
- 当前错误“未通过可连接的蓝牙发现该 SESAME 设备”发生在发现阶段，尚未进入 Initial/Login/AES-CCM；与二维码解析、密钥认证无关。

## 更换硬件后的续作步骤

1. 优先使用 `Sena UD100-G03` + USB 2.0 延长线，或在玄关部署支持主动连接的 ESPHome Bluetooth Proxy；代理必须配置 `bluetooth_proxy: active: true`。
2. 新硬件上线后停用或拔除旧 CSR 适配器，避免 HA 选择到性能较差但表面信号更优的扫描器。
3. 在 HA“蓝牙 → 适配器”确认新扫描器在线、具备主动连接槽位。
4. 只读扫描并确认收到 CANDY HOUSE `model=5`、19 字节 manufacturer payload，不输出 UUID/MAC。
5. 添加时临时断开 Hub 3、完全关闭芝麻 App；只在 HA 页面内使用芝麻 App“共享权限”钥匙二维码。
6. 配置成功后验证 Initial、Login、AES-CCM、MechSettings 与 MechStatus，只读同步状态。
7. 未经用户再次明确同意，不执行上锁或解锁。
8. 验证完成后恢复 Hub 3 + Matter，并测试两条路径共存。

## 归档位置

- 源码工作区：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/source/`
- HACS 包：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/ha-sesame-local-0.1.0-alpha.3-hacs.zip`
- 完整源码包：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/ha-sesame-local-0.1.0-alpha.3-source.zip`
- Python 构建产物：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/dist/`

## 安全要求

不得把真实二维码、UUID、Secret、Token、Session Key、Nonce 或未脱敏 BLE 抓包提交到 GitHub、Telegram、普通日志或诊断信息。
