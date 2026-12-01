# StreamContract 中文快速开始

[English](README.md)

## 快速开始与支持状态

### 问题
通过显式 SSE 期望值和可重放的失败切分，测试流式客户端是否错误依赖网络分块边界。

### 安装

#### 从 GitHub Release 安装

```sh
python -m pip install "https://github.com/gedouluhui/stream-contract/releases/download/v0.2.0/streamcontract-0.2.0-py3-none-any.whl"
```

要求 Python 3.10+，无运行时依赖。该命令安装 v0.2.0 GitHub Release 所附带的 wheel；不声称已发布到 PyPI。

#### 从源码检出安装（备选方式）

```sh
git clone https://github.com/gedouluhui/stream-contract.git
cd stream-contract
python -m pip install .
```

### 成功命令
```sh
python -m streamcontract demo --json demo-report.json
```
预期：正确收集器通过，故意损坏的解码器被拒绝；退出码 0。

### 故意失败命令
```sh
python -m streamcontract check missing.sse --json check-report.json
```
预期：缺失输入被拒绝，退出码 2，且不声称成功。

### 异步审计
在已有事件循环中使用 `await audit_async(wire, client, expected)`。`client` 接收字节块的异步迭代器，可直接返回 JSON 结果或 awaitable。报告字段、分块顺序、预算、期望值归一化和失败格式与 `audit` 一致，失败切分仍可通过 `replay_chunks` 重放。

每个用例结束后，先关闭异步块迭代器，再优先调用适配器 `aclose()`，否则调用 `close()`；异步关闭方法会被等待。成功、适配器失败和审计任务取消时都会清理，清理期间重复取消也不会中断关闭。异常只记录类名，不记录消息或 traceback；清理完成后取消继续传播。完整示例：

```sh
python scripts/example_async.py
```

该示例验证同步/异步正确 Chat 收集器报告完全一致，并确认故意损坏的逐块 UTF-8 解码器失败且适配器关闭次数正确。

### 证据与覆盖边界
证据覆盖已知 SSE 用例的每个单一切分、逐字节 Unicode、不完整结尾、错误类型、预算、多 choice、重放、CLI 退出码，以及可选的固定版本 SDK 对比。异步测试还覆盖同步/异步报告一致性、已有事件循环、可重放的损坏控制、仅含类名的异常、适配器/迭代器清理和重复取消安全。通过只覆盖提供的 fixture 和被测试切分，不覆盖指数级所有切分或真实传输行为。

### 支持状态
版本 0.2.0 支持 Python 3.10+，无运行时依赖。本地执行验证环境为 Python 3.12.3。可从 GitHub Release wheel 安装，也可使用文档中的源码检出方式；本 README 不声称已发布到 PyPI。维护为尽力而为，不提供 SLA。

### 限制
审计默认最多 65,536 字节输入和 512 个用例。不建模计时、背压、重连、传输/套接字取消、工具调用、拒绝、命名事件或 Responses API 流；取消审计任务会清理本地适配器。适配器是受信任的可执行代码，必须能够终止。
