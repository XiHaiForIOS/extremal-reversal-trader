"""
回测引擎
对交易策略进行历史回测
"""
import json
import sqlite3
import pandas as pd
import numpy as np
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass, field
from datetime import datetime
import os


@dataclass
class Trade:
    """交易记录"""
    entry_time: int
    entry_price: float
    exit_time: int
    exit_price: float
    side: str  # 'long' or 'short'
    quantity: float
    pnl: float
    pnl_pct: float
    reason: str


@dataclass
class BacktestResult:
    """回测结果"""
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    total_pnl_pct: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    max_drawdown: float
    sharpe_ratio: float
    trades: List[Trade] = field(default_factory=list)
    
    def to_dict(self):
        return {
            'total_trades': self.total_trades,
            'winning_trades': self.winning_trades,
            'losing_trades': self.losing_trades,
            'win_rate': self.win_rate,
            'total_pnl': self.total_pnl,
            'total_pnl_pct': self.total_pnl_pct,
            'avg_win': self.avg_win,
            'avg_loss': self.avg_loss,
            'profit_factor': self.profit_factor,
            'max_drawdown': self.max_drawdown,
            'sharpe_ratio': self.sharpe_ratio,
            'trades': [t.__dict__ for t in self.trades]
        }


class BacktestEngine:
    """回测引擎"""
    
    def __init__(self, config_path: str = "config.json"):
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        self.initial_capital = self.config['backtest']['initial_capital']
        self.commission = self.config['backtest']['commission']
        self.slippage = self.config['backtest']['slippage']
        
        self.stop_loss_pct = self.config['strategy']['stop_loss_pct']
        self.take_profit_pct = self.config['strategy']['take_profit_pct']
        self.trailing_stop_pct = self.config['strategy']['trailing_stop_pct']
    
    def run(self, df: pd.DataFrame, signals: pd.DataFrame) -> BacktestResult:
        """
        运行回测
        
        Args:
            df: K线数据
            signals: 信号数据
        
        Returns:
            回测结果
        """
        capital = self.initial_capital
        position = None  # {'side': 'long', 'quantity': x, 'entry_price': y}
        trades = []
        
        equity_curve = [capital]
        peak_equity = capital
        
        for i in range(len(df)):
            row = df.iloc[i]
            signal = signals.iloc[i] if i < len(signals) else None
            
            current_price = row['close']
            current_time = int(row['timestamp'])
            
            # 如果持有仓位
            if position:
                # 计算当前盈亏
                if position['side'] == 'long':
                    unrealized_pnl = (current_price - position['entry_price']) * position['quantity']
                else:
                    unrealized_pnl = (position['entry_price'] - current_price) * position['quantity']
                
                # 检查止损
                pnl_pct = unrealized_pnl / (position['entry_price'] * position['quantity'])
                should_stop = False
                stop_reason = ""
                
                if pnl_pct <= -self.stop_loss_pct:
                    should_stop = True
                    stop_reason = "止损"
                
                # 检查止盈
                elif pnl_pct >= self.take_profit_pct:
                    should_stop = True
                    stop_reason = "止盈"
                
                # 检查移动止损
                elif position.get('trailing_high'):
                    if position['side'] == 'long':
                        if current_price > position['trailing_high']:
                            position['trailing_high'] = current_price
                            new_stop = current_price * (1 - self.trailing_stop_pct)
                            if new_stop > position.get('stop_price', 0):
                                position['stop_price'] = new_stop
                    
                    if position.get('stop_price') and pnl_pct > 0:
                        if (position['side'] == 'long' and current_price <= position['stop_price']) or \
                           (position['side'] == 'short' and current_price >= position['stop_price']):
                            should_stop = True
                            stop_reason = "移动止损"
                
                # 平仓
                if should_stop:
                    exit_price = current_price * (1 - self.slippage if position['side'] == 'long' else 1 + self.slippage)
                    
                    pnl = (exit_price - position['entry_price']) * position['quantity'] if position['side'] == 'long' else \
                          (position['entry_price'] - exit_price) * position['quantity']
                    
                    pnl = pnl - (exit_price * position['quantity'] * self.commission) - \
                          (position['entry_price'] * position['quantity'] * self.commission)
                    
                    trade = Trade(
                        entry_time=position['entry_time'],
                        entry_price=position['entry_price'],
                        exit_time=current_time,
                        exit_price=exit_price,
                        side=position['side'],
                        quantity=position['quantity'],
                        pnl=pnl,
                        pnl_pct=pnl_pct,
                        reason=stop_reason
                    )
                    trades.append(trade)
                    
                    capital += pnl
                    position = None
            
            # 检查开仓信号
            if not position and signal is not None:
                if signal.get('signal') == 'reversal_buy' and signal.get('signal_strength', 0) > 0.5:
                    # 做多
                    entry_price = current_price * (1 + self.slippage)
                    quantity = (capital * 0.95) / entry_price  # 95%仓位
                    
                    position = {
                        'side': 'long',
                        'quantity': quantity,
                        'entry_price': entry_price,
                        'entry_time': current_time,
                        'trailing_high': entry_price,
                        'stop_price': entry_price * (1 - self.stop_loss_pct)
                    }
                
                elif signal.get('signal') == 'reversal_sell' and signal.get('signal_strength', 0) > 0.5:
                    # 做空
                    entry_price = current_price * (1 - self.slippage)
                    quantity = (capital * 0.95) / entry_price
                    
                    position = {
                        'side': 'short',
                        'quantity': quantity,
                        'entry_price': entry_price,
                        'entry_time': current_time,
                        'trailing_low': entry_price,
                        'stop_price': entry_price * (1 + self.stop_loss_pct)
                    }
            
            # 记录权益
            if position:
                if position['side'] == 'long':
                    unrealized = (current_price - position['entry_price']) * position['quantity']
                else:
                    unrealized = (position['entry_price'] - current_price) * position['quantity']
                equity = capital + unrealized
            else:
                equity = capital
            
            equity_curve.append(equity)
            peak_equity = max(peak_equity, equity)
        
        # 计算统计指标
        return self._calculate_stats(trades, equity_curve, peak_equity)
    
    def _calculate_stats(self, trades: List[Trade], equity_curve: List[float], 
                        peak_equity: float) -> BacktestResult:
        """计算统计指标"""
        if not trades:
            return BacktestResult(
                total_trades=0, winning_trades=0, losing_trades=0,
                win_rate=0, total_pnl=0, total_pnl_pct=0,
                avg_win=0, avg_loss=0, profit_factor=0,
                max_drawdown=0, sharpe_ratio=0
            )
        
        winning_trades = [t for t in trades if t.pnl > 0]
        losing_trades = [t for t in trades if t.pnl <= 0]
        
        total_pnl = sum(t.pnl for t in trades)
        total_pnl_pct = total_pnl / self.initial_capital * 100
        
        win_rate = len(winning_trades) / len(trades) * 100
        
        avg_win = np.mean([t.pnl for t in winning_trades]) if winning_trades else 0
        avg_loss = np.mean([t.pnl for t in losing_trades]) if losing_trades else 0
        
        total_wins = sum(t.pnl for t in winning_trades)
        total_losses = abs(sum(t.pnl for t in losing_trades))
        profit_factor = total_wins / total_losses if total_losses > 0 else 0
        
        # 最大回撤
        max_drawdown = 0
        peak = equity_curve[0]
        for equity in equity_curve:
            if equity > peak:
                peak = equity
            drawdown = (peak - equity) / peak * 100
            max_drawdown = max(max_drawdown, drawdown)
        
        # 夏普比率
        returns = np.diff(equity_curve) / equity_curve[:-1]
        sharpe_ratio = np.mean(returns) / np.std(returns) * np.sqrt(252) if np.std(returns) > 0 else 0
        
        return BacktestResult(
            total_trades=len(trades),
            winning_trades=len(winning_trades),
            losing_trades=len(losing_trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            total_pnl_pct=total_pnl_pct,
            avg_win=avg_win,
            avg_loss=avg_loss,
            profit_factor=profit_factor,
            max_drawdown=max_drawdown,
            sharpe_ratio=sharpe_ratio,
            trades=trades
        )
    
    def save_results(self, result: BacktestResult, symbol: str, 
                    output_dir: str = "data/backtest_results"):
        """保存回测结果"""
        os.makedirs(output_dir, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # 保存JSON结果
        result_file = f"{output_dir}/{symbol}_{timestamp}.json"
        with open(result_file, 'w') as f:
            json.dump(result.to_dict(), f, indent=2, default=str)
        
        # 保存交易记录CSV
        if result.trades:
            trades_df = pd.DataFrame([t.__dict__ for t in result.trades])
            trades_file = f"{output_dir}/{symbol}_{timestamp}_trades.csv"
            trades_df.to_csv(trades_file, index=False)
        
        print(f"\n回测结果已保存:")
        print(f"  结果: {result_file}")
        if result.trades:
            print(f"  交易记录: {trades_file}")
        
        return result_file
    
    def print_summary(self, result: BacktestResult):
        """打印回测摘要"""
        print("\n" + "="*50)
        print("回测结果摘要")
        print("="*50)
        print(f"总交易次数: {result.total_trades}")
        print(f"盈利次数: {result.winning_trades}")
        print(f"亏损次数: {result.losing_trades}")
        print(f"胜率: {result.win_rate:.2f}%")
        print(f"总盈亏: {result.total_pnl:.2f}")
        print(f"总盈亏%: {result.total_pnl_pct:.2f}%")
        print(f"平均盈利: {result.avg_win:.2f}")
        print(f"平均亏损: {result.avg_loss:.2f}")
        print(f"盈亏比: {result.profit_factor:.2f}")
        print(f"最大回撤: {result.max_drawdown:.2f}%")
        print(f"夏普比率: {result.sharpe_ratio:.2f}")
        print("="*50)


def main():
    """测试入口"""
    import sys
    sys.path.append('.')
    
    from extrema import load_data_from_db, ExtremaFinder
    from signals import SignalDetector
    
    config_path = "config.json"
    db_path = "data/trader.db"
    symbol = "BTCUSDT"
    
    # 加载数据
    df = load_data_from_db(db_path, symbol)
    print(f"加载了 {len(df)} 条K线数据")
    
    # 查找极值
    extrema_finder = ExtremaFinder(config_path)
    df, _ = extrema_finder.find_local_extrema(df)
    
    # 检测信号
    signal_detector = SignalDetector(config_path)
    signals = signal_detector.detect_all_signals(df)
    
    # 运行回测
    engine = BacktestEngine(config_path)
    result = engine.run(df, signals)
    
    # 打印结果
    engine.print_summary(result)
    
    # 保存结果
    engine.save_results(result, symbol)


if __name__ == "__main__":
    main()
