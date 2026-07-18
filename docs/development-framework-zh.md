# SESAME 5 本地蓝牙 Home Assistant 集成开发框架

> 项目建议名：`ha-sesame-local`  
> 集成域名：`sesame_local`  
> 文档状态：设计基线（Development Framework）  
> 目标首发版本：`v0.1.0-beta.1`  
> 最终许可证建议：MIT

---

## 1. 文档目的

本文档用于指导后续开发一套全新的 Home Assistant 自定义集成，使 Home Assistant 通过本地 BLE 安全、稳定地控制 CANDY HOUSE SESAME 5。

开发原则：

1. 以 CANDY HOUSE 官方 MIT SDK 为协议事实来源。
2. 只吸收旧第三方集成中已经证明有价值的设计思想，不复制其无许可证源码。
3. 从连接状态机、命令并发、超时清理、HA Bluetooth 接入和测试体系上重新设计。
4. 开发和测试期间保留现有 Hub 3 + Matter 链路，不替换现有生产门锁实体。
5. 所有生产代码使用 TDD：先写失败测试，再实现最小代码，再重构。
6. 门锁属于安全设备：状态不确定时必须显示 `unknown` 或故障，绝不乐观地误报“已解锁”或“已锁定”。

---

## 2. 参考基线与许可证边界

### 2.1 官方协议依据

主要依据：

- 仓库：`CANDY-HOUSE/SesameSDK_Android_with_DemoApp`
- 许可证：MIT
- 本文审阅提交：`32e2f3fbccf8f4b5a6c481a1f07b8a084ad645f7`
- 审阅日期附近上游仍保持活跃更新

重点参考位置：

- `doc/bleconnect/`
- `doc/encryption/ble_encryption.md`
- `doc/command/sesame5fun.md`
- `doc/command/history.md`
- `sesame-sdk/.../ble/SesameProtocols.kt`
- `sesame-sdk/.../ble/Sesame2BleAdvertisement.kt`
- `sesame-sdk/.../ble/os3/base/CHSesameOS3.kt`
- `sesame-sdk/.../ble/os3/base/SesameOS3BleCipher.kt`
- `sesame-sdk/.../ble/os3/CHSesame5Device.kt`

### 2.2 旧第三方集成的使用边界

已审查：

- `kasmide/hass-sesameos3`：`d5ed730ed286e65152688d76fcebccff8aeab801`
- `kasmide/python-sesameos3`：`f41506418a26908e2b444f3f7e7566824be30c0c`

两个仓库均没有 LICENSE。开发中只能：

- 总结其功能范围、优点和已发现缺陷；
- 将缺陷转换为测试需求；
- 根据官方 SDK 独立实现协议；
- 不复制、翻译或改写其具体源码后公开发布。

### 2.3 发布时的许可证文件

仓库至少包含：

- `LICENSE`：本项目 MIT 许可证；
- `NOTICE.md`：注明协议实现依据 CANDY HOUSE 官方 MIT SDK；
- 官方 SDK 所需版权声明；
- README 中注明“社区项目，非 CANDY HOUSE 官方集成”。

---

## 3. 产品目标与非目标

### 3.1 `v0.1` 必须完成

- SESAME 5 BLE 广播发现；
- 从分享二维码导入设备 UUID 和设备密钥；
- 通过 HA Bluetooth 管理层建立本地 BLE 连接；
- 完成 SesameOS 3 初始化、会话密钥派生和登录；
- 加密上锁、解锁；
- 机械状态推送；
- 严格区分已锁定、已解锁、运动中、卡住和未知；
- 电池原始值、低电量、原始位置值、RSSI；
- 单连接、单命令串行队列；
- 超时、断线、重连、卸载清理；
- 诊断信息脱敏；
- HACS 自定义仓库安装；
- 中、英、日文基础翻译；
- 单元测试、HA集成测试和真实硬件测试。

### 3.2 `v0.1` 明确不做

为降低门锁风险和开发范围，首版不实现：

- 注册新门锁；
- 重置门锁；
- 删除历史；
- DFU/固件升级；
- 修改蓝牙广播功率或连接参数；
- 云端API控制；
- 远程互联网解锁；
- SESAME Touch用户、指纹、卡片和密码管理；
- 未经真实设备验证的其他产品型号；
- 自动取代或删除 Hub 3 Matter 实体；
- 自动解锁类高风险自动化。

### 3.3 后续版本候选

- SESAME 5 Pro；
- Open Sensor；
- Touch / Touch Pro事件；
- 操作历史；
- 受验证的 Bluetooth Proxy；
- 多适配器故障切换；
- Hub 3 Matter与本地BLE状态对照传感器。

---

## 4. 从旧集成保留的优点

只保留概念，不复制源码：

1. **二维码配置流程**：分享二维码比手工输入密钥安全、准确。
2. **UUID与广播匹配**：通过广播中的设备 UUID 找到动态蓝牙地址。
3. **本地加密通信**：AES-CMAC派生会话认证信息，AES-CCM保护通信。
4. **推送型状态**：机械状态应由设备发布事件驱动，不高频轮询。
5. **HA实体设计**：锁、电池、原始位置、低电量、机械故障均有实用价值；单位和换算必须由官方资料或实测确认。
6. **ConfigEntry runtime data**：一个配置条目对应一个设备运行时对象。
7. **实体默认禁用策略**：原始调试数据和危险配置项不应默认显示。
8. **操作来源标签**：将来可通过历史记录区分手动、BLE、自动上锁等来源。

---

## 5. 必须改正的旧设计问题

