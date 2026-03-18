"""
极值点识别模块
识别局部极高点(阻力位)和极低点(支撑位)
"""
import sqlite3
import json
import pandas as pd
import numpy as np
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass


@dataclass
class ExtremaPoint:
    """极值点"""
    timestamp: int
    price: float
    type: str  # 'high' or 'low'
    strength: float  # 极值强度 0-1
    
    def to_dict(self):
        return {
            'timestamp': self.timestamp,
            'price': self.price,
            'type': self.type,
            'strength': self.strength
        }


class ExtremaFinder:
    """极值点查找器"""
    
    def __init__(self, config_path: str = "config.json"):
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        self.lookback = self.config['strategy']['lookback_period']
        self.confirmation = self.config['strategy']['confirmation_bars']
    
    def find_local_extrema(self, df: pd.DataFrame) -> Tuple[List[ExtremaPoint], pd.DataFrame]:
        """
        查找局部极值点
        
        Args:
            df: 包含 OHLCV 数据的 DataFrame
        
        Returns:
            极值点列表, 添加了极值标记的 DataFrame
        """
        if len(df) < self.lookback * 2:
            return [], df
        
        df = df.copy()
        df['is_local_high'] = False
        df['is_local_low'] = False
        df['extrema_strength'] = 0.0
        
        extrema_points = []
        
        for i in range(self.lookback, len(df) - self.lookback):
            window = df.iloc[i-self.lookback:i+self.lookback+1]
            
            # 检查是否为局部最高点
            is_high = True
            for j in range(len(window)):
                if j != self.lookback and window.iloc[j]['high'] >= df.iloc[i]['high']:
                    is_high = False
                    break
            
            # 检查是否为局部最低点
            is_low = True
            for j in range(len(window)):
                if j != self.lookback and window.iloc[j]['low'] <= df.iloc[i]['low']:
                    is_low = False
                    break
            
            if is_high:
                strength = self._calculate_strength(df, i, 'high')
                point = ExtremaPoint(
                    timestamp=int(df.iloc[i]['timestamp']),
                    price=float(df.iloc[i]['high']),
                    type='high',
                    strength=strength
                )
                extrema_points.append(point)
                df.loc[df.index[i], 'is_local_high'] = True
                df.loc[df.index[i], 'extrema_strength'] = strength
                
            elif is_low:
                strength = self._calculate_strength(df, i, 'low')
                point = ExtremaPoint(
                    timestamp=int(df.iloc[i]['timestamp']),
                    price=float(df.iloc[i]['low']),
                    type='low',
                    strength=strength
                )
                extrema_points.append(point)
                df.loc[df.index[i], 'is_local_low'] = True
                df.loc[df.index[i], 'extrema_strength'] = strength
        
        return extrema_points, df
    
    def _calculate_strength(self, df: pd.DataFrame, idx: int, extrema_type: str) -> float:
        """
        计算极值强度
        
        基于:
        1. 极值与周围价格的偏离程度
        2. 成交量配合
        3. 确认所需的bar数
        """
        lookback = min(self.lookback, idx, len(df) - idx - 1)
        
        if lookback == 0:
            return 0.0
        
        if extrema_type == 'high':
            prices = df.iloc[idx-lookback:idx+lookback+1]['high'].values
            center_price = df.iloc[idx]['high']
            others_max = np.max([prices[i] for i in range(len(prices)) if i != lookback])
            price_strength = (center_price - others_max) / others_max if others_max > 0 else 0
        else:
            prices = df.iloc[idx-lookback:idx+lookback+1]['low'].values
            center_price = df.iloc[idx]['low']
            others_min = np.min([prices[i] for i in range(len(prices)) if i != lookback])
            price_strength = (others_min - center_price) / others_min if others_min > 0 else 0
        
        # 成交量因子
        avg_volume = df.iloc[idx-lookback:idx+lookback+1]['volume'].mean()
        volume_ratio = df.iloc[idx]['volume'] / avg_volume if avg_volume > 0 else 1
        volume_factor = min(volume_ratio / 2, 1.0)
        
        # 综合强度
        strength = (price_strength * 10 + volume_factor) / 2
        return min(max(strength, 0), 1)
    
    def find_support_resistance_zones(self, extrema_points: List[ExtremaPoint], 
                                     tolerance: float = 0.02) -> Tuple[List[Dict], List[Dict]]:
        """
        查找支撑/阻力区域
        
        Args:
            extrema_points: 极值点列表
            tolerance: 价格容忍度(百分比)
        
        Returns:
            支撑区域列表, 阻力区域列表
        """
        if not extrema_points:
            return [], []
        
        highs = [p for p in extrema_points if p.type == 'high']
        lows = [p for p in extrema_points if p.type == 'low']
        
        # 聚类极值点形成区域
        resistance_zones = self._cluster_prices(highs, tolerance)
        support_zones = self._cluster_prices(lows, tolerance)
        
        return support_zones, resistance_zones
    
    def _cluster_prices(self, points: List[ExtremaPoint], 
                       tolerance: float) -> List[Dict]:
        """将相近价格的极值点聚类成区域"""
        if not points:
            return []
        
        # 按价格排序
        sorted_points = sorted(points, key=lambda p: p.price)
        clusters = []
        current_cluster = [sorted_points[0]]
        
        for i in range(1, len(sorted_points)):
            price_diff = abs(sorted_points[i].price - current_cluster[-1].price) / current_cluster[-1].price
            
            if price_diff <= tolerance:
                current_cluster.append(sorted_points[i])
            else:
                clusters.append(current_cluster)
                current_cluster = [sorted_points[i]]
        
        clusters.append(current_cluster)
        
        # 转换为区域
        zones = []
        for cluster in clusters:
            prices = [p.price for p in cluster]
            strengths = [p.strength for p in cluster]
            zone = {
                'min_price': min(prices),
                'max_price': max(prices),
                'avg_price': np.mean(prices),
                'strength': np.mean(strengths),
                'point_count': len(cluster),
                'timestamps': [p.timestamp for p in cluster]
            }
            zones.append(zone)
        
        return zones
    
    def find_nearest_zone(self, price: float, zones: List[Dict]) -> Optional[Dict]:
        """查找最近的支撑/阻力区域"""
        if not zones:
            return None
        
        nearest = None
        min_dist = float('inf')
        
        for zone in zones:
            zone_mid = zone['avg_price']
            dist = abs(price - zone_mid) / price
            
            if dist < min_dist:
                min_dist = dist
                nearest = zone
        
        return nearest


