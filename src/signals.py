"""
反转信号检测模块
检测各种反转信号：K线形态、RSI背离、成交量萎缩
"""
import json
import pandas as pd
import numpy as np
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass
from enum import Enum


class SignalType(Enum):
    """信号类型"""
    REVERSAL_BUY = "reversal_buy"      # 反转做多
    REVERSAL_SELL = "reversal_sell"    # 反转做空
    CONTINUATION_BUY = "continuation_buy"    # 顺势做多
    CONTINUATION_SELL = "continuation_sell" # 顺势做空
    NONE = "none"


@dataclass
class TradingSignal:
    """交易信号"""
    timestamp: int
    signal_type: SignalType
    strength: float  # 0-1
    price: float
    reason: str
    details: Dict


class SignalDetector:
    """信号检测器"""
    
    def __init__(self, config_path: str = "config.json"):
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        self.rsi_period = self.config['strategy']['rsi_period']
        self.rsi_oversold = self.config['strategy']['rsi_oversold']
        self.rsi_overbought = self.config['strategy']['rsi_overbought']
        self.volume_ratio = self.config['strategy']['volume_ratio']
    
    def detect_all_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        检测所有信号
        
        Args:
            df: 包含OHLCV数据的DataFrame
        
        Returns:
            添加了信号标记的DataFrame
        """
        df = df.copy()
        
        # 计算各种指标
        df['rsi'] = self._calculate_rsi(df['close'])
        df['signal'] = SignalType.NONE.value
        df['signal_strength'] = 0.0
        df['signal_reason'] = ""
        
        # 检测各种信号
        for i in range(20, len(df)):
            signals = []
            
            # 1. K线形态信号
            pattern_signal = self._detect_candlestick_patterns(df, i)
            if pattern_signal:
                signals.append(pattern_signal)
            
            # 2. RSI背离信号
            rsi_signal = self._detect_rsi_divergence(df, i)
            if rsi_signal:
                signals.append(rsi_signal)
            
            # 3. 成交量萎缩信号
            volume_signal = self._detect_volume_contraction(df, i)
            if volume_signal:
                signals.append(volume_signal)
            
            # 4. 极值接触信号
            extrema_signal = self._detect_extrema_touch(df, i)
            if extrema_signal:
                signals.append(extrema_signal)
            
            # 综合最强信号
            if signals:
                best_signal = max(signals, key=lambda s: s.strength)
                df.loc[df.index[i], 'signal'] = best_signal.signal_type.value
                df.loc[df.index[i], 'signal_strength'] = best_signal.strength
                df.loc[df.index[i], 'signal_reason'] = best_signal.reason
        
        return df
    
    def _calculate_rsi(self, prices: pd.Series, period: int = None) -> pd.Series:
        """计算RSI"""
        if period is None:
            period = self.rsi_period
        
        delta = prices.diff()
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)
        
        avg_gain = gain.rolling(window=period, min_periods=1).mean()
        avg_loss = loss.rolling(window=period, min_periods=1).mean()
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        
        return rsi
    
    def _detect_candlestick_patterns(self, df: pd.DataFrame, idx: int) -> Optional[TradingSignal]:
        """检测K线形态"""
        if idx < 2:
            return None
        
        curr = df.iloc[idx]
        prev = df.iloc[idx-1]
        
        body = abs(curr['close'] - curr['open'])
        range_val = curr['high'] - curr['low']
        
        if range_val == 0:
            return None
        
        body_ratio = body / range_val
        upper_shadow = curr['high'] - max(curr['open'], curr['close'])
        lower_shadow = min(curr['open'], curr['close']) - curr['low']
        
        # 锤子线 (Bullish Hammer) - 跌势后出现
        if (lower_shadow >= body * 2 and 
            upper_shadow <= body * 0.3 and
            curr['close'] > curr['open']):  # 阳线
            
            # 检查前是否在下跌趋势
            if idx >= 5:
                recent_trend = df.iloc[idx-5:idx]['close'].values
                if np.mean(np.diff(recent_trend)) < 0:
                    return TradingSignal(
                        timestamp=int(curr['timestamp']),
                        signal_type=SignalType.REVERSAL_BUY,
                        strength=0.7,
                        price=float(curr['close']),
                        reason="锤子线 - 底部反转信号",
                        details={'pattern': 'hammer'}
                    )
        
        # 射击之星 (Shooting Star) - 涨势后出现
        if (upper_shadow >= body * 2 and 
            lower_shadow <= body * 0.3 and
            curr['close'] < curr['open']):  # 阴线
            
            if idx >= 5:
                recent_trend = df.iloc[idx-5:idx]['close'].values
                if np.mean(np.diff(recent_trend)) > 0:
                    return TradingSignal(
                        timestamp=int(curr['timestamp']),
                        signal_type=SignalType.REVERSAL_SELL,
                        strength=0.7,
                        price=float(curr['close']),
                        reason="射击之星 - 顶部反转信号",
                        details={'pattern': 'shooting_star'}
                    )
        
        # 吞没形态 (Engulfing)
        if idx >= 1:
            prev_bearish = prev['close'] < prev['open']
            curr_bullish = curr['close'] > curr['open']
            
            # 阳包阴 (Bullish Engulfing)
            if (prev_bearish and curr_bullish and
                curr['open'] < prev['close'] and
                curr['close'] > prev['open']):
                
                return TradingSignal(
                    timestamp=int(curr['timestamp']),
                    signal_type=SignalType.REVERSAL_BUY,
                    strength=0.8,
                    price=float(curr['close']),
                    reason="阳包阴 - 强力反转信号",
                    details={'pattern': 'bullish_engulfing'}
                )
            
            # 阴包阳 (Bearish Engulfing)
            prev_bullish = prev['close'] > prev['open']
            curr_bearish = curr['close'] < curr['open']
            
            if (prev_bullish and curr_bearish and
                curr['open'] > prev['close'] and
                curr['close'] < prev['open']):
                
                return TradingSignal(
                    timestamp=int(curr['timestamp']),
                    signal_type=SignalType.REVERSAL_SELL,
                    strength=0.8,
                    price=float(curr['close']),
                    reason="阴包阳 - 强力反转信号",
                    details={'pattern': 'bearish_engulfing'}
                )
        
        # 十字星 (Doji)
        if body_ratio < 0.1 and (upper_shadow > 0 and lower_shadow > 0):
            return TradingSignal(
                timestamp=int(curr['timestamp']),
                signal_type=SignalType.NONE,
                strength=0.3,
                price=float(curr['close']),
                reason="十字星 - 观望信号",
                details={'pattern': 'doji'}
            )
        
        return None
    
    def _detect_rsi_divergence(self, df: pd.DataFrame, idx: int) -> Optional[TradingSignal]:
        """检测RSI背离"""
        if idx < self.rsi_period + 5:
            return None
        
        curr = df.iloc[idx]
        rsi = curr['rsi']
        
        if pd.isna(rsi):
            return None
        
        # 查找最近的价格低点
        lookback = 10
        price_low_idx = idx
        for i in range(idx - lookback, idx):
            if df.iloc[i]['low'] < df.iloc[price_low_idx]['low']:
                price_low_idx = i
        
        # 查找对应的RSI低点
        rsi_at_price_low = df.iloc[price_low_idx]['rsi']
        
        # 底背离: 价格创新低但RSI没有创新低
        if (curr['low'] < df.iloc[price_low_idx]['low'] and 
            rsi > rsi_at_price_low and
            rsi < self.rsi_oversold + 10):
            
            return TradingSignal(
                timestamp=int(curr['timestamp']),
                signal_type=SignalType.REVERSAL_BUY,
                strength=0.75,
                price=float(curr['close']),
                reason="RSI底背离 - 买入信号",
                details={'rsi': rsi, 'rsi_at_low': rsi_at_price_low}
            )
        
        # 查找最近的价格高点
        price_high_idx = idx
        for i in range(idx - lookback, idx):
            if df.iloc[i]['high'] > df.iloc[price_high_idx]['high']:
                price_high_idx = i
        
        rsi_at_price_high = df.iloc[price_high_idx]['rsi']
        
        # 顶背离: 价格创新高但RSI没有创新高
        if (curr['high'] > df.iloc[price_high_idx]['high'] and 
            rsi < rsi_at_price_high and
            rsi > self.rsi_overbought - 10):
            
            return TradingSignal(
                timestamp=int(curr['timestamp']),
                signal_type=SignalType.REVERSAL_SELL,
                strength=0.75,
                price=float(curr['close']),
                reason="RSI顶背离 - 卖出信号",
                details={'rsi': rsi, 'rsi_at_high': rsi_at_price_high}
            )
        
        return None
    
    def _detect_volume_contraction(self, df: pd.DataFrame, idx: int) -> Optional[TradingSignal]:
        """检测成交量萎缩"""
        if idx < 10:
            return None
        
        curr = df.iloc[idx]
        avg_volume = df.iloc[idx-10:idx]['volume'].mean()
        
        if avg_volume == 0:
            return None
        
        volume_ratio = curr['volume'] / avg_volume
        
        # 成交量萎缩
        if volume_ratio < self.volume_ratio:
            # 检查价格位置
            recent_high = df.iloc[idx-5:idx]['high'].max()
            recent_low = df.iloc[idx-5:idx]['low'].min()
            
            if curr['close'] >= recent_high * 0.98:
                return TradingSignal(
                    timestamp=int(curr['timestamp']),
                    signal_type=SignalType.REVERSAL_SELL,
                    strength=0.5 * (1 - volume_ratio),
                    price=float(curr['close']),
                    reason=f"缩量上涨 - 可能见顶 (量比:{volume_ratio:.2f})",
                    details={'volume_ratio': volume_ratio}
                )
            
            if curr['close'] <= recent_low * 1.02:
                return TradingSignal(
                    timestamp=int(curr['timestamp']),
                    signal_type=SignalType.REVERSAL_BUY,
                    strength=0.5 * (1 - volume_ratio),
                    price=float(curr['close']),
                    reason=f"缩量下跌 - 可能见底 (量比:{volume_ratio:.2f})",
                    details={'volume_ratio': volume_ratio}
                )
        
        return None
    
    def _detect_extrema_touch(self, df: pd.DataFrame, idx: int) -> Optional[TradingSignal]:
        """检测触及极值区域"""
        if idx < 5 or 'is_local_high' not in df.columns or 'is_local_low' not in df.columns:
            return None
        
        curr = df.iloc[idx]
        
        # 检查是否触及局部高点
        for i in range(idx - 1, max(0, idx - 10), -1):
            if df.iloc[i].get('is_local_high', False):
                high_price = df.iloc[i]['high']
                if curr['low'] <= high_price * 1.02 and curr['low'] >= high_price * 0.98:
                    return TradingSignal(
                        timestamp=int(curr['timestamp']),
                        signal_type=SignalType.REVERSAL_SELL,
                        strength=0.6,
                        price=float(curr['close']),
                        reason=f"触及阻力位 {high_price:.2f}",
                        details={'type': 'resistance', 'price': high_price}
                    )
        
        # 检查是否触及局部低点
        for i in range(idx - 1, max(0, idx - 10), -1):
            if df.iloc[i].get('is_local_low', False):
                low_price = df.iloc[i]['low']
                if curr['high'] >= low_price * 0.98 and curr['high'] <= low_price * 1.02:
                    return TradingSignal(
                        timestamp=int(curr['timestamp']),
                        signal_type=SignalType.REVERSAL_BUY,
                        strength=0.6,
                        price=float(curr['close']),
                        reason=f"触及支撑位 {low_price:.2f}",
                        details={'type': 'support', 'price': low_price}
                    )
        
        return None
    
    def get_buy_signals(self, df: pd.DataFrame) -> List[TradingSignal]:
        """获取所有买入信号"""
        signals = []
        
        for i in range(len(df)):
            if df.iloc[i]['signal'] == SignalType.REVERSAL_BUY.value:
                signals.append(TradingSignal(
                    timestamp=int(df.iloc[i]['timestamp']),
                    signal_type=SignalType.REVERSAL_BUY,
                    strength=float(df.iloc[i]['signal_strength']),
                    price=float(df.iloc[i]['close']),
                    reason=df.iloc[i]['signal_reason'],
                    details={}
                ))
        
        return signals
    
    def get_sell_signals(self, df: pd.DataFrame) -> List[TradingSignal]:
        """获取所有卖出信号"""
        signals = []
        
        for i in range(len(df)):
            if df.iloc[i]['signal'] == SignalType.REVERSAL_SELL.value:
                signals.append(TradingSignal(
                    timestamp=int(df.iloc[i]['timestamp']),
                    signal_type=SignalType.REVERSAL_SELL,
                    strength=float(df.iloc[i]['signal_strength']),
                    price=float(df.iloc[i]['close']),
                    reason=df.iloc[i]['signal_reason'],
                    details={}
                ))
        
        return signals


def main():
    """测试入口"""
    import sys
    sys.path.append('.')
    
    from extrema import load_data_from_db
    
    config_path = "config.json"
    db_path = "data/trader.db"
    
    # 加载数据
    df = load_data_from_db(db_path, "BTCUSDT")
    print(f"加载了 {len(df)} 条K线数据")
    
    # 检测信号
    detector = SignalDetector(config_path)
    df = detector.detect_all_signals(df)
    
    # 统计信号
    buy_signals = detector.get_buy_signals(df)
    sell_signals = detector.get_sell_signals(df)
    
    print(f"买入信号: {len(buy_signals)}")
    print(f"卖出信号: {len(sell_signals)}")
    
    # 显示最近的信号
    if buy_signals:
        print("\n最近买入信号:")
        for s in buy_signals[-5:]:
            print(f"  {s.timestamp}: {s.reason} @ {s.price}")


if __name__ == "__main__":
    main()
