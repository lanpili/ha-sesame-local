# 项目续作状态

更新时间：2026-07-18

## 当前状态

- SESAME Local `0.1.0-alpha.2` 安全修复版已完成、提交并部署到 Home Assistant。
- 当前已验证代码基线：`3f0e77b6891a`。
- 66 项测试通过；覆盖率 85.58%；Ruff、格式、Mypy、Python 3.14 编译与构建检查通过。
- 两轮独立 fail-closed 审查完成；最终未发现安全或逻辑阻断问题。
- HA 容器已挂载只读 `/run/dbus`，具备 `NET_ADMIN`、`NET_RAW`；蓝牙权限错误为 0。
- 当前尚未创建 `sesame_local` 配置项，也没有本地 SESAME 门锁实体。
- 现有 Hub 3 + Matter 门锁实体 `lock.xuan_guan_men_suo` 未改动。

## alpha.2 关键修复

1. 登录后不再向 Item 80/81 发送不受支持的空 payload 读取命令，改为等待加密 MechSettings/MechStatus Publish。
2. WAIT_INITIAL 仅接受明文 Initial；Login response 与 READY 业务流量必须加密；Login payload 至少 4 字节。
3. BLE notification/disconnect 回调绑定具体 client、session 和 generation，旧连接延迟回调无法污染新会话。
4. 传输、分片、封包、密码或超时异常立即废弃当前加密会话并清理 waiter。
5. 每次物理连接尝试前重新向 HA 获取 connectable BLEDevice。
6. 修复机械终态通知丢失唤醒竞态，运动状态优先于静态锁定标志。
7. 仅明确的 Login INVALID_SIGNATURE 归类为永久认证失败；BUSY、断连、SessionInvalid、Crypto 等均按可重试故障处理。
8. 平台初始化 ValueError 不再误判为密钥错误。
9. Config Flow 同时校验 FD81 Service UUID，并按官方 19 字节 SS5 广播布局匹配 UUID。

## 下一步

1. 用户在 HA 的“已发现”区域点击 SESAME Local 的“添加”。
2. 在 HA 页面内粘贴从官方分享二维码提取的 URI；不得发到 Telegram 或普通日志。
3. 配置成功后先做 Initial、Login、加密 Publish 与机械状态的只读验证。
4. 未经用户再次明确同意，不执行上锁或解锁。
5. 根据真实 MechSettings 与位置数据确定解锁容差；未确定前继续返回 UNKNOWN。

## 归档位置

- 源码工作区：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/source/`
- HACS 包：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/ha-sesame-local-0.1.0-alpha.2-hacs.zip`
- 完整源码包：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/ha-sesame-local-0.1.0-alpha.2-source.zip`
- Python 构建产物：`/vol1/1000/Docker/Hermes-Output/ha-sesame-local/dist/`

## 安全要求

不得把真实二维码、UUID、Secret、Token、Session Key、Nonce 或未脱敏 BLE 抓包提交到 GitHub、Telegram、普通日志或诊断信息。
