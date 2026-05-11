# AutoTrading：尿素期货 Agent 自动交易系统

这是一个面向国内期货的自动交易项目，目标是交易郑州商品交易所尿素期货，并逐步接入国泰君安期货 CTP。系统的核心思路不是传统量化工具，而是用本地 `TradingAgents/` submodule 作为 Agent 决策框架，让 Agent 基于行情、账户、持仓、订单、风控状态和复盘记忆做交易决策。

当前阶段已经完成 Phase 1：纸交易最小闭环。它不会连接真实 CTP，也不会使用任何真实账号信息。

## 当前能力

Phase 1 已经跑通这条本地链路：

```text
TradingAgents 期货意图
  -> AutoTrading OrderIntent
  -> 硬风控检查
  -> 纸交易成交
  -> JSONL 事件日志
  -> Markdown/JSON 报告
```

已经包含：

- 父项目 Python 包 `autotrading`
- Miniconda 环境定义 `environment.yml`
- 运行脚本 `scripts/autotrading`
- 期货领域模型：账户、持仓、订单意图、订单记录、成交记录
- append-only JSONL 事件日志
- 硬风控网关
- 纸交易 broker adapter
- `TradingAgents` 内的最小期货 schema
- 父项目到 `TradingAgents` futures intent 的桥接层
- `paper-demo` 命令和本地日报输出

## 目录结构

```text
.
├── autotrading/                  # 父项目运行时：风控、事件、纸交易、CLI、报告
├── TradingAgents/                # submodule，Agent 决策框架
├── docs/superpowers/specs/       # 设计文档
├── docs/superpowers/plans/       # Phase 1 实施计划
├── scripts/                      # 本地运行脚本
├── tests/                        # 父项目测试
├── environment.yml               # Miniconda 环境
└── pyproject.toml                # 父项目 Python 包配置
```

## 环境准备

项目默认使用 Miniconda。脚本会优先使用 PATH 中的 `conda`，如果没有找到，会尝试 `/opt/miniconda3/bin/conda`。

创建或更新环境：

```bash
cd /Users/wengjiakang/Documents/project/AutoTrading

./scripts/bootstrap-conda.sh
```

如果你的 shell 没有自动加载 conda，也可以直接用绝对路径：

```bash
/opt/miniconda3/bin/conda env update -n autotrading -f environment.yml --prune
```

## 如何运行

检查环境：

```bash
./scripts/autotrading doctor
```

预期输出：

```text
autotrading environment ok
```

运行纸交易 demo：

```bash
./scripts/autotrading paper-demo --output-dir run/paper-demo --instrument-id UR609 --price 1888
```

预期输出：

```text
paper demo complete: run/paper-demo/<run-id>
```

默认每次运行都会创建一个独立 run 目录，避免多次 demo 混在同一个 `events.jsonl` 里。生成文件：

```text
run/paper-demo/<run-id>/events.jsonl
run/paper-demo/<run-id>/reports/paper-UR609-paper.md
run/paper-demo/<run-id>/reports/paper-UR609-paper.json
```

指定固定 run id：

```bash
./scripts/autotrading paper-demo \
  --output-dir run/paper-demo \
  --run-id smoke \
  --instrument-id UR609 \
  --price 1888 \
  --action open-long \
  --quantity 1
```

可选动作：

- `open-long`
- `open-short`
- `wait`

如果想沿用旧行为，直接写入 `--output-dir` 而不是创建子目录，可以加 `--append`：

```bash
./scripts/autotrading paper-demo --output-dir run/paper-demo --append
```

这些运行产物在 `.gitignore` 中被忽略，不会提交到 git。

## CTP 配置检查

当前已经有 CTP 配置模型和 adapter 方法面，但还没有真实连接柜台。你可以先检查示例配置结构：

```bash
./scripts/autotrading ctp doctor --config config/ctp.example.yml
```

预期输出会包含：

```text
ctp config ok
password: ***
auth_code: ***
```

示例配置只是样例，不是真实账号。真实配置请放在 ignored 文件中，例如：

```text
config/ctp.yml
config/ctp.local.yml
```

这些文件已被 `.gitignore` 忽略，不会提交到 git。

## 如何测试

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest -q
```

当前期望结果：

```text
22 passed
```

## 关于真实账号和 CTP

当前版本可以校验 CTP 配置结构，但不会连接真实 CTP，所以运行 demo 仍然不需要：

- BrokerID
- 行情前置地址
- 交易前置地址
- InvestorID
- 密码
- AppID
- AuthCode
- 资金账号

`paper-demo` 使用的是代码里的本地模拟值：

- 模拟账户权益：`100000`
- 模拟可用资金：`100000`
- 模拟价格：命令行 `--price`
- 模拟标的：命令行 `--instrument-id`
- 模拟风险限制：最多 1 手、多空限额和日亏损阈值都在本地代码里写死用于 demo

后续接入国泰君安 CTP 时，账号信息必须放在本地 ignored 配置文件或环境变量中，不能提交到 git，也不建议直接贴到聊天里。现在 `ctp doctor` 只做字段校验和脱敏输出。

## 安全边界

这个项目会始终保留一条硬边界：

```text
Agent 只能生成订单意图，不能直接下单。
所有订单意图必须先经过 AutoTrading 的确定性硬风控网关。
```

硬风控包括：

- 实盘显式解锁
- 合约白名单
- 最大持仓手数
- 最大保证金占用
- 每日最大亏损
- 最大下单次数和频率
- kill switch

策略参数、提示词、指标权重可以让 Agent 自动提出或更新；硬风控参数只能建议修改，必须人工确认后生效。

## 文档

设计文档：

```text
docs/superpowers/specs/2026-05-11-auto-trading-urea-futures-design.md
```

Phase 1 实施计划：

```text
docs/superpowers/plans/2026-05-11-phase-1-urea-agent-vertical-slice.md
```

## 后续阶段

当前 Phase 2 已完成配置校验和 adapter 方法面。下一阶段建议做 Phase 2.1：CTP 仿真连接前置准备。

Phase 2.1 目标：

- 确认使用 `ctpbee` 还是 OpenCTP 的具体 Python 包
- 新增依赖隔离和导入探测
- 实现 CTP adapter 的登录前 dry-run
- 拿到参数后做 CTP 仿真登录、行情订阅、查询、报单、撤单和回报归一化

实盘不会默认开启。没有完整 CTP 配置、完整硬风控配置和显式实盘解锁时，系统应拒绝进入 live 模式。