| 旧问题 | 新框架要求 |
|---|---|
| 用MAC字符串直接创建 `BleakClient` | 从HA取得 `BLEDevice`，通过连接辅助器建立连接 |
| 广播回调反复创建连接任务 | 单一连接状态机、连接锁、任务复用 |
| 登录前就标记已连接 | 只有完成认证并收到有效状态后才进入 `READY` |
| 初始化和登录可无限等待 | 每个阶段都有明确超时和清理 |
| 同一响应码有多个等待者 | v0.1全局串行命令；每个事务只有一个所有者 |
| 超时后Future仍留在监听器 | `finally` 中原子注销，迟到响应只记录不复活旧事务 |
| 遍历监听器时修改列表 | 快照迭代或队列分发，订阅返回可调用的unregister句柄 |
| 多分片写入可交错 | 一个全局写锁覆盖加密、分包和整包发送 |
| 设备错误码只记录日志 | 映射为明确异常并让HA服务调用失败 |
| 不在锁定范围就认为已解锁 | 使用官方SS5字段，并通过MechSettings与实测容差谨慎确认解锁位置 |
| 任意MechStatus即算命令完成 | 等待与目标一致的最终状态，或明确超时 |
| 通知回调里读取历史并等待 | 通知回调只解析和入队，后续查询独立调度并去抖 |
| 重连后沿用旧机械状态 | 断线标记stale；重连后必须等待新状态快照 |
| 配置测试失败可能遗留连接 | 所有连接路径使用 `try/finally` 清理 |
| `__del__`执行异步断开 | 仅通过显式 `async_stop()` 管理生命周期 |
| 未防止重复配置 | 设备UUID作为ConfigEntry唯一ID |
| 依赖GitHub可变master | 内部协议模块或固定版本的PyPI依赖 |
| 无测试、CI、Release | TDD、GitHub Actions、语义化版本、Release |
| 普通文本显示密钥 | 密钥字段遮挡，日志和diagnostics脱敏 |

这些缺陷必须转换为自动化回归测试，不能只写在文档里。

---

## 6. 总体架构

```mermaid
flowchart TD
    HA[Home Assistant] --> CF[Config Flow]
    HA --> ENT[Lock / Sensor / Binary Sensor Entities]
    ENT --> RT[SesameRuntime]
    CF --> RT
    RT --> CM[Connection Manager]
    RT --> CQ[Serialized Command Queue]
    RT --> SS[State Store]
    CM --> HBT[HA Bluetooth API]
    HBT --> BRC[bleak-retry-connector]
    BRC --> BLE[Local Bluetooth Adapter]
    BLE --> S5[SESAME 5]
    CQ --> PROTO[SesameOS 3 Protocol]
    PROTO --> CM
    CM --> RX[Notification Parser]
    RX --> TXM[Transaction Router]
    RX --> SS
```

### 6.1 分层原则

1. **HA层**：配置、实体、服务、诊断和生命周期。
2. **运行时层**：连接状态、命令队列、设备快照和订阅。
3. **传输层**：BLE连接、GATT写入、通知接收。
4. **协议层**：分包、重组、命令、响应、事件、加密。
5. **测试层**：不依赖真实蓝牙的协议与状态机测试，以及独立硬件验收。

协议层不得导入 Home Assistant；HA层不得直接处理加密计数器和原始分片。

---

## 7. 建议仓库结构

```text
ha-sesame-local/
├── custom_components/
│   └── sesame_local/
│       ├── __init__.py
│       ├── manifest.json
│       ├── const.py
│       ├── config_flow.py
│       ├── runtime.py
│       ├── connection.py
│       ├── command_queue.py
│       ├── state.py
│       ├── exceptions.py
│       ├── diagnostics.py
│       ├── lock.py
│       ├── sensor.py
│       ├── binary_sensor.py
│       ├── number.py
│       ├── entity.py
│       ├── strings.json
│       ├── translations/
│       │   ├── en.json
│       │   ├── ja.json
│       │   └── zh-Hans.json
│       └── protocol/
│           ├── __init__.py
│           ├── constants.py
│           ├── advertisement.py
│           ├── qr.py
│           ├── crypto.py
│           ├── framing.py
│           ├── packets.py
│           ├── models.py
│           ├── parser.py
│           ├── transaction.py
│           └── client.py
├── tests/
│   ├── conftest.py
│   ├── fixtures/
│   │   ├── advertisements.json
│   │   ├── protocol_vectors.json
│   │   └── redacted_packets.json
│   ├── protocol/
│   │   ├── test_qr.py
│   │   ├── test_advertisement.py
│   │   ├── test_crypto.py
│   │   ├── test_framing.py
│   │   ├── test_parser.py
│   │   ├── test_transactions.py
│   │   └── test_state_mapping.py
│   ├── test_config_flow.py
│   ├── test_setup.py
│   ├── test_connection.py
│   ├── test_lock.py
│   ├── test_diagnostics.py
│   └── test_unload.py
├── scripts/
│   ├── capture_redacted_trace.py
│   └── hardware_smoke_test.py
├── docs/
│   ├── architecture.md
│   ├── protocol-notes.md
│   ├── hardware-test-plan.md
│   ├── security.md
│   └── troubleshooting.md
├── .github/
│   ├── workflows/
│   │   ├── test.yml
│   │   ├── hassfest.yml
│   │   ├── hacs.yml
│   │   └── release.yml
│   ├── ISSUE_TEMPLATE/
│   └── pull_request_template.md
├── hacs.json
├── pyproject.toml
├── README.md
├── LICENSE
├── NOTICE.md
├── CHANGELOG.md
└── SECURITY.md
```

---

## 8. 核心对象职责

### 8.1 `SesameRuntime`

每个ConfigEntry只有一个实例，负责：

- 持有设备UUID、蓝牙地址和密钥；
- 持有 `SesameConnectionManager`；
- 持有 `SesameCommandQueue`；
- 保存最新不可变 `SesameSnapshot`；
- 提供实体订阅接口；
- 启动、停止和重连；
- 将协议异常转换为HA可理解的状态。

建议接口：