def load_data_from_db(db_path: str, symbol: str, 
                      start_ts: int = None, end_ts: int = None) -> pd.DataFrame:
    """从数据库加载数据为DataFrame"""
    conn = sqlite3.connect(db_path)
    
    query = "SELECT * FROM klines WHERE symbol = ?"
    params = [symbol]
    
    if start_ts:
        query += " AND timestamp >= ?"
        params.append(start_ts)
    if end_ts:
        query += " AND timestamp <= ?"
        params.append(end_ts)
    
    query += " ORDER BY timestamp ASC"
    
    df = pd.read_sql_query(query, conn, params=params)
    conn.close()
    
    return df


def main():
    """测试入口"""
    config_path = "config.json"
    db_path = "data/trader.db"
    
    # 加载数据
    df = load_data_from_db(db_path, "BTCUSDT")
    print(f"加载了 {len(df)} 条K线数据")
    
    # 查找极值
    finder = ExtremaFinder(config_path)
    extrema, df = finder.find_local_extrema(df)
    
    print(f"找到 {len(extrema)} 个极值点")
    
    highs = [e for e in extrema if e.type == 'high']
    lows = [e for e in extrema if e.type == 'low']
    print(f"  极高点: {len(highs)}")
    print(f"  极低点: {len(lows)}")
    
    # 查找区域
    support, resistance = finder.find_support_resistance_zones(extrema)
    print(f"支撑区域: {len(support)}")
    print(f"阻力区域: {len(resistance)}")


if __name__ == "__main__":
    main()
