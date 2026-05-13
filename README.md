# AutoTrading：期货 LLM 多 Agent 自动交易系统

这是一个面向国内期货的自动交易项目。首个打通品种是郑州商品交易所尿素期货，首个真实联调环境是 SimNow，后续再迁移到国泰君安真实 CTP。

系统定位不是传统固定规则量化工具，而是：

```text
SimNow / CTP 行情、账户、持仓
  -> TradingAgents 期货多 Agent 研究图
  -> TradingAgents 盘中执行图
  -> AutoTrading 硬风控
  -> CTP 发单、撤单、订单/成交回报
  -> JSONL 事件日志、Markdown/JSON 日报、网页状态页
```

Agent 可以生成交易意图，但不能绕过风控直接下单。

## 当前状态

已经完成的主链路：

- `TradingAgents/` submodule 内已新增通用期货多 Agent 框架，尿素只是第一个 profile。
- 每日图：真实调用 LLM，输出 `FuturesDailyPlan`、关键价位、触发条件。
- 盘中图：真实调用 LLM，基于 tick 和触发条件输出 `FuturesExecutionDecision`。
- CTP TraderApi：登录、查询资金、查询持仓、发单、撤单、订单回报、成交回报映射。
- CTP MdApi：行情连接、订阅、最新 tick 缓存。
- 风控：合约白名单、最大日亏、最大持仓、保证金、报单次数、撤单次数、单笔手数、价格 tick、开/平仓开关。
- 本地网页：`web-serve` 提供状态页和 `/healthz`。
- 运行产物：`logs/` 每日日志，`run/` 每次运行的事件、日报、分析报告。

当前真实 SimNow 联调结果：

- 本地代码链路、测试和网页都已跑通。
- 当前 `config/ctp.yml` 连接 SimNow 时，CTP 在登录前断开：`reason=4097`。
- 系统会把该错误写入日志和日报，不会静默失败。

## 目录结构

```text
autotrading/                 # 父项目：CLI、CTP adapter、风控、运行时、报告、网页
TradingAgents/               # submodule：LLM 多 Agent 决策框架
config/*.example.yml         # 可提交的配置模板
config/*.yml                 # 本地真实配置，已 gitignore
docs/superpowers/specs/      # 中文设计文档
docs/superpowers/plans/      # 分阶段实施计划
logs/                        # 每日日志，已 gitignore
run/                         # 每次运行产物，已 gitignore
scripts/                     # 本地运行脚本
tests/                       # 自动化测试
```

## 环境准备

项目默认使用 Miniconda，环境名是 `autotrading`。

```bash
cd /Users/wengjiakang/Documents/project/AutoTrading
./scripts/bootstrap-conda.sh
```

如果 conda shell 没加载，也可以直接：

```bash
/opt/miniconda3/bin/conda env update -n autotrading -f environment.yml --prune
```

脚本入口统一用：

```bash
./scripts/autotrading doctor
```

## 本地配置

复制配置模板：

```bash
cp config/llm.example.yml config/llm.yml
cp config/runtime.example.yml config/runtime.yml
cp config/ctp.example.yml config/ctp.yml
mkdir -p config/instruments
cp config/instruments/urea.example.yml config/instruments/urea.yml
```

这些本地配置文件已被 `.gitignore` 忽略，不要提交真实账号、密码、AuthCode 或 API key。

### LLM 配置

`config/llm.yml` 示例：

```yaml
provider: google
deep_model: gemini-2.5-pro
quick_model: gemini-2.5-flash
api_key_env: GOOGLE_API_KEY
base_url: null
reasoning_effort: high
```

API key 推荐放在仓库根目录的 `api_key` 文件，或自己导出环境变量：

```bash
printf '%s' '你的 Google/Gemini API Key' > api_key
```

`api_key` 已 gitignore。`./scripts/autotrading` 会在 `GOOGLE_API_KEY` 未设置时自动从 `api_key` 读取。