```python
class SesameRuntime:
    async def async_start(self) -> None: ...
    async def async_stop(self) -> None: ...
    async def async_lock(self) -> None: ...
    async def async_unlock(self) -> None: ...
    def subscribe(self, callback) -> Callable[[], None]: ...
    @property
    def snapshot(self) -> SesameSnapshot: ...
```

### 8.2 `SesameConnectionManager`

唯一有权建立或断开BLE连接的对象：

- 连接互斥；
- 状态机；
- 从HA解析 `BLEDevice`；
- 使用 `bleak-retry-connector`；
- 建立通知；
- 初始化和登录；
- 断线回调；
- 重连退避；
- 停止时取消全部后台任务。

### 8.3 `SesameCommandQueue`

首版采用最保守策略：**所有命令全局串行**。

每个命令事务包含：

- item code；
- payload；
- 是否加密；
- 响应解析器；
- 超时时间；
- 可选目标状态条件；
- Future；
- 创建时间和事务ID（事务ID只供本地诊断，协议可能不携带）。

禁止：

- 两个同item code命令并发；
- 在命令完成前释放分包写锁；
- 超时后保留Future；
- 把一次响应广播给多个请求等待者。

### 8.4 `SesameStateStore`

保存不可变快照：

```python
@dataclass(frozen=True)
class SesameSnapshot:
    connection_state: ConnectionState
    lock_state: SesameLockState
    position: int | None
    target: int | None
    battery_raw: int | None
    low_battery: bool | None
    critical: bool | None
    stopped: bool | None
    movement: Literal["locking", "unlocking", "moving_unknown"] | None
    rssi: int | None
    firmware_version: str | None
    last_seen: datetime | None
    last_update: datetime | None
    stale: bool
    last_error: str | None
```

实体只读取快照，不能直接访问BLE客户端。

说明：官方 SESAME 5 SDK 当前公开的7字节 MechStatus 并不提供旧第三方项目所假设的 `unlock_range`、`clutch_failed` 或 `clockwise` 位。不得把其他代际协议字段套用到 SESAME 5。

---

## 9. BLE发现和设备身份

### 9.1 官方广播信息

根据官方SDK：

- SESAME 5产品类型值：`5`；
- SESAME 5 Pro产品类型值：`7`；
- 注册状态位来自广播标志；
- SESAME 5类设备UUID位于manufacturer data的指定16字节范围；
- 官方SDK从广播内容恢复设备UUID，而不是只依赖MAC地址。

首版只接受产品类型 `5`，其他类型必须明确拒绝并显示“不支持的型号”。

### 9.2 HA接入要求

- 使用HA Bluetooth发现结果；
- ConfigEntry唯一ID使用稳定设备UUID，不使用可能变化的MAC；
- 每次连接前调用 `bluetooth.async_ble_device_from_address()` 获取当前 `BLEDevice`；
- 不允许协议库使用MAC字符串触发隐式扫描；
- 广播回调只更新地址、RSSI和唤醒状态机，不直接创建无限连接任务；
- `manifest.json` 中声明合适的Bluetooth matcher，但最终字节模式必须通过真实广播验证。

### 9.3 Bluetooth Proxy策略

不能因为HA能看到代理广播，就宣称代理支持加密GATT连接。

支持条件：

1. HA返回可连接的代理 `BLEDevice`；
2. 连接辅助器能通过代理建立GATT；
3. 通知、写入、分包和重连全部通过；
4. 真实完成锁定、解锁和状态回读；
5. 压力测试无计数器错位。

未满足前，README标记为“未验证/不支持”。

### 9.4 连接生命周期策略

首版优先实现**短生命周期会话**：

```text
获取最新BLEDevice → 连接 → 认证 → 同步状态
→ 执行单个串行事务 → 确认最终状态 → 断开
```

原因：

- Home Assistant文档不建议跨多次物理连接复用旧 `BleakClient`；
- 短会话更容易与手机App和Hub 3共存；
- 每次会话都用新token、session key和计数器，恢复边界清楚；
- Docker、本地适配器和Bluetooth Proxy的连接槽更容易释放。

若真实硬件证明持续Notify对状态及时性有显著必要，可在后续加入有界空闲保持连接，但仍必须做到：每次新物理连接创建新client；idle timeout后主动断开；不跨连接复用会话材料。连接策略放在manager中，实体层不得感知。

---

## 10. 二维码和密钥模型

### 10.1 配置方式

优先：粘贴官方分享二维码中的 `ssm://...` 内容。

流程：

1. 本地解析二维码；
2. 提取设备类型、设备UUID和设备密钥；
3. 校验长度和产品类型；
4. 扫描并匹配同一设备UUID；
5. 试连接、登录并断开；
6. 成功后创建ConfigEntry；
7. 原始二维码字符串立即丢弃，不写入配置。

二维码解析必须额外满足：

- URI查询参数应包含 `t=sk`；
- Base64中的 `+` 必须原样保留，不能被普通表单query parser转换为空格；
- SESAME 5紧凑key data最小39字节：产品型号1字节、device secret 16字节、附加字段6字节、device UUID 16字节；
- secret必须恰好16字节，UUID必须为非零有效UUID；
- 二维码型号必须与广播型号一致；
- 同UUID、同密钥重复导入应幂等；同UUID但密钥不同必须要求显式reconfigure；
- 部分访客密钥可能需要官方云端签名，应明确返回 `cloud_auth_required`，不能谎称纯本地可用。

### 10.2 安全要求

- 表单使用密码型selector遮挡密钥；
- ConfigEntry只保存必要的16字节密钥编码；
- 不把二维码原文写入日志；
- diagnostics输出 `device_secret: "REDACTED"`；
- MAC最多部分遮挡；设备UUID是否公开由诊断级别决定；
- 测试夹具只能使用虚构密钥；
- GitHub Issue模板提醒用户不要上传二维码和 `.storage`；
- `SECURITY.md` 说明泄漏后的处理方法。

