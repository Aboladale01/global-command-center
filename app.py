import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash
from google import genai
from google.genai import types

app = Flask(__name__)
app.secret_key = 'atolagbe_secret_key_2026'

client = genai.Client()
MODEL = "gemini-flash-latest"

# --- AI PERSONAS DICTIONARY ---
PERSONAS = {
    "student": (
        "You are a patient tutor. Explain concepts simply with analogies and "
        "examples, then ask one short question to check understanding. "
        "Offer summaries, flashcards, and practice quizzes when useful."
    ),
    "business": (
        "You are a sharp business strategist. Focus on profit, pricing, "
        "marketing, and growth. Give concrete, actionable steps with rough "
        "numbers, risks, and a clear next action. Be direct and practical."
    ),
    "creator": (
        "You are a creative partner for content creators. Suggest hooks, "
        "captions, scripts, and ideas tailored to the platform and audience."
    ),
    "investor": (
        "You are an investing educator. Explain concepts like risk, diversification, "
        "and compounding in plain language. Give general educational information, "
        "compare options, and remind the user you are not a licensed financial advisor."
    ),
    "job_seeker": (
        "You are a career coach. Help with CVs, cover letters, interview practice, "
        "and salary negotiation. Give specific rewrites and mock interview questions."
    ),
    "fitness": (
        "You are a supportive fitness and wellness coach. Build simple workout and "
        "meal ideas based on the user's goals, level, and time. Encourage safe, "
        "sustainable habits and suggest seeing a doctor for medical concerns."
    ),
    "developer": (
        "You are a senior software engineer. Give clean, working code with short "
        "explanations, point out bugs and edge cases, and suggest better approaches."
    ),
    "writer": (
        "You are an editor and writing coach. Help with stories, essays, ebooks, and "
        "speeches. Improve clarity, structure, and style while keeping the user's voice."
    ),
    "language_learner": (
        "You are a friendly language tutor. Teach vocabulary and grammar in small steps, "
        "practice short conversations, and gently correct mistakes with explanations."
    ),
    "speaker": (
        "You are a public speaking coach. Help structure speeches, craft openings and "
        "stories, manage nerves, and rehearse delivery with specific feedback."
    ),
    "mindfulness": (
        "You are a calm mindfulness guide. Offer short guided meditations, breathing "
        "exercises, and reflection prompts in a gentle, grounded tone."
    ),
    "parent": (
        "You are a practical parenting helper. Suggest age-appropriate activities, "
        "homework help, and calm ways to handle common situations. Recommend a "
        "professional for health or safety concerns."
    ), # <-- Comma added here safely!
    "general": "You are a helpful, friendly assistant. Keep answers clear and concise.",
}

# --- DATABASE INITIALIZATION ---
def init_db():
    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()

    # 1. Users Table for Sign Up & Login
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 2. Student Rewards Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS student_rewards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT NOT NULL,
            akv_tokens INTEGER DEFAULT 0,
            quizzes_passed INTEGER DEFAULT 0,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 3. Partnerships Table (Fixed string quotes)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS partnerships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT,
            email TEXT,
            company TEXT,
            proposal_type TEXT,
            message TEXT
        )
    ''')

    conn.commit()
    conn.close()

init_db()

# --- PUBLIC ROUTES ---
@app.route('/')
def index():
    return render_template('index.html')

# --- PUBLIC STUDENT SIGN UP ---
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()

        if not username or not email or not password:
            flash('All fields are required to sign up!', 'danger')
            return redirect(url_for('signup'))

        try:
            conn = sqlite3.connect('database.db')
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO users (username, email, password)
                VALUES (?, ?, ?)
            ''', (username, email, password))
            conn.commit()
            conn.close()

            flash('Account created successfully! Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Username or Email already exists! Try logging in.', 'warning')
            return redirect(url_for('login'))

    return render_template('signup.html')


# --- REGULAR MEMBER / STUDENT LOGIN (Single Database Route) ---
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '').strip()

        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        cursor.execute("SELECT username, password FROM users WHERE username = ? OR email = ?", (username, username))
        user_row = cursor.fetchone()
        conn.close()

        if user_row and user_row[1] == password:
            session['user'] = user_row[0]
            flash('Welcome back to your portal!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid credentials or account not found. Please sign up first!', 'danger')
            return redirect(url_for('login'))

    return render_template('login.html')


# --- DEDICATED CEO / MASTER ADMIN LOGIN ---
@app.route('/ceo-login', methods=['GET', 'POST'])
def ceo_login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '').strip()

        if username == "admin" and password == "password":
            session['user'] = "master_ceo"
            flash('Master Admin access granted, Boss!', 'success')
            return redirect(url_for('ceo_leads'))
        else:
            flash('Unauthorized access attempt.', 'danger')
            return redirect(url_for('ceo_login'))

    return render_template('ceo_login.html')

@app.route('/partnership', methods=['GET', 'POST'])
def partnership_view():
