# Extremal Reversal Trader

自动回溯历史交易K线，使用极值反转型交易模型。

## 核心逻辑

### 极值识别
- **局部极高点**: N日内最高点，且前后M天价格低于该点
- **局部极低点**: N日内最低点，且前后M天价格高于该点

### 入场条件
1. 价格触及局部极值区域（阻力/支撑）
2. 出现反转信号（K线形态、RSI背离、成交量萎缩）
3. 止损设置在极值外侧

### 出场条件
1. 达到预设止盈位
2. 触发移动止损
3. 出现反向极值信号

## 项目结构

```
extremal-reversal-trader/
├── src/
│   ├── fetcher.py        # K线数据获取
│   ├── database.py      # SQLite数据存储
│   ├── extrema.py       # 极值点识别
│   ├── signals.py       # 反转信号检测
│   ├── strategy.py      # 策略逻辑
│   ├── backtest.py      # 回测引擎
│   └── trader.py        # 实盘交易接口
├── data/                # 数据存储目录
├── tests/               # 单元测试
├── docs/                # 文档
└── config.json          # 配置文件
```

## 使用方法

### 1. 安装依赖
```bash
pip install pandas numpy sqlite3 requests
```

### 2. 配置
编辑 `config.json` 设置交易参数

### 3. 获取数据
```bash
python -m src.fetcher --symbol BTCUSDT --days 365
```

### 4. 运行回测
```bash
python -m src.backtest --symbol BTCUSDT --from 2023-01-01 --to 2024-01-01
```

### 5. 查看结果
回测结果保存在 `data/backtest_results/` 目录

## 策略参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| lookback_period | 极值识别回溯周期 | 20 |
| confirmation_bars | 极值确认所需bar数 | 5 |
| rsi_period | RSI计算周期 | 14 |
| rsi_oversold | RSI超卖阈值 | 30 |
| rsi_overbought | RSI超买阈值 | 70 |
| volume_ratio | 萎缩成交量比率 | 0.5 |
| stop_loss_pct | 止损比例 | 0.02 |
| take_profit_pct | 止盈比例 | 0.05 |

## 回测指标

- 总收益率
- 夏普比率
- 最大回撤
- 胜率
- 盈亏比
- 交易次数