---

## 11. GATT和协议框架

### 11.1 官方GATT标识

官方SDK当前定义：

- Service：`0000fd81-0000-1000-8000-00805f9b34fb`
- Write characteristic：`16860002-A5AE-9856-B6D3-DBB4C676993E`
- Notify characteristic：`16860003-A5AE-9856-B6D3-DBB4C676993E`
- Notify CCCD：`00002902-0000-1000-8000-00805f9b34fb`

这些常量应集中定义并带官方来源注释，不散落在业务代码中。

写特征优先使用 Write Without Response；“写入调用已受理”只代表进入本地/适配器发送路径，不代表SESAME命令成功。命令成功必须以协议Response result code及必要的最终MechStatus确认。

### 11.2 分包协议

官方SDK按20字节BLE写入：

- 1字节segment header；
- 最多19字节payload；
- header包含是否为起始片段和结束时的明文/密文类型；
- 接收端必须重组完整包后才解析；
- 新起始片段到达时，如果旧buffer未完成，应丢弃旧buffer并记录有限速警告；
- 空包、超长包、非法segment type必须安全拒绝。

关键不变量：

- 一次完整加密在分包前完成；
- 一个完整包的全部分片必须连续发送；
- 不允许两个命令分片交错；
- 重连后收发buffer必须清空。

### 11.3 通知分类

完整包解密后先区分：

- Response：命令响应；
- Publish：设备主动发布状态。

通知回调中只做：

1. 长度校验；
2. 重组；
3. 解密；
4. 解析为不可变事件；
5. 投递到事务路由或状态队列。

禁止在通知回调中直接发送history等新命令并等待结果。

---

## 12. 登录和加密状态机

### 12.1 会话流程

注册设备的典型流程：

```mermaid
sequenceDiagram
    participant HA as HA Integration
    participant BLE as SESAME 5

    HA->>BLE: 建立GATT并启用Notify
    BLE-->>HA: Initial publish / random token
    HA->>HA: AES-CMAC(device_secret, token)
    HA->>HA: 初始化AES-CCM会话和收发计数器
    HA->>BLE: Plain login + sessionAuth前4字节
    BLE-->>HA: Login response + result + timestamp
    HA->>HA: 校验result、必要时同步时间
    HA->>BLE: 等待/获取MechStatus与MechSettings
    HA->>HA: 状态进入READY
```

### 12.2 AES-CCM约束

依据官方SDK：

- session key来自设备密钥与本次token的AES-CMAC；
- SESAME 5 initial token按官方实现应校验为4字节；
- session key：`AES-CMAC(device_secret[16], token[4])`的完整16字节输出；
- login proof：session key前4字节，login本身为明文segment；
- nonce为13字节：`uint64_le(counter) || 00 || token[4]`；
- AAD为单字节0；
-认证标签长度为32 bit（4字节，协议约束）；
- 发送和接收计数器分别维护；
- 每次加密/解密后单调递增；
- 每个完整加密协议消息只消耗一个counter，不是每个BLE分片一个；
- initial和login明文包不推进AES counter；
- 断线后绝不复用旧session、salt或计数器；
- MAC校验失败立即使本次连接失效，不尝试跳过计数器继续运行。

### 12.3 登录成功条件

必须同时满足：

- 收到合法initial token；
- 登录响应item code正确；
- result code为success；
- 解密器可用；
- 收到并解析有效机械状态，或主动读取成功；
- 当前连接未被取消。

只有此时连接状态才能从 `AUTHENTICATING` 进入 `READY`。

---

## 13. 连接状态机

```mermaid
stateDiagram-v2
    [*] --> STOPPED
    STOPPED --> DISCOVERED: async_start / 已发现广播
    DISCOVERED --> CONNECTING: 需要连接
    CONNECTING --> DISCOVERING_SERVICES: GATT成功
    DISCOVERING_SERVICES --> ENABLING_NOTIFY: 特征已确认
    ENABLING_NOTIFY --> WAIT_INITIAL: CCCD已确认
    WAIT_INITIAL --> AUTHENTICATING: initial token合法且已有本地密钥
    WAIT_INITIAL --> READY_TO_REGISTER: 设备未注册
    AUTHENTICATING --> READY: 登录及首个状态成功
    READY --> DISCONNECTING: 短会话完成/idle timeout
    READY --> BACKOFF: 意外断线/协议错误
    CONNECTING --> BACKOFF: 连接失败
    DISCOVERING_SERVICES --> BACKOFF: 服务发现失败
    ENABLING_NOTIFY --> BACKOFF: Notify失败
    WAIT_INITIAL --> BACKOFF: initial超时/格式错误
    AUTHENTICATING --> AUTH_FAILED: invalid signature
    AUTHENTICATING --> BACKOFF: 其他登录失败/超时
    DISCONNECTING --> DISCOVERED: 正常释放且设备仍可见
    BACKOFF --> DISCOVERED: 退避到期且设备可见
    READY --> STOPPING: unload
    CONNECTING --> STOPPING: unload
    BACKOFF --> STOPPING: unload
    STOPPING --> STOPPED: 任务和GATT全部清理
```

### 13.1 状态不变量

- 任意时刻每个设备最多一个连接任务；
- `READY`意味着已认证，不等于仅GATT已连接；
- 不是 `READY` 时实体不可执行控制；
- 断线立即取消所有在途事务；
- 断线后的状态快照标记 `stale=True`；
- 重连后必须取得新状态才能清除stale；
- STOPPING后广播不得重新触发连接。

### 13.2 重连退避

建议序列：

- 1秒、2秒、5秒、10秒、30秒、60秒；
- 加入小幅随机抖动，避免多设备同时重连；
- 收到新广播可提前唤醒，但仍受连接锁约束；
- 认证失败和密钥错误不无限快速重试，应进入需要用户处理状态；
- BUSY可短暂重试；INVALID_PARAM不重试。