### Runtime 配置

`config/runtime.yml`：

```yaml
timezone: Asia/Shanghai
daily_research_time: "08:30"
intraday_trigger_interval_seconds: 60
web_host: "127.0.0.1"
web_port: 8765
log_dir: "logs"
run_dir: "run/live"
```

### 品种配置

`config/instruments/urea.yml`：

```yaml
profile: urea
exchange_id: CZCE
product_id: UR
instrument_id: UR609
contract_multiplier: 20
price_tick: "1"
enabled: true
```

后续换品种时，新建一个 `config/instruments/<name>.yml`，再逐步在 `TradingAgents/tradingagents/futures/profiles.py` 增加对应 profile。

### 风控配置

`config/risk.yml`：

```yaml
allowed_instruments:
  - UR609
max_daily_loss: "500"
max_long_qty: 1
max_short_qty: 1
max_margin_used: "10000"
max_orders_per_day: 3
max_cancels_per_day: 3
max_order_quantity: 1
allow_open_orders: true
allow_close_orders: true
instrument_price_ticks:
  UR609: "1"
live_unlocked: false
```

`live_unlocked: false` 时，真实 `live` 模式会被硬风控拒绝。SimNow 使用 `ctp_sim`。

### CTP / SimNow 配置

`config/ctp.yml`：

```yaml
mode: ctp_sim
broker_id: "9999"
investor_id: "你的 SimNow 投资者账号"
password: "你的 SimNow 密码"
app_id: "simnow_client_test"
auth_code: "0000000000000000"
market_front: "tcp://180.168.146.187:10211"
trade_front: "tcp://180.168.146.187:10201"
product_info: "autotrading"
flow_dir: "data/ctp-flow"
query_timeout_seconds: 20
settlement_confirm: true
```

SimNow 常见前置：

```text
普通环境：
  trade_front:  tcp://180.168.146.187:10201
  market_front: tcp://180.168.146.187:10211

7x24 环境：
  trade_front:  tcp://180.168.146.187:10130
  market_front: tcp://180.168.146.187:10131
```

如果遇到 `CTP front disconnected before login, reason=4097`，说明 TCP 端口可能能连上，但 CTP 会话在登录前被前置断开。优先核对：

- SimNow 账号是否属于当前环境。
- BrokerID 是否为 SimNow 的 `9999`。
- 普通环境和 7x24 环境是否混用。
- AppID/AuthCode 是否被当前 SimNow 环境接受。
- 当前时间是否在该环境可登录窗口内。

## 运行 SimNow 自动交易闭环

第一次接入 SimNow 时，不要直接跑完整闭环。推荐按下面顺序：

```text
ctp doctor
  -> ctp snapshot
  -> web-serve
  -> run-simnow --once
```

### 第一步：检查配置格式

```bash
./scripts/autotrading ctp doctor --config config/ctp.yml
```

这个命令只检查 `config/ctp.yml` 能不能被正确读取，并且会脱敏打印配置。它不会登录，也不会下单。

### 第二步：测试 SimNow 登录、资金、持仓

```bash
./scripts/autotrading ctp snapshot --config config/ctp.yml
```

这个命令会真实连接 SimNow CTP，然后查询：

- 资金余额
- 可用资金
- 保证金占用
- 当前持仓

它只查询，不会下单。只有这一步成功后，再进入完整自动交易闭环。

### 第三步：启动网页状态页

另开一个终端运行：

```bash
./scripts/autotrading web-serve --host 127.0.0.1 --port 8765
```

浏览器打开：

```text
http://127.0.0.1:8765/
```

### 第四步：运行完整闭环

单次运行：

```bash
./scripts/autotrading run-simnow --once \
  --runtime-config config/runtime.yml \
  --llm-config config/llm.yml \
  --ctp-config config/ctp.yml \
  --risk-config config/risk.yml \
  --instrument-config config/instruments/urea.yml
```

连续轮询：

