#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据库迁移脚本 - 将旧的 games_played 字段迁移到 GameRecord 表
"""

import sqlite3
from datetime import datetime
import os

DB_PATH = os.path.join(os.path.dirname(__file__), 'instance', 'players.db')

def migrate():
    if not os.path.exists(DB_PATH):
        print('❌ 数据库不存在')
        return
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # 检查是否有旧的 games_played 列
    cursor.execute("PRAGMA table_info(player)")
    columns = [col[1] for col in cursor.fetchall()]
    
    if 'games_played' not in columns:
        print('✅ 数据库已经是最新版本，无需迁移')
        conn.close()
        return
    
    print('🔄 开始迁移...')
    
    # 创建 GameRecord 表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS game_record (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id INTEGER NOT NULL,
            date DATE NOT NULL,
            event_name VARCHAR(200) DEFAULT '',
            notes TEXT DEFAULT '',
            FOREIGN KEY (player_id) REFERENCES player (id)
        )
    ''')
    
    # 获取所有玩家及其场次
    cursor.execute('SELECT id, games_played, first_played, last_played FROM player WHERE games_played > 0')
    players = cursor.fetchall()
    
    total_games = 0
    for player_id, games_played, first_played, last_played in players:
        # 为每个玩家的每场比赛创建记录
        if first_played and last_played:
            # 使用最后参赛日期
            date = last_played
        else:
            date = datetime.now().strftime('%Y-%m-%d')
        
        # 创建 games_played 条记录
        for i in range(games_played):
            cursor.execute(
                'INSERT INTO game_record (player_id, date, event_name, notes) VALUES (?, ?, ?, ?)',
                (player_id, date, '迁移数据', '')
            )
            total_games += 1
    
    # 删除旧的 games_played 列（SQLite 不支持直接删除列，需要重建表）
    # 简单做法：保留旧列但不使用
    
    conn.commit()
    conn.close()
    
    print(f'✅ 迁移完成！共创建 {total_games} 条比赛记录')

if __name__ == '__main__':
    migrate()