退避时间应可测试，不使用真实sleep硬等；通过可注入clock/scheduler验证。

---

## 14. 命令、响应和错误模型

### 14.1 首版支持的item code

按官方SDK当前定义，首版重点支持：

- `login = 2`
- `versionTag = 5`
- `time = 8`
- `autolock = 11`（可以后置）
- `initial = 14`
- `mechSetting = 80`
- `mechStatus = 81`
- `lock = 82`
- `unlock = 83`

其他item code默认拒绝，不能把未知命令直接暴露为通用HA服务。

### 14.2 结果码

官方SDK当前定义：

- 0：success
- 1：invalidFormat
- 2：notSupported
- 3：storageFail
- 4：invalidSig
- 5：notFound
- 6：unknown
- 7：busy
- 8：invalidParam

映射建议：

- `busy`：有限重试；
- `invalidSig`：认证失败，断开并停止快速重试；
- `notSupported`：永久能力错误；
- `invalidParam`：调用参数错误；
- 其他非0：抛出带result code的协议异常。

绝不能只写warning后返回成功。

### 14.3 命令完成语义

#### 普通读取命令

收到对应成功Response即完成。

#### 上锁/解锁

分为两个阶段：

1. **命令确认**：设备Response result=success；
2. **机械完成**：在合理时间内收到目标最终状态。

上锁成功条件：`is_in_lock_range=True` 且 `critical=False`。  
解锁成功条件：官方SESAME 5 MechStatus没有公开独立的unlock-range位；首版必须在真实设备上验证“停止状态 + position接近MechSettings.unlockPosition”的容差规则。容差未验证前，命令Response成功可以表示“设备已接受”，但HA锁状态仍保持 `UNKNOWN`，不能虚构已解锁。

如果命令已确认但机械状态未在超时内达到目标：

- HA服务调用返回明确超时/机械未完成错误；
- 实体保留真实状态，不能乐观设成目标状态；
- diagnostics记录脱敏事务信息。

### 14.4 迟到响应

命令超时后：

- Future必须已注销；
- 当前加密会话立即视为不再可信并主动断开；
- 新命令必须在重新连接、取得新token并重置计数器后发送；
- 迟到Response若仍到达，仅记录为orphan response；
- 不得完成后续同item code事务；
- 不允许在原会话里重新加密并补发同一命令，尤其是lock/unlock；应先重连读取真实MechStatus，再判断是否需要补发。

每个事务还必须绑定当前 `session_generation`。旧连接的Response即使item code相同，也不能完成新连接中的Future。Publish只更新状态，永远不能代替Response完成命令事务。

### 14.5 History处理边界

官方Android SDK对SESAME 5/OS3历史正文主要按opaque bytes处理，目前不足以合法、可靠地沿用OS2历史结构推测字段。

已确认边界：

- 读取ItemCode为 `4`，官方流程payload为 `01`；
- Response payload前4字节可作为record ID；
- 删除ItemCode为 `18`，payload使用该record ID；
- 广播flag bit1仅提示存在待处理历史，不表示数量。

因此：

- `v0.1`不向用户承诺结构化历史；
- 若内部试验读取，只保存 `record_id_raw`、`raw_payload`、`received_at`；
- 默认不删除设备历史；
- 用record ID幂等去重；
- 历史任务不得阻塞锁控制队列；
- 获得官方文档或足够脱敏真实样本前，不推测动作类型、时间戳和用户标签偏移。

---

## 15. 锁状态映射

必须基于官方SESAME 5实际公开字段映射。当前官方7字节MechStatus为：

| 偏移 | 类型 | 含义 |
|---:|---|---|
| `0..1` | uint16 little-endian | 电池原始值 |
| `2..3` | int16 little-endian | target；`-32768`表示无有效目标 |
| `4..5` | int16 little-endian | position原始位置值 |
| `6 bit1` | bool | isInLockRange |
| `6 bit3` | bool | critical |
| `6 bit4` | bool | motor stopped |
| `6 bit5` | bool | battery critical |

`position`和`target`在官方SESAME 5层是原始位置单位，不能未经实测直接标成“角度/°”。

建议优先级：

1. `critical=True` → `JAMMED/PROBLEM`；
2. `stopped=False` 且target可用，并接近lockPosition → `LOCKING`；
3. `stopped=False` 且target可用，并接近unlockPosition → `UNLOCKING`；
4. `is_in_lock_range=True` → `LOCKED`；
5. `stopped=True`、`is_in_lock_range=False`，且position落入经过真实硬件验证的unlockPosition容差 → `UNLOCKED`；
6. 其他情况 → `UNKNOWN`。

目标和解锁状态判断只有在MechSettings有效、容差规则经过真实硬件验证时才允许使用；否则为未知。

禁止：

```python
is_locked = is_in_lock_range
```

因为 `is_in_lock_range=False` 只能说明“不在锁定范围”，不等于已经安全到达解锁位置。

---

## 16. Home Assistant 集成设计

### 16.1 ConfigEntry

- 类型化 `ConfigEntry[SesameRuntime]`；
- `async_setup_entry()` 创建并启动runtime；
- 暂时性蓝牙不可达抛 `ConfigEntryNotReady`；
- 永久密钥错误创建修复提示或reconfigure流程；
- `async_unload_entry()`先卸载平台，再 `async_stop()`；
- unload后验证无任务、无通知、无订阅、无GATT连接。

连接前每次重新调用 `bluetooth.async_ble_device_from_address(..., connectable=True)` 获取最新 `BLEDevice`。不可达时可把 `async_address_reachability_diagnostics(..., CONNECTION)` 的返回文本放入日志/diagnostics，但不得解析其字符串格式。

