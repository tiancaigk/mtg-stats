from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, date, timedelta
from functools import wraps
import re
import os
import hashlib

# Vercel serverless 兼容
app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'mtg-stats-secret-key-2026')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///players.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# 管理员配置
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'admin123')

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

def is_logged_in():
    return 'logged_in' in session

# 数据库模型
class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    notes = db.Column(db.Text)
    games = db.relationship('GameRecord', backref='player', lazy=True, cascade='all, delete-orphan')

    @property
    def games_played(self):
        return self.games.__len__()

    @property
    def first_played(self):
        if not self.games:
            return None
        return min(g.date for g in self.games)

    @property
    def last_played(self):
        if not self.games:
            return None
        return max(g.date for g in self.games)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'notes': self.notes,
            'games_played': self.games_played,
            'first_played': self.first_played.strftime('%Y-%m-%d') if self.first_played else None,
            'last_played': self.last_played.strftime('%Y-%m-%d') if self.last_played else None
        }

class GameRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey('player.id'), nullable=False)
    date = db.Column(db.Date, nullable=False, default=datetime.now)
    event_name = db.Column(db.String(200))
    notes = db.Column(db.Text)

# 初始化数据库
with app.app_context():
    db.create_all()

def parse_players_from_report(report_text):
    players = []
    lines = report_text.strip().split('\n')
    for line in lines:
        line = line.strip()
        if line and not line.startswith('-') and not line.startswith('='):
            players.append(line)
    return players

# 路由
@app.route('/')
def index():
    players = Player.query.all()
    players = sorted(players, key=lambda p: (-p.games_played, p.name))
    return render_template('index.html', players=players, is_logged_in=is_logged_in())

@app.route('/stats')
def stats():
    time_range = request.args.get('range', 'all')
    today = date.today()
    
    if time_range == 'week':
        start_date = today - timedelta(days=today.weekday())
        end_date = today
    elif time_range == 'month':
        start_date = today.replace(day=1)
        end_date = today
    elif time_range == 'year':
        start_date = today.replace(month=1, day=1)
        end_date = today
    else:
        start_date = None
        end_date = None
    
    players = Player.query.all()
    player_stats = []
    total_games = 0
    
    for player in players:
        if start_date and end_date:
            games_in_range = [g for g in player.games if start_date <= g.date <= end_date]
            games_count = len(games_in_range)
        else:
            games_count = player.games_played
        
        if games_count > 0:
            player_stats.append({
                'player': player,
                'games': games_count
            })
            total_games += games_count
    
    player_stats.sort(key=lambda x: (-x['games'], x['player'].name))
    top_players = player_stats[:5]
    total_players = len(player_stats)
    avg_games = round(total_games / total_players, 2) if total_players > 0 else 0
    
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

@app.route('/process_report', methods=['POST'])
@login_required
def process_report():
    report_text = request.form.get('report_text', '')
    player_names = parse_players_from_report(report_text)
    
    date_match = re.search(r'(\d{4}-\d{2}-\d{2})', report_text)
    game_date = datetime.strptime(date_match.group(1), '%Y-%m-%d').date() if date_match else date.today()
    
    event_match = re.search(r'(?:赛事 | 比赛 | 活动)[:：]?\s*(.+?)(?:\n|$)', report_text)
    event_name = event_match.group(1).strip() if event_match else '未知赛事'
    
    created_count = 0
    updated_count = 0
    
    for name in player_names:
        player = Player.query.filter_by(name=name).first()
        if not player:
            player = Player(name=name)
            db.session.add(player)
            created_count += 1
        
        game = GameRecord(player_id=player.id, date=game_date, event_name=event_name)
        db.session.add(game)
        updated_count += 1
    
    db.session.commit()
    flash(f'✅ 处理完成！新创建 {created_count} 位玩家，更新 {updated_count} 条记录', 'success')
    return redirect(url_for('index'))

@app.route('/player/<int:player_id>')
def player_detail(player_id):
    player = Player.query.get_or_404(player_id)
    games = GameRecord.query.filter_by(player_id=player_id).order_by(GameRecord.date.desc()).all()
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('player_detail.html', player=player, games=games, today=today, is_logged_in=is_logged_in())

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
    return render_template('edit.html', player=player, is_logged_in=is_logged_in())

@app.route('/player/<int:player_id>/add_game', methods=['POST'])
@login_required
def add_game(player_id):
    player = Player.query.get_or_404(player_id)
    date_str = request.form.get('date', datetime.now().strftime('%Y-%m-%d'))
    event_name = request.form.get('event_name', '')
    notes = request.form.get('notes', '')
    
    game_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    game = GameRecord(player_id=player.id, date=game_date, event_name=event_name, notes=notes)
    db.session.add(game)
    db.session.commit()
    
    flash('✅ 场次已添加', 'success')
    return redirect(url_for('player_detail', player_id=player.id))

@app.route('/game/<int:game_id>/delete', methods=['POST'])
@login_required
def delete_game(game_id):
    game = GameRecord.query.get_or_404(game_id)
    player_id = game.player_id
    db.session.delete(game)
    db.session.commit()
    flash('✅ 场次已删除', 'success')
    return redirect(url_for('player_detail', player_id=player_id))

@app.route('/player/<int:player_id>/delete', methods=['POST'])
@login_required
def delete_player(player_id):
    player = Player.query.get_or_404(player_id)
    db.session.delete(player)
    db.session.commit()
    flash('✅ 玩家已删除', 'success')
    return redirect(url_for('index'))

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

@app.route('/logout')
def logout():
    session.clear()
    flash('👋 已登出', 'success')
    return redirect(url_for('index'))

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

@app.route('/api/players')
def api_players():
    players = Player.query.order_by(Player.games_played.desc()).all()
    return jsonify([p.to_dict() for p in players])

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5002)
