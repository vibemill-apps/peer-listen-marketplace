import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template_string, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///peer_support.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    credits = db.Column(db.Integer, default=10)
    is_listener = db.Column(db.Boolean, default=False)

class Listener(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    bio = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(50), nullable=False)  # stress, loneliness, academic_pressure, etc.
    timezone = db.Column(db.String(50), nullable=False)
    availability = db.Column(db.Text, nullable=True)
    credits_per_session = db.Column(db.Integer, default=1)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='listeners')

class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    listener_id = db.Column(db.Integer, db.ForeignKey('listener.id'), nullable=False)
    seeker_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    session_time = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), default='pending')  # pending, confirmed, completed, cancelled
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    listener = db.relationship('Listener', backref='bookings')
    seeker = db.relationship('User', foreign_keys=[seeker_id], backref='bookings_as_seeker')

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Templates as strings
BASE_TEMPLATE = '''
<!doctype html>
<html>
<head>
    <title>Peer Support Marketplace</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
</head>
<body>
    <nav>
        <div class="nav-left">
            <a href="/" class="brand">PeerSupport</a>
            <a href="/">Browse Listeners</a>
            {% if current_user.is_authenticated %}
                <a href="/dashboard">Dashboard</a>
                <a href="/listeners/new">Become a Listener</a>
            {% endif %}
        </div>
        <div class="nav-right">
            {% if current_user.is_authenticated %}
                <span>Credits: {{ current_user.credits }}</span>
                <a href="/logout">Logout ({{ current_user.username }})</a>
            {% else %}
                <a href="/login">Login</a>
                <a href="/register">Register</a>
            {% endif %}
        </div>
    </nav>
    <div class="container">
        {% with messages = get_flashed_messages() %}
            {% if messages %}
                <ul class="flashes">
                {% for message in messages %}
                    <li>{{ message }}</li>
                {% endfor %}
                </ul>
            {% endif %}
        {% endwith %}
        {% block content %}{% endblock %}
    </div>
</body>
</html>
'''

INDEX_TEMPLATE = '''
{% extends "base.html" %}
{% block content %}
<h1>Peer Support Listeners</h1>
<form method="GET" action="/" class="filter-form">
    <select name="category">
        <option value="">All Categories</option>
        <option value="stress" {{ 'selected' if request.args.get('category')=='stress' else '' }}>Stress</option>
        <option value="loneliness" {{ 'selected' if request.args.get('category')=='loneliness' else '' }}>Loneliness</option>
        <option value="academic_pressure" {{ 'selected' if request.args.get('category')=='academic_pressure' else '' }}>Academic Pressure</option>
        <option value="other" {{ 'selected' if request.args.get('category')=='other' else '' }}>Other</option>
    </select>
    <input type="text" name="search" placeholder="Search name or bio..." value="{{ request.args.get('search','') }}">
    <button type="submit">Filter</button>
</form>
<div class="listener-grid">
    {% for listener in listeners %}
    <div class="card">
        <h3><a href="/listeners/{{ listener.id }}">{{ listener.name }}</a></h3>
        <p class="category">{{ listener.category }}</p>
        <p class="bio">{{ listener.bio[:100] }}{% if listener.bio|length > 100 %}...{% endif %}</p>
        <p class="credits">{{ listener.credits_per_session }} credit/session</p>
        <p class="timezone">{{ listener.timezone }}</p>
    </div>
    {% else %}
    <p>No listeners found.</p>
    {% endfor %}
</div>
{% endblock %}
'''

DETAIL_TEMPLATE = '''
{% extends "base.html" %}
{% block content %}
<div class="detail">
    <h1>{{ listener.name }}</h1>
    <p><strong>Category:</strong> {{ listener.category }}</p>
    <p><strong>Timezone:</strong> {{ listener.timezone }}</p>
    <p><strong>Availability:</strong> {{ listener.availability }}</p>
    <p><strong>Credits per session:</strong> {{ listener.credits_per_session }}</p>
    <h2>Bio</h2>
    <p>{{ listener.bio }}</p>
    {% if current_user.is_authenticated and current_user.id != listener.user_id %}
        <form method="POST" action="/listeners/{{ listener.id }}/book">
            <button type="submit">Book a Session ({{ listener.credits_per_session }} credit)</button>
        </form>
    {% elif current_user.is_authenticated and current_user.id == listener.user_id %}
        <p><em>This is your listener profile.</em></p>
    {% else %}
        <p><a href="/login">Login</a> to book a session.</p>
    {% endif %}
</div>
{% endblock %}
'''

NEW_LISTENER_TEMPLATE = '''
{% extends "base.html" %}
{% block content %}
<h1>Become a Listener</h1>
<form method="POST" action="/listeners/new">
    <label>Display Name (anonymous allowed):</label>
    <input type="text" name="name" required>
    <label>Category:</label>
    <select name="category">
        <option value="stress">Stress</option>
        <option value="loneliness">Loneliness</option>
        <option value="academic_pressure">Academic Pressure</option>
        <option value="other">Other</option>
    </select>
    <label>Timezone:</label>
    <input type="text" name="timezone" placeholder="e.g. EST" required>
    <label>Availability:</label>
    <textarea name="availability" placeholder="e.g. Mon-Fri 6pm-9pm"></textarea>
    <label>Bio:</label>
    <textarea name="bio" rows="5"></textarea>
    <label>Credits per session:</label>
    <input type="number" name="credits_per_session" value="1" min="1" max="10">
    <button type="submit">Submit</button>
</form>
{% endblock %}
'''