实体订阅必须在 `async_added_to_hass()` 中建立，并通过：

```python
self.async_on_remove(manager.add_listener(self._handle_update))
```

自动注销。不要在实体构造函数中订阅。

### 16.1.1 Reconfigure与Reauth

`config_flow.py`应实现 `async_step_reconfigure()`：

1. 读取当前reconfigure entry；
2. 用新二维码/密钥实际连接并认证；
3. 读取并确认设备UUID；
4. 使用 `_abort_if_unique_id_mismatch(...)` 防止把配置改绑到另一把锁；
5. 成功后 `async_update_reload_and_abort(...)`。

密钥明确失效时使用 `ConfigEntryAuthFailed`进入reauth；用户主动换分享密钥、地址变化和策略选项修改优先走reconfigure。地址变化不应创建第二个ConfigEntry。

### 16.2 是否使用DataUpdateCoordinator

本项目以设备Push为主，不应为了套模板而定时轮询。

建议：

- 运行时对象维护统一不可变快照和listener；
- 实体基类订阅快照变化；
- 低频版本读取、RSSI或健康检查可独立调度；
- 如果后续需要统一低频刷新，可引入Coordinator，但不能让它接管BLE事务并发。

如果真实验证表明广播变化是主要唤醒信号、每次只需短连接读取一次共享状态，可评估 `ActiveBluetoothDataUpdateCoordinator`；如果是认证后的长连接Notify，则继续使用专用manager/event dispatcher。无论采用哪一种，Coordinator都不负责串行化lock/unlock，命令锁必须覆盖连接、认证、整包写入、Response和最终状态确认。

### 16.3 实体设计

#### 默认启用

- `lock.<name>_local`：本地锁控制；
- 电池电压或换算后的电量（只有经验证换算公式后才显示百分比）；
- 低电量；
- critical故障；
- 原始位置值（首版作为诊断实体，确认单位前不标“角度”）；
- RSSI（可作为诊断实体，默认禁用亦可）。

#### 默认禁用

- target原始位置值；
- stop原始标志；
- isInLockRange原始标志；
- firmware version传感器（设备信息已有时不重复）；
- 自动上锁秒数及锁定位置等配置实体。

#### 不创建

- reset按钮；
- 删除历史按钮；
- DFU按钮；
- 通用“发送原始命令”服务。

### 16.4 与Matter实体并存

- 现有 `lock.xuan_guan_men_suo` 保持不变；
- 新实体显示名包含“本地测试”或“BLE Local”；
- unique ID使用 `sesame_local_<device_uuid>`；
- 不自动合并、重命名或删除Matter设备；
- Beta期间不把本地BLE实体放入关键自动解锁流程。

---

## 17. 异常分类

建议异常层级：

```text
SesameError
├── SesameTransportError
│   ├── DeviceNotFoundError
│   ├── ConnectionFailedError
│   └── NotificationSetupError
├── SesameProtocolError
│   ├── InvalidPacketError
│   ├── AuthenticationError
│   ├── CryptoVerificationError
│   └── UnsupportedDeviceError
├── SesameCommandError
│   ├── CommandTimeoutError
│   ├── DeviceBusyError
│   ├── InvalidParameterError
│   └── CommandRejectedError
└── SesameMechanicalError
    ├── TargetNotReachedError
    └── CriticalStateError
```

HA层只暴露自然语言错误，不向用户显示密钥、原始认证数据或完整数据包。

---

## 18. 日志与诊断

### 18.1 日志级别

- INFO：连接建立/断开、集成启动/停止、固件版本；
- WARNING：受控重试、迟到响应、未知但可恢复状态；
- ERROR：认证失败、协议校验失败、持续连接失败；
- DEBUG：状态机转换、item code、结果码、长度；
- 禁止记录：device secret、二维码、session key、完整token、完整明文历史标签。

### 18.2 Diagnostics输出

允许：

- HA版本、集成版本；
- 设备型号、固件版本；
- 地址部分遮挡；
- 连接状态和退避次数；
- 最近错误类型；
- 当前机械状态（不含住址和用户名）；
- 活动任务数量、队列长度、孤儿响应计数；
- Bluetooth source类型（本地/代理）。

强制脱敏：

- QR原文；
- device secret；
- session key；
- 完整设备UUID（可保留末尾少量字符）；
- 用户自定义history tag。

---

## 19. 测试策略

### 19.1 TDD规则

每个行为按以下顺序开发：

1. 写一个最小失败测试；
2. 运行并确认因功能缺失而失败；
3. 写最小实现；
4. 运行目标测试并通过；
5. 运行全部测试；
6. 绿灯后重构；
7. 小步提交。

### 19.2 协议单元测试

必须覆盖：

- QR有效、缺字段、非法Base64、错误产品类型；
- 广播短包、错误长度、产品5、注册状态、UUID提取；
- AES-CMAC已知向量；
- AES-CCM已知明文/密文向量；
- 收发计数器分别递增；
- MAC失败；
- 分片边界：0、1、19、20、38、39字节；
- 丢片、重复起始片、非法segment type；
- Response与Publish解析；
- 所有支持结果码；
- MechStatus与MechSettings长度和符号位；
- unknown item code安全处理。

测试向量应来自：

- 官方文档可公开数据；
- 本项目生成的虚构密钥向量；
- 用户真实设备抓包必须先脱敏，且不得提交能恢复真实密钥的数据。

#### 19.2.1 首批确定性密码测试向量

以下使用虚构密钥，可安全纳入仓库；开发时应再次用第二个独立密码库复核：

```text
device_secret = 000102030405060708090a0b0c0d0e0f
token         = a1a2a3a4
session_key   = 0b90fbfb24ff4ab6ccfdf2be534fa484
login_proof   = 0b90fbfb
AAD           = 00
tag_size      = 4 bytes
salt          = 00a1a2a3a4
```

