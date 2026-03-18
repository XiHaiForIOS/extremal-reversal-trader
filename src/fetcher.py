"""
K线数据获取模块
支持从 Binance API 获取历史K线数据
"""
import sqlite3
import json
import os
import requests
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import time


class KLineFetcher:
    """K线数据获取器"""
    
    def __init__(self, config_path: str = "config.json"):
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        self.db_path = self.config['database']['path']
        self._init_database()
    
    def _init_database(self):
        """初始化数据库"""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS klines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                interval TEXT NOT NULL,
                timestamp INTEGER NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL NOT NULL,
                quote_volume REAL,
                trades INTEGER,
                UNIQUE(symbol, interval, timestamp)
            )
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_symbol_time 
            ON klines(symbol, interval, timestamp)
        ''')
        conn.commit()
        conn.close()
    
    def fetch_binance(self, symbol: str, interval: str = "1h", 
                     start_ts: int = None, end_ts: int = None,
                     limit: int = 1000) -> List[Dict]:
        """
        从 Binance 获取K线数据
        
        Args:
            symbol: 交易对，如 BTCUSDT
            interval: K线周期，如 1h, 4h, 1d
            start_ts: 开始时间戳(毫秒)
            end_ts: 结束时间戳(毫秒)
            limit: 每次请求数量上限
        
        Returns:
            K线数据列表
        """
        url = "https://api.binance.com/api/v3/klines"
        
        if end_ts is None:
            end_ts = int(datetime.now().timestamp() * 1000)
        if start_ts is None:
            start_ts = end_ts - (self.config['data']['default_days'] * 24 * 60 * 60 * 1000)
        
        all_klines = []
        
        while start_ts < end_ts:
            params = {
                'symbol': symbol,
                'interval': interval,
                'startTime': start_ts,
                'endTime': end_ts,
                'limit': limit
            }
            
            try:
                response = requests.get(url, params=params, timeout=10)
                response.raise_for_status()
                klines = response.json()
                
                if not klines:
                    break
                
                all_klines.extend(klines)
                start_ts = klines[-1][0] + 1
                time.sleep(0.2)  # 避免触发速率限制
                
            except requests.exceptions.RequestException as e:
                print(f"获取数据失败: {e}")
                break
        
        return all_klines
    
    def save_to_db(self, symbol: str, interval: str, klines: List):
        """保存K线到数据库"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        for k in klines:
            try:
                cursor.execute('''
                    INSERT OR REPLACE INTO klines 
                    (symbol, interval, timestamp, open, high, low, close, volume, quote_volume, trades)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    symbol, interval, k[0], float(k[1]), float(k[2]),
                    float(k[3]), float(k[4]), float(k[5]), 
                    float(k[7]) if len(k) > 7 else None,
                    k[8] if len(k) > 8 else None
                ))
            except Exception as e:
                print(f"保存数据失败: {e}")
        
        conn.commit()
        conn.close()
        print(f"已保存 {len(klines)} 条K线数据: {symbol} {interval}")
    
    def load_from_db(self, symbol: str, interval: str = "1h",
                     start_ts: int = None, end_ts: int = None) -> List[Dict]:
        """从数据库加载K线"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        query = "SELECT * FROM klines WHERE symbol = ? AND interval = ?"
        params = [symbol, interval]
        
        if start_ts:
            query += " AND timestamp >= ?"
            params.append(start_ts)
        if end_ts:
            query += " AND timestamp <= ?"
            params.append(end_ts)
        
        query += " ORDER BY timestamp ASC"
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        return [dict(row) for row in rows]
    
    def fetch_and_save(self, symbol: str, interval: str = "1h", 
                       days: int = None) -> List[Dict]:
        """获取并保存数据"""
        if days:
            end_ts = int(datetime.now().timestamp() * 1000)
            start_ts = end_ts - (days * 24 * 60 * 60 * 1000)
        else:
            start_ts = None
            end_ts = None
        
        klines = self.fetch_binance(symbol, interval, start_ts, end_ts)
        
        if klines:
            self.save_to_db(symbol, interval, klines)
        
        return klines


def main():
    """命令行入口"""
    import argparse
    
    parser = argparse.ArgumentParser(description='K线数据获取')
    parser.add_argument('--symbol', default='BTCUSDT', help='交易对')
    parser.add_argument('--interval', default='1h', help='K线周期')
    parser.add_argument('--days', type=int, default=365, help='获取天数')
    
    args = parser.parse_args()
    
    fetcher = KLineFetcher()
    fetcher.fetch_and_save(args.symbol, args.interval, args.days)
    
    print(f"数据获取完成: {args.symbol} {args.interval}")


if __name__ == "__main__":
    main()
