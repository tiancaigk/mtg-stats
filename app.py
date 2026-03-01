#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
万智牌玩家参赛统计系统
🚗 车车出品

v2.0 - 添加管理员登录功能
"""

from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, date, timedelta
from functools import wraps
import re
import os
import hashlib

app = Flask(__name__)
app.config['SECRET_KEY'] = 'mtg-stats-secret-key-2026-char-' + os.urandom(16).hex()
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///players.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# 管理员配置（实际使用建议环境变量）
ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'admin123'  # 建议修改为强密码

db = SQLAlchemy(app)

# 登录验证装饰器
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            flash('⚠️ 请先登录', 'error')
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

# 检查是否登录的辅助函数
def is_logged_in():
    return 'logged_in' in session

# 数据库模型
class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    notes = db.Column(db.Text, default='')
    games = db.relationship('GameRecord', backref='player', lazy=True, cascade='all, delete-orphan')
    
    @property
    def games_played(self):
        return len(self.games)
    
    @property
    def first_played(self):
        if self.games:
            return min(g.date for g in self.games)
        return None
    
    @property
    def last_played(self):
        if self.games:
            return max(g.date for g in self.games)
        return None
    
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'games_played': self.games_played,
            'first_played': self.first_played.strftime('%Y-%m-%d') if self.first_played else '',
            'last_played': self.last_played.strftime('%Y-%m-%d') if self.last_played else '',
            'notes': self.notes
        }

class GameRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey('player.id'), nullable=False)
    date = db.Column(db.Date, nullable=False, default=datetime.now().date)
    event_name = db.Column(db.String(200), default='')
    notes = db.Column(db.Text, default='')

# 解析回报文本提取玩家名字
def parse_players_from_report(text):
    players = []
    
    # 找分隔线
    separator_match = re.search(r'-{10,}|={10,}', text)
    if not separator_match:
        return players  # 没有分隔线，返回空列表
    
    separator_pos = separator_match.end()
    after_separator = text[separator_pos:]
    
    # 找结束标记
    end_match = re.search(r'赛事链接.*Copyright|Copyright.*Wizards', after_separator)
    if end_match:
        player_section = after_separator[:end_match.start()]
    else:
        player_section = after_separator
    
    # 按换行分割
    lines = player_section.strip().split('\n')
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if re.match(r'^\d+$', line):
            continue
        if '牌手' in line or '桌号' in line:
            continue
        players.append(line)
    
    return players

# 首页 - 玩家列表
@app.route('/')
def index():
    players = Player.query.all()
    # 按场次倒序排序（property 无法直接在 SQL 中排序）
    players = sorted(players, key=lambda p: (-p.games_played, p.name))
    return render_template('index.html', players=players, is_logged_in=is_logged_in())

# 处理赛事回报（自动导入 + 增加场次）
@app.route('/process_report', methods=['POST'])
@login_required
def process_report():
    text = request.form.get('report_text', '')
    if not text:
        flash('❌ 请输入赛事回报', 'error')
        return redirect(url_for('index'))
    
    player_names = parse_players_from_report(text)
    if not player_names:
        flash('❌ 未解析到玩家名字，请检查格式', 'error')
        return redirect(url_for('index'))
    
    # 尝试从文本中提取日期
    date_match = re.search(r'(\d{4})[./-](\d{1,2})[./-](\d{1,2})', text)
    event_date = None
    if date_match:
        try:
            event_date = datetime(int(date_match.group(1)), int(date_match.group(2)), int(date_match.group(3))).date()
        except:
            event_date = datetime.now().date()
    else:
        event_date = datetime.now().date()
    
    # 尝试提取赛事名称
    event_match = re.search(r'赛事[：:]\s*([^(]+)', text)
    event_name = event_match.group(1).strip() if event_match else ''
    
    new_players = []
    updated_players = []
    
    for name in player_names:
        player = Player.query.filter_by(name=name).first()
        if player:
            # 老玩家：添加一场记录
            game = GameRecord(player_id=player.id, date=event_date, event_name=event_name)
            db.session.add(game)
            updated_players.append(name)
        else:
            # 新玩家：创建并添加第一场记录
            player = Player(name=name)
            db.session.add(player)
            db.session.flush()  # 获取 player.id
            game = GameRecord(player_id=player.id, date=event_date, event_name=event_name)
            db.session.add(game)
            new_players.append(name)
    
    db.session.commit()
    
    msg = f'✅ 处理 {len(player_names)} 位玩家'
    if new_players:
        msg += f'，新增 {len(new_players)} 人'
    if updated_players:
        msg += f'，{len(updated_players)} 人已参赛（各 +1 场）'
    flash(msg, 'success')
    
    return redirect(url_for('index'))

# 玩家详情页面
@app.route('/player/<int:player_id>')
def player_detail(player_id):
    player = Player.query.get_or_404(player_id)
    games = GameRecord.query.filter_by(player_id=player_id).order_by(GameRecord.date.desc()).all()
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('player_detail.html', player=player, games=games, today=today, is_logged_in=is_logged_in())

# 手动修改玩家基本信息
@app.route('/player/<int:player_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_player(player_id):
    player = Player.query.get_or_404(player_id)
    
    if request.method == 'POST':
        player.name = request.form.get('name', player.name)
        player.notes = request.form.get('notes', '')
        db.session.commit()
        flash('✅ 玩家信息已更新', 'success')
        return redirect(url_for('player_detail', player_id=player.id))
    
    return render_template('edit.html', player=player)

# 手动添加场次
@app.route('/player/<int:player_id>/add_game', methods=['POST'])
@login_required
def add_game(player_id):
    player = Player.query.get_or_404(player_id)
    date_str = request.form.get('date')
    event_name = request.form.get('event_name', '')
    notes = request.form.get('notes', '')
    
    if not date_str:
        flash('❌ 请选择日期', 'error')
        return redirect(url_for('player_detail', player_id=player.id))
    
    try:
        game_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except:
        flash('❌ 日期格式错误', 'error')
        return redirect(url_for('player_detail', player_id=player.id))
    
    game = GameRecord(player_id=player.id, date=game_date, event_name=event_name, notes=notes)
    db.session.add(game)
    db.session.commit()
    
    flash('✅ 已添加场次记录', 'success')
    return redirect(url_for('player_detail', player_id=player.id))

# 删除场次
@app.route('/game/<int:game_id>/delete', methods=['POST'])
@login_required
def delete_game(game_id):
    game = GameRecord.query.get_or_404(game_id)
    player_id = game.player_id
    db.session.delete(game)
    db.session.commit()
    flash('✅ 已删除场次记录', 'success')
    return redirect(url_for('player_detail', player_id=player_id))

# 删除玩家
@app.route('/player/<int:player_id>/delete', methods=['POST'])
@login_required
def delete_player(player_id):
    player = Player.query.get_or_404(player_id)
    db.session.delete(player)
    db.session.commit()
    flash('✅ 玩家已删除', 'success')
    return redirect(url_for('index'))

# 统计页面
@app.route('/stats')
def stats():
    time_range = request.args.get('range', 'all')  # all/week/month/year
    
    # 计算日期范围
    from datetime import timedelta
    today = date.today()
    
    if time_range == 'week':
        # 自然周（本周一开始）
        start_date = today - timedelta(days=today.weekday())
        end_date = today
    elif time_range == 'month':
        # 自然月
        start_date = today.replace(day=1)
        end_date = today
    elif time_range == 'year':
        # 自然年
        start_date = today.replace(month=1, day=1)
        end_date = today
    else:
        start_date = None
        end_date = None
    
    # 获取玩家和他们的比赛记录
    all_players = Player.query.all()
    
    # 根据时间范围过滤
    if start_date:
        # 计算每个玩家在时间范围内的场次
        player_stats = []
        for p in all_players:
            games_in_range = [g for g in p.games if start_date <= g.date <= end_date]
            if games_in_range:  # 只显示有比赛的玩家
                player_stats.append({
                    'player': p,
                    'games_count': len(games_in_range),
                    'first_game': min(g.date for g in games_in_range),
                    'last_game': max(g.date for g in games_in_range)
                })
        # 按场次排序
        player_stats.sort(key=lambda x: (-x['games_count'], x['player'].name))
        total_players = len(player_stats)
        total_games = sum(ps['games_count'] for ps in player_stats)
        avg_games = round(total_games / total_players, 1) if total_players > 0 else 0
        top_players = player_stats[:5]
    else:
        # 全部时间
        player_stats = [{'player': p, 'games_count': p.games_played, 
                        'first_game': p.first_played, 'last_game': p.last_played} 
                       for p in all_players if p.games_played > 0]
        player_stats.sort(key=lambda x: (-x['games_count'], x['player'].name))
        total_players = len(player_stats)
        total_games = sum(ps['games_count'] for ps in player_stats)
        avg_games = round(total_games / total_players, 1) if total_players > 0 else 0
        top_players = player_stats[:5]
    
    return render_template('stats.html', 
                         player_stats=player_stats,
                         total_players=total_players,
                         total_games=total_games,
                         avg_games=avg_games,
                         top_players=top_players,
                         time_range=time_range,
                         start_date=start_date.strftime('%Y-%m-%d') if start_date else '全部',
                         end_date=end_date.strftime('%Y-%m-%d') if end_date else '至今',
                         is_logged_in=is_logged_in())

# API - 获取所有玩家
@app.route('/api/players')
def api_players():
    players = Player.query.order_by(Player.games_played.desc()).all()
    return jsonify([p.to_dict() for p in players])

# 登录页面
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '')
        password = request.form.get('password', '')
        next_url = request.form.get('next', url_for('index'))
        
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['logged_in'] = True
            session['username'] = username
            flash('✅ 登录成功！', 'success')
            return redirect(next_url)
        else:
            flash('❌ 用户名或密码错误', 'error')
    
    next_url = request.args.get('next', url_for('index'))
    return render_template('login.html', next=next_url)

# 登出
@app.route('/logout')
def logout():
    session.clear()
    flash('👋 已登出', 'success')
    return redirect(url_for('index'))

# 修改密码页面
@app.route('/change_password', methods=['GET', 'POST'])
@login_required
def change_password():
    global ADMIN_PASSWORD
    
    if request.method == 'POST':
        old_password = request.form.get('old_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        if old_password != ADMIN_PASSWORD:
            flash('❌ 原密码错误', 'error')
        elif len(new_password) < 6:
            flash('❌ 新密码至少 6 位', 'error')
        elif new_password != confirm_password:
            flash('❌ 两次输入的新密码不一致', 'error')
        else:
            ADMIN_PASSWORD = new_password
            flash('✅ 密码已修改，请重新登录', 'success')
            return redirect(url_for('logout'))
    
    return render_template('change_password.html')

# 初始化数据库
def init_db():
    with app.app_context():
        db.create_all()
        print('📦 数据库已初始化')

if __name__ == '__main__':
    init_db()
    # 获取局域网 IP
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        local_ip = s.getsockname()[0]
        s.close()
    except:
        local_ip = '127.0.0.1'
    
    print(f'\n🚗 车车的万智牌统计系统启动啦！')
    print(f'📍 本地访问：http://127.0.0.1:5000')
    print(f'🌐 局域网访问：http://{local_ip}:5000')
    print(f'📊 统计页面：http://{local_ip}:5000/stats\n')
    
    app.run(host='0.0.0.0', port=5002, debug=True)