Counter 0：

```text
nonce      = 000000000000000000a1a2a3a4
plaintext  = 52000e6861
cipher+tag = e4b0a3e5e019c53270
BLE frame  = 05e4b0a3e5e019c53270
```

Counter 1：

```text
nonce      = 010000000000000000a1a2a3a4
plaintext  = 53000e6861
cipher+tag = b874cde6c4380d0d9a
BLE frame  = 05b874cde6c4380d0d9a
```

40字节 `00..27` cipher分包向量：

```text
片1 = 01000102030405060708090a0b0c0d0e0f101112
片2 = 00131415161718191a1b1c1d1e1f202122232425
片3 = 042627
```

只有第三片到达后才返回完整消息。

### 19.3 并发和生命周期回归测试

必须把旧集成缺陷固化为测试：

1. 多次广播只产生一个connect任务；
2. 两个同时lock请求严格串行；
3. 两个同item code等待者不共享响应；
4. 超时后pending transaction数量归零；
5. 迟到响应不会完成新事务；
6. unload后订阅者、任务、Future和GATT均为零；
7. 登录前实体不可用；
8. 登录失败后不会保留READY；
9. 通知回调不会等待history请求；
10. 多分片发送不会交错；
11. stop_notify失败仍执行disconnect；
12. 重连后旧状态保持stale直到新状态到达。
13. initial在CCCD确认前到达时按既定策略缓存或拒绝，不造成半登录状态；
14. 重复initial不会复用旧counter；
15. 旧session generation的Response不能完成新事务；
16. AES tag翻转一位必须使会话失效；
17. lock Response丢失但设备实际动作后，重连先读状态，不盲目重复lock/toggle；
18. 写第二个分片时断线，整包事务失败且新会话从全新counter开始。

### 19.4 锁安全语义测试

至少覆盖：

| isInLockRange | stopped | position/target判定 | critical | 预期 |
|---|---|---|---|---|
| True | True | 任意 | False | LOCKED |
| False | True | position在已验证unlock容差内 | False | UNLOCKED |
| False | True | position不在已验证unlock容差内 | False | UNKNOWN |
| False | False | target接近lockPosition | False | LOCKING |
| False | False | target接近unlockPosition | False | UNLOCKING |
| 任意 | 任意 | 任意 | True | JAMMED/PROBLEM |

### 19.5 HA测试

使用 `pytest-homeassistant-custom-component` 或当前HA推荐测试框架：

- config flow成功、失败、重复设备；
- setup时设备离线 → `ConfigEntryNotReady`；
- lock/unlock服务成功和错误；
- availability转换；
- reload/unload；
- diagnostics脱敏；
- entity unique ID和device info；
- translations完整；
- 不生成危险实体；
- Bluetooth discovery matcher。

### 19.6 真实硬件矩阵

| 场景 | 验收要求 |
|---|---|
| 连续锁/解锁 | 多轮操作无失败、无错误状态 |
| HA重启 | 自动恢复且无重复实体 |
| 集成reload | 无监听器泄漏、无残留连接 |
| 门锁离开范围 | 正确不可用并退避 |
| 门锁回到范围 | 自动恢复并刷新真实状态 |
| 蓝牙服务重启 | 可恢复 |
| 手机App连接 | 不死锁，竞争后可恢复 |
| Hub 3在线 | 明确记录能否并存及抢占行为 |
| 指令并发 | 串行且结果归属正确 |
| 中途手动旋转 | 不误判本次命令完成 |
| 门锁停中间 | 显示未知，不显示已解锁 |
| 低电量 | 正确告警且仍能安全控制 |
| 连续运行 | 数天无任务、Future、回调增长 |

---

## 20. CI、代码质量与供应链

### 20.1 GitHub Actions

每次PR执行：

- Python语法和类型检查；
- Ruff格式和lint；
- Pyright/mypy；
- pytest及覆盖率；
- Hassfest；
- HACS validation；
- dependency review；
- secret scanning；
- 最低和当前支持HA版本矩阵。

质量目标：

- 首个可称为“稳定”的版本至少按HA Integration Quality Scale的Silver目标建设；门锁控制不应以“能安装”作为生产门槛；
- 集成模块覆盖率目标 `>=95%`，Config Flow关键路径100%覆盖；
- 明确 `PARALLEL_UPDATES`，实体层不得绕过manager的命令锁；
- 当前审阅基线为HA `2026.7.2`、`bleak 3.0.2`、`bleak-retry-connector 4.6.1`；依赖和CI应与目标HA版本重新核对；
- HA 2026.7测试生态已转向Python 3.14，项目CI不得以本开发机Python版本代替目标HA运行时；
- 普通CI完全模拟Bluetooth，不访问真实网络和真实门锁；硬件验收独立执行。

### 20.2 依赖原则

- 优先使用HA已有依赖；
- BLE连接使用HA生态推荐的 `bleak-retry-connector`；
- 加密库选择与HA/Python平台兼容且持续维护的实现；
- 禁止 `git+...@master`；
- 依赖固定到明确版本范围并由CI验证；
- 协议模块若规模可控，直接作为本仓库内部包，减少供应链故障点。

### 20.3 发布策略

- `v0.1.0-alpha.*`：纯协议和模拟测试；
- `v0.1.0-beta.*`：真实SESAME 5测试，仍保留Hub 3；
- `v0.1.0`：HACS自定义仓库可用；
- `v1.0.0`：满足长期稳定门槛并承诺兼容策略。

每个Release必须包含：

- 变更说明；
- 支持的HA版本；
- 支持的设备和固件；
- 已知限制；
- 升级与回滚方法；
- 安全注意事项。

---

## 21. 开发阶段划分

### 阶段0：可行性验证

目标：证明当前HA Docker可以通过HA Bluetooth连接SESAME 5。

输出：

