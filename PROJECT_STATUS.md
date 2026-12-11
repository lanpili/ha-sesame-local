# 项目状态

更新时间：2026-12-11

## 当前版本

- 最近发布版本为 `0.1.0-alpha.7`。开发中的改动列在 [Changelog](CHANGELOG.md) 的 `Unreleased`。
- 最低支持 Home Assistant Core `2026.7.2`。CI 对最低版本运行完整测试，并在 `2026.12.2` 上验证锁服务恢复、连接和协议。
- 目标设备仍严格限定为 SESAME 5（广播 model 5）；不把 Hub 3（model 13）或其他未验证型号当作门锁。
- 集成完全使用本地 BLE，不读取 Matter、Hub 3 或云端门锁状态。
- 真实分享二维码、完整设备 UUID、BLE 地址、secret、token、session key 和 nonce 不得写入日志、诊断、文档或测试向量。

## 已实现

1. 本地 SesameOS 3 认证、MechSettings/MechStatus、上锁与解锁。
2. 每把锁使用自身机械校准端点，不包含当前实机固定位置常量。
3. 持续连接、`has_history` 事件提示加周期兜底、纯定时同步三种模式。
4. 运行期按稳定 UUID 重发现动态 BLE 地址；由 HA 原生选择本地适配器或 Bluetooth Proxy 的连接槽。
5. 断线看门狗、广播提前唤醒退避、原子初始握手、卸载后不可复活及可诊断重连状态。
6. 本地估算电量、电压、原始 ADC 诊断和低电量实体。
7. 首次配对和更换密钥都会在保存配置前完成本地认证。已运行的门锁明确拒绝凭据时会启动 HA 重新认证。
8. 英文、简体中文和日文界面；HACS、CI、版本构建和 tag release 工作流。

## History 安全边界

- 广播 `has_history` 仅表示至少有一条待处理历史，不是锁状态、数量或游标。
- 事件模式按提示位的上升沿安排去重刷新。实体不可用时，匹配的广播也能触发带退避的恢复同步。
- 集成不读取、不持久化、不上传且不删除历史。
- 官方 OS3 流程是 `04 01` peek、云端持久化成功后 `12 + raw_record_id` 删除；纯本地版本在没有用户明确的本地持久化需求与真机向量前不会实现破坏式推进。
- 如果该位长期保持 true，周期兜底仍会同步机械状态，避免依赖下一次上升沿。

## 真机验证

| 环境或场景 | 版本 | 结果 |
| --- | --- | --- |
| 一台 SESAME 5 | HA 2026.7 | 已有早期实测记录，详见 README。 |
| 本机蓝牙，离开范围后返回 | Unreleased | 待真机验证。 |
| ESPHome Bluetooth Proxy，断线后恢复 | Unreleased | 待真机验证。 |
| 手机官方 App 抢占连接后释放 | Unreleased | 待真机验证。 |

2026-07-21 的排查记录显示，当时的 HA 容器只发现 model 13，未发现 SESAME 5（model 5）。

## 发布前条件

1. 全量 pytest、Ruff、格式、Mypy、compileall、JSON/YAML、构建和 `git diff --check` 通过。
2. 独立 fail-closed 代码审查无安全或逻辑阻断问题。
3. 备份 Home Assistant 生产组件后部署，重启并验证配置项、实体、日志和诊断。
4. SESAME 5 恢复广播后补做断线、BlueZ 重启、离开范围返回、手机 App/Hub 3 抢占与长期 soak test。
