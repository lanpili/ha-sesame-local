# 项目续作状态

更新时间：2026-07-18

## 当前状态

- 第一阶段代码已完成并提交。
- 当前提交基线：`4fa7e5a332a8`。
- 42 项测试通过；Ruff、格式检查、Mypy、构建检查通过。
- 尚未安装到正式 Home Assistant。
- 尚未改动现有 Hub 3 + Matter 门锁实体 `lock.xuan_guan_men_suo`。
- 实机测试阻塞原因：Home Assistant 容器暂时没有可用的蓝牙适配器或蓝牙代理。

## 恢复任务的触发条件

以下任一方式准备好后继续：

1. 飞牛 NAS 的 USB 蓝牙适配器已透传到 Home Assistant 容器；或
2. Home Assistant 已接入支持主动连接的 ESPHome Bluetooth Proxy。

## 恢复后优先执行

1. 只读检查 HA 蓝牙适配器、D-Bus/BlueZ、容器权限和可连接路径。
2. 确认 HA 能发现 SESAME 5 的 FD81 广播，但不发送开锁指令。
3. 使用脱敏日志验证 Initial Token、CMAC、Login 和双向 AES-CCM 计数器。
4. 先执行状态读取，不操作门锁；与 Matter 实体状态对照。
5. 用户明确同意后，进行一次有人在门旁、保留官方 App/物理钥匙兜底的上锁与解锁测试。
6. 根据真实 `MechSettings` 和位置数据确定解锁容差，未确定前继续返回 `UNKNOWN`。
7. 补齐连接、断开、重连、超时及机械动作测试，把覆盖率提高到 95% 目标。

## 归档位置

- 源码：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/source/`
- HACS 包：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/ha-sesame-local-0.1.0-alpha.1-hacs.zip`
- 完整源码包：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/ha-sesame-local-0.1.0-alpha.1-source.zip`

## 安全要求

不得把真实二维码、UUID、Secret、Token、Session Key、Nonce 或未脱敏 BLE 抓包提交到 GitHub、普通日志或诊断信息。