```bash
./scripts/autotrading run-simnow --loop
```

`run-simnow` 会执行：

1. 读取本地配置和 LLM key。
2. 创建真实 LLM client。
3. 连接 CTP TraderApi。
4. 查询账户和持仓。
5. 连接 MdApi 并订阅合约行情。
6. 调用 TradingAgents 每日图生成交易计划。
7. 根据 tick 触发盘中图。
8. 将盘中执行决策转成 `OrderIntent`。
9. 执行硬风控。
10. 风控通过后发到 CTP。
11. 写入事件日志、分析报告、交易日报。

运行产物示例：

```text
logs/2026-05-13.log
run/live/<run-id>/events.jsonl
run/live/<run-id>/reports/<trading-day>-UR609-ctp_sim.md
run/live/<run-id>/reports/<trading-day>-UR609-ctp_sim.json
run/live/<run-id>/reports/<trading-day>-UR609-analysis.md
run/live/<run-id>/reports/<trading-day>-UR609-analysis.json
```

如果 CTP 登录失败，仍会生成日报，并在“系统/柜台错误”里记录错误。

## 本地网页状态页

启动：

```bash
./scripts/autotrading web-serve --host 127.0.0.1 --port 8765
```

打开：

```text
http://127.0.0.1:8765/
```

健康检查：

```bash
curl http://127.0.0.1:8765/healthz
```

预期：

```json
{"status":"ok"}
```

## CTP 查询工具

检查配置并脱敏输出：

```bash
./scripts/autotrading ctp doctor --config config/ctp.yml
```

查询资金和持仓：

```bash
./scripts/autotrading ctp snapshot --config config/ctp.yml
```

只查资金：

```bash
./scripts/autotrading ctp account --config config/ctp.yml
```

只查持仓：

```bash
./scripts/autotrading ctp positions --config config/ctp.yml
```

这些命令只查询，不发单。

## 本地纸交易 Demo

`paper-demo` 仍保留，用于本地 smoke，不代表真实交易。

```bash
./scripts/autotrading paper-demo \
  --output-dir run/paper-demo \
  --instrument-id UR609 \
  --price 1888 \
  --action open-long \
  --quantity 1
```

输出：

```text
run/paper-demo/<run-id>/events.jsonl
run/paper-demo/<run-id>/reports/paper-UR609-paper.md
run/paper-demo/<run-id>/reports/paper-UR609-paper.json
```

## 旧 daily-analysis 命令

旧版 `daily-analysis` 的固定规则分析已经移除。现在不再允许用 deterministic 规则冒充 LLM 多 Agent。

真实分析入口是：

```bash
./scripts/autotrading run-simnow --once
```

## 测试

运行完整测试：

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest -q
```

当前期望：

```text
72 passed
```

## 安全边界

必须始终满足：

```text
LLM / Agent 只能生成交易意图。
所有交易意图必须先经过 AutoTrading 硬风控。
只有风控通过，broker adapter 才能发 CTP 委托。
```

不要提交：

- `api_key`
- `config/llm.yml`
- `config/ctp.yml`
- `config/runtime.yml`
- `config/instruments/*.yml`
- `logs/`
- `run/`

## 报备测试对应关系

国泰君安程序化交易报备文档里的测试项，目前对应到系统能力如下：

```text
连通性                 -> ctp doctor / ctp snapshot / run-simnow
基础交易功能             -> CTP 发单、撤单、订单/成交回报
连接异常监测             -> ctp_connected / ctp_disconnected / ctp_reconnected 事件
报撤单笔数监测           -> orders_today / cancels_today 风控计数
阈值设置及预警           -> config/risk.yml
交易指令检查             -> 合约白名单、price_tick、max_order_quantity
错误提示功能             -> 日报“系统/柜台错误”和事件日志
暂停交易功能             -> allow_open_orders / allow_close_orders / live_unlocked
日志记录                 -> logs/<trading-day>.log + run/<run-id>/events.jsonl
```
