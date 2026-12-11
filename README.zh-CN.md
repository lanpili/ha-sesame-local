# ha-sesame-local

[English](README.md) | **简体中文** | [日本語](README.ja.md)

一个以安全为优先、采用 Clean-room 方式独立实现的 Home Assistant 集成，用于通过本地蓝牙直接控制 CANDY HOUSE SESAME 门锁。

> **Alpha 测试版。** 当前已使用一台 SESAME 5 和 Home Assistant 2026.7 进行测试。请始终保留官方 App、实体钥匙、SESAME Touch 或 Hub 3 + Matter 作为备用方案。不要把本集成作为进入住宅或民宿的唯一方式。

## 已支持

- 使用所有者／本地分享二维码密钥的 SESAME 5
- 根据稳定的 SESAME UUID 进行本地 BLE 发现，而不是永久保存蓝牙适配器地址
- 经过身份验证的 SesameOS 3 会话
- 上锁、解锁，以及上锁中／解锁中／卡住状态
- 三种连接策略：
  - **持续连接：** 响应最快，并可实时接收状态通知
  - **事件驱动：** 仅把 `has_history` 用作刷新提示，从不读取或删除历史记录，并保留周期性兜底刷新
  - **定期连接：** 仅在设定的时间间隔或执行命令时连接
- 平滑处理的估算电量百分比、实时电池电压、原始 ADC 诊断值和低电量二进制传感器
- 显示最近一次匹配广播RSSI的蓝牙信号强度诊断，并以四级原生手机信号格显示；持续GATT连接暂停普通广播时会保留最后一个数值
- 连接／重试诊断、看门狗恢复，以及多门锁握手串行化
- 英文、简体中文和日文界面
- 标准 Home Assistant 重新认证流程

## 暂不支持

注册、重置、DFU、删除历史记录、云端解锁、自动解锁，以及尚未验证的设备型号，均不在 v0.1 的范围内。

## 安装

要求 Home Assistant Core 2026.7.2 或更高版本。真机验证进度见[项目状态](PROJECT_STATUS.md)。

### 通过 HACS 自定义仓库安装

1. 在 HACS 中将 `https://github.com/lanpili/ha-sesame-local` 添加为类型为 **Integration（集成）** 的自定义仓库。
2. 安装 **SESAME Local**。
3. 重启 Home Assistant。
4. 打开 **设置 → 设备与服务 → 添加集成 → SESAME Local**。
5. 在门锁正在广播且 Home Assistant 蓝牙适配器／代理可以连接到它时，粘贴 SESAME 分享二维码中的 URI。
   集成会先通过蓝牙验证密钥，再保存配置。

### 手动安装

将 `custom_components/sesame_local/` 复制到 Home Assistant 的 `/config/custom_components/`，重启 Home Assistant，然后在界面中添加该集成。

## 连接策略建议

- 如果最重视本地手动操作后的即时状态更新，请使用**持续连接**。
- 如果希望减少 BLE 连接占用，请使用**事件驱动**。历史提示会触发状态刷新，实体不可用时，收到匹配的广播也会尝试恢复。历史提示持续置位或同步尚未恢复时，仍有定期刷新兜底。
- 如果有多把门锁，或蓝牙适配器连接资源有限，且连接效率比手动状态的即时更新更重要，请使用**定期连接**。

修改选项后，集成只会自动重新加载当前配置项，不需要重启整个 Home Assistant。

## 电池数据

电量百分比明确属于本地估算值，并非 CANDY HOUSE 云端提供的官方百分比。估算基于 SESAME ADC 换算电压，并使用轻度指数移动平均进行平滑处理。当前电压和未经修改的 ADC 原始值仍可用于诊断；原始值实体默认禁用。

## 隐私与安全

- 原始分享二维码 URI 永远不会被保存。
- 不要在 Issue 或诊断文件中发布 SESAME 二维码内容或密钥。
- 诊断信息只公开连接状态和错误类别，并会隐藏所有者凭据和设备地址。
- 事件驱动模式不会读取或删除门锁历史记录。

## 开发

```bash
uv sync --extra test --extra ha-test
uv run pytest --cov=custom_components.sesame_local
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

测试仅使用合成的 UUID、密钥、Token 和协议测试向量。协议说明和 Clean-room 开发框架请参阅 `docs/`。
