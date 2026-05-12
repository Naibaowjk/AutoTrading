# AutoTrading：尿素期货 Agent 自动交易系统

这是一个面向国内期货的自动交易项目，目标是交易郑州商品交易所尿素期货，并逐步接入国泰君安期货 CTP。系统的核心思路不是传统量化工具，而是用本地 `TradingAgents/` submodule 作为 Agent 决策框架，让 Agent 基于行情、账户、持仓、订单、风控状态和复盘记忆做交易决策。

当前阶段已经完成纸交易最小闭环，以及 CTP 登录后查询资金和持仓的第一条真实链路。`paper-demo` 不会连接真实 CTP；`ctp snapshot/account/positions` 会按你的本地配置连接 CTP，但只查询，不下单。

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
- OpenCTP 交易前置登录
- CTP 资金账户查询
- CTP 持仓查询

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

## 本地配置与 LLM 凭据

首版 LLM 配置示例默认使用 Google/Gemini provider。你可以把 key 放在仓库根目录的 `api_key` 文件中，也可以自己在 shell 里导出 `GOOGLE_API_KEY`。

```bash
printf '%s' '你的 Google/Gemini API Key' > api_key
```

`api_key` 已经被 `.gitignore` 忽略，不会进入 git。`./scripts/autotrading` 会在 `GOOGLE_API_KEY` 没有显式设置时，从本地 `api_key` 自动加载；如果你已经手动设置了 `GOOGLE_API_KEY`，脚本不会覆盖它。

复制本地运行配置：

```bash
cp config/llm.example.yml config/llm.yml
cp config/runtime.example.yml config/runtime.yml
mkdir -p config/instruments
cp config/instruments/urea.example.yml config/instruments/urea.yml
```

这些本地配置文件已经被 `.gitignore` 忽略。后续如果要切换 provider、模型或品种，优先改本地配置，不要把真实 key 写进源码或提交记录。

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

## 生成每日尿素 Agent 分析报告

`daily-analysis` 会调用本地 `TradingAgents` submodule 里的尿素期货日频分析模块，生成事件日志、每日日志和 Markdown/JSON 报告。当前分析引擎是 `deterministic_rules`，不是实时 LLM 多 Agent 图调用；报告会明确写出 `LLM 多 Agent: 未启用`。默认使用纸账户，不连接 CTP，不下单。

```bash
./scripts/autotrading daily-analysis \
  --trading-day 2026-05-12 \
  --instrument-id UR609 \
  --price "1909" \
  --account-source paper
```

`--price` 是必填项，系统不会默认假设行情价格。上面的 `1909` 只是命令示例；实际运行前必须替换成你从期货软件、CTP 行情或其他可信行情源核验过的最新价。

生成文件：

```text
logs/2026-05-12.log
run/daily-analysis/<run-id>/events.jsonl
run/daily-analysis/<run-id>/reports/2026-05-12-UR609-analysis.md
run/daily-analysis/<run-id>/reports/2026-05-12-UR609-analysis.json
```

如果你已经填好 `config/ctp.yml`，并且只想把真实资金和持仓作为报告输入，可以改成：

```bash
./scripts/autotrading daily-analysis \
  --trading-day 2026-05-12 \
  --instrument-id UR609 \
  --price "1909" \
  --account-source ctp \
  --ctp-config config/ctp.yml
```

这一版仍然只查询资金/持仓和生成分析，不会发送 CTP 报单、撤单或改单请求。由于当前行情仍来自命令行手工输入，报告会标记数据质量；在数据不足或报备未完成时，TradingAgents 会输出 `wait`。

## CTP 资金和持仓查询

先复制一份本地配置：

```bash
cp config/ctp.example.yml config/ctp.yml
```

然后编辑 `config/ctp.yml`，填入你自己的国泰君安 CTP 参数：

```yaml
mode: live                         # 仿真写 ctp_sim，真实账户写 live
broker_id: "你的 BrokerID"
investor_id: "你的资金账号/投资者代码"
password: "你的交易密码"
app_id: "你的 AppID"
auth_code: "你的 AuthCode"
market_front: "tcp://行情前置地址:端口"
trade_front: "tcp://交易前置地址:端口"
product_info: "autotrading"
flow_dir: "data/ctp-flow"
query_timeout_seconds: 20
settlement_confirm: true
```

`config/ctp.yml` 已经被 `.gitignore` 忽略，不会提交到 git。不要把真实密码、AuthCode、前置地址贴到聊天或提交记录里。

先检查配置结构和脱敏输出：

```bash
./scripts/autotrading ctp doctor --config config/ctp.yml
```

预期输出会包含：

```text
ctp config ok
password: ***
auth_code: ***
```

查询资金和持仓：

```bash
./scripts/autotrading ctp snapshot --config config/ctp.yml
```

只查询资金：

```bash
./scripts/autotrading ctp account --config config/ctp.yml
```

只查询持仓：

```bash
./scripts/autotrading ctp positions --config config/ctp.yml
```

这些命令会真实连接 `trade_front` 并登录 CTP，会按配置执行结算单确认，然后调用 CTP 的资金和持仓查询接口。当前不会发出任何报单、撤单或改单请求。

## 如何测试

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest -q
```

当前期望结果：

```text
all tests passed
```

## 关于真实账号和 CTP

运行纸交易 demo 仍然不需要：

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

`ctp snapshot/account/positions` 会使用 `config/ctp.yml` 里的真实信息连接 CTP。因为仓库和聊天里没有你的账号参数，我只能验证代码路径、依赖、字段映射和 CLI dry-run；真实登录结果需要你在自己的电脑上用本地配置执行命令确认。

如果在非交易时段、前置地址错误、AppID/AuthCode 不匹配、柜台要求额外终端认证，CTP 可能会返回登录失败或超时。此时命令会直接报出 CTP 的 ErrorID/ErrorMsg，密码和 AuthCode 不会打印。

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

当前 Phase 2 已经完成 OpenCTP 依赖、配置校验、交易前置登录、结算确认、资金查询、持仓查询。下一阶段建议做 Phase 2.2：CTP 行情和交易事件归一化。

Phase 2.2 目标：

- 行情前置登录和尿素合约行情订阅
- 订单查询、成交查询和回报归一化
- 报单、撤单的硬风控前置校验
- 交易日志和日报接入真实资金/持仓快照
- TradingAgents 决策输入接入真实账户、持仓、行情和复盘记忆

实盘不会默认开启。没有完整 CTP 配置、完整硬风控配置和显式实盘解锁时，系统应拒绝进入 live 模式。