LOGIN_TEMPLATE = '''
{% extends "base.html" %}
{% block content %}
<h1>Login</h1>
<form method="POST" action="/login">
    <label>Username:</label>
    <input type="text" name="username" required>
    <label>Password:</label>
    <input type="password" name="password" required>
    <button type="submit">Login</button>
</form>
<p>Don't have an account? <a href="/register">Register</a></p>
{% endblock %}
'''

REGISTER_TEMPLATE = '''
{% extends "base.html" %}
{% block content %}
<h1>Register</h1>
<form method="POST" action="/register">
    <label>Username:</label>
    <input type="text" name="username" required>
    <label>Email:</label>
    <input type="email" name="email" required>
    <label>Password:</label>
    <input type="password" name="password" required>
    <button type="submit">Register</button>
</form>
<p>Already have an account? <a href="/login">Login</a></p>
{% endblock %}
'''

DASHBOARD_TEMPLATE = '''
{% extends "base.html" %}
{% block content %}
<h1>Dashboard</h1>
<h2>My Listener Profiles</h2>
{% for listener in my_listeners %}
    <div class="card">
        <h3><a href="/listeners/{{ listener.id }}">{{ listener.name }}</a></h3>
        <p>{{ listener.category }} | {{ listener.credits_per_session }} credits</p>
        <p>Bookings: {{ listener.bookings|length }}</p>
    </div>
{% else %}
    <p>You haven't created any listener profiles. <a href="/listeners/new">Become a listener</a></p>
{% endfor %}

<h2>My Bookings (as Seeker)</h2>
{% for booking in my_bookings %}
    <div class="card">
        <p>Listener: {{ booking.listener.name }}</p>
        <p>Status: {{ booking.status }}</p>
        <p>Booked on: {{ booking.created_at.strftime('%Y-%m-%d %H:%M') }}</p>
    </div>
{% else %}
    <p>No bookings yet.</p>
{% endfor %}
{% endblock %}
'''

# Routes
@app.route('/')
def index():
    query = Listener.query
    category = request.args.get('category')
    search = request.args.get('search')
    if category:
        query = query.filter_by(category=category)
    if search:
        query = query.filter(Listener.name.contains(search) | Listener.bio.contains(search))
    listeners = query.all()
    return render_template_string(INDEX_TEMPLATE, listeners=listeners)

@app.route('/listeners/<int:listener_id>')
def listener_detail(listener_id):
    listener = Listener.query.get_or_404(listener_id)
    return render_template_string(DETAIL_TEMPLATE, listener=listener)

@app.route('/listeners/new', methods=['GET', 'POST'])
@login_required
def new_listener():
    if request.method == 'POST':
        name = request.form['name']
        category = request.form['category']
        timezone = request.form['timezone']
        availability = request.form.get('availability', '')
        bio = request.form.get('bio', '')
        credits_per_session = int(request.form['credits_per_session'])
        listener = Listener(
            user_id=current_user.id,
            name=name,
            category=category,
            timezone=timezone,
            availability=availability,
            bio=bio,
            credits_per_session=credits_per_session
        )
        db.session.add(listener)
        current_user.is_listener = True
        db.session.commit()
        flash('Listener profile created!')
        return redirect(url_for('listener_detail', listener_id=listener.id))
    return render_template_string(NEW_LISTENER_TEMPLATE)

@app.route('/listeners/<int:listener_id>/book', methods=['POST'])
@login_required
def book_listener(listener_id):
    listener = Listener.query.get_or_404(listener_id)
    if current_user.id == listener.user_id:
        flash('You cannot book your own session.')
        return redirect(url_for('listener_detail', listener_id=listener_id))
    if current_user.credits < listener.credits_per_session:
        flash('Insufficient credits.')
        return redirect(url_for('listener_detail', listener_id=listener_id))
    # Create booking and transfer credits
    booking = Booking(
        listener_id=listener.id,
        seeker_id=current_user.id,
        status='pending'
    )
    current_user.credits -= listener.credits_per_session
    listener.user.credits += listener.credits_per_session
    db.session.add(booking)
    db.session.commit()
    flash('Session booked! Credits transferred.')
    return redirect(url_for('listener_detail', listener_id=listener_id))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            flash('Logged in successfully.')
            return redirect(url_for('index'))
        flash('Invalid username or password.')
    return render_template_string(LOGIN_TEMPLATE)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        if User.query.filter_by(username=username).first():
            flash('Username already exists.')
            return redirect(url_for('register'))
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            credits=10
        )
        db.session.add(user)
        db.session.commit()
        flash('Registered successfully. Please login.')
        return redirect(url_for('login'))
    return render_template_string(REGISTER_TEMPLATE)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out.')
    return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    my_listeners = Listener.query.filter_by(user_id=current_user.id).all()
    my_bookings = Booking.query.filter_by(seeker_id=current_user.id).all()
    return render_template_string(DASHBOARD_TEMPLATE, my_listeners=my_listeners, my_bookings=my_bookings)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
# adjust
# recheck this