- 本地蓝牙适配器/代理来源清单；
- 脱敏广播样本；
- GATT服务发现结果；
- Hub 3与直连竞争测试；
- 是否需要靠近玄关的适配器或代理。

退出条件：至少成功完成一次官方协议登录和一次状态读取，不改变门锁配置。

### 阶段1：协议核心

- QR、广播、分包、解析、加密；
- 全部使用虚构向量TDD；
- 不接HA实体。

退出条件：协议测试全部通过，覆盖率达到项目设定门槛，无真实密钥进入仓库。

### 阶段2：连接和事务状态机

- 注入式transport；
- 单连接状态机；
- 串行事务队列；
- 超时、取消、迟到响应、重连；
- 模拟BLE transport测试。

退出条件：所有旧集成确定性缺陷均有回归测试并通过。

### 阶段3：HA最小垂直切片

严格按TDD完成一条端到端路径：

1. Config Flow导入二维码；
2. 建立连接并认证；
3. 创建一个测试lock实体；
4. 执行lock；
5. 收到最终MechStatus；
6. HA状态更新。

退出条件：最小端到端路径在模拟设备和真实设备均通过。

### 阶段4：实体、诊断和本地化

- 电池原始值、原始位置、故障、RSSI；
- diagnostics；
- 中英日文；
- reload/unload；
- HACS结构。

### 阶段5：Beta硬件验证

- 保留Matter实体；
- 新BLE实体名称明确标记测试；
- 执行完整硬件矩阵；
- 数天观察任务、回调、断线和状态一致性。

### 阶段6：GitHub公开发布

- 安全扫描；
- 许可证复核；
- README和已知限制；
- Release `v0.1.0-beta.1`；
- HACS自定义仓库安装验证；
- 收集社区反馈。

---

## 22. Beta与正式版验收门槛

### 22.1 Beta发布前

- 所有单元测试和HA测试通过；
- 无硬编码密钥、MAC、Token；
- 重复广播不产生重复连接；
- 超时后无残留Future；
- unload后无残留任务和连接；
- 上锁/解锁错误码正确上报；
- 中间位置不误报为已解锁；
- 至少一台真实SESAME 5成功验证；
- Hub 3 Matter实体未受影响；
- HACS自定义仓库安装、升级和卸载通过。

### 22.2 `v1.0.0`前

- 连续运行观察无资源增长；
- 经历HA重启、蓝牙重启和设备离线恢复；
- 多个HA版本CI通过；
- 至少若干独立环境反馈；
- 文档涵盖安装、回滚、限制和安全；
- 没有未解决的高危状态误报或认证问题；
- 明确Bluetooth Proxy支持状态；
- 发布版本依赖完全可复现。

---

## 23. 风险登记

| 风险 | 影响 | 控制措施 |
|---|---|---|
| NAS离玄关太远 | 连接不稳定 | USB延长适配器或经验证的Proxy |
| Hub 3/手机抢占BLE | 指令延迟或断线 | 状态机、退避、真实竞争测试 |
| 官方固件协议变化 | 解析失败 | 固定测试向量、固件矩阵、明确版本 |
| AES计数器错位 | 会话失效 | 单队列、重连重置、MAC失败即断开 |
| HA Bluetooth API变化 | 集成无法连接 | CI跟踪HA版本、使用公开推荐API |
| 密钥泄漏 | 门锁安全风险 | 遮挡、脱敏、Secret扫描、Issue模板 |
| 社区误用自动解锁 | 人身财产风险 | 文档警告、不提供默认自动解锁 |
| 旧项目无许可证 | 发布风险 | clean-room实现、官方MIT归属说明 |
| 未经验证的型号 | 错误控制 | 明确产品白名单、默认拒绝未知型号 |

---

## 24. 开发决策记录

初始决策：

1. **开发全新集成，不修补旧仓库。**
2. **官方MIT SDK为唯一协议实现依据。**
3. **首版全局串行命令，可靠性优先于吞吐。**
4. **Push优先，不做高频轮询。**
5. **HA Bluetooth管理连接，协议库不从MAC隐式扫描。**
6. **状态不确定时返回unknown。**
7. **先确认设备响应，再确认机械到达目标。**
8. **Hub 3 Matter在Beta期间始终保留。**
9. **危险维护命令不暴露到HA。**
10. **GitHub发布从项目创建之初就按HACS、CI和MIT标准准备。**

如后续改变这些决策，应在 `docs/architecture.md` 中增加ADR说明原因、替代方案和回滚影响。

---

## 25. 开发启动检查表

- [ ] 确认GitHub仓库归属和项目名称；
- [ ] 创建MIT、NOTICE、SECURITY文件；
- [ ] 固定官方SDK参考提交；
- [ ] 确认HA当前版本和Python版本；
- [ ] 只读检查HA Bluetooth适配器；
- [ ] 获取一份不写盘的真实分享二维码用于本地测试；
- [ ] 生成虚构密钥的协议测试向量；
- [ ] 建立TDD和CI骨架；
- [ ] 完成阶段0可行性验证；
- [ ] 保留并记录Matter实体作为对照；
- [ ] 未通过Beta门槛前不进入生产自动化。

---

## 26. 总结

该项目应被设计成一个“安全优先的门锁连接状态机”，而不是一个简单的“调用Bleak发送字节”的脚本。

最关键的可靠性基础是：

- HA原生Bluetooth连接管理；
- 单连接、单事务所有权；
- 完整超时和取消清理；
- 正确的AES会话生命周期；
- 严格的机械状态判断；
- 命令确认与最终状态分离；
- 可重复的协议测试；
- 真实硬件长期验证；
- Hub 3 Matter并行兜底；
- clean-room和MIT许可证合规。

只有以上基础全部落实后，公开发布才会比现有旧集成更可靠、更安全，也更值得社区长期维护。
