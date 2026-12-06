import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from google import genai
from google.genai import types

app = Flask(__name__)

# SECURITY: Use environment variable for secret key in production, fallback for local dev
app.secret_key = os.environ.get('SECRET_KEY', 'atolagbe_fallback_secret_key_2026')

# SECURITY: Secure admin password via environment variable (fallback provided for setup)
ADMIN_PASSWORD_HASH = generate_password_hash(os.environ.get('ADMIN_PASSWORD', 'Boss1234'))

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
    ),
    "general": "You are a helpful, friendly assistant. Keep answers clear and concise.",
}

# --- DATABASE INITIALIZATION (Safe Operations) ---
def init_db():
    try:
        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS student_rewards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                akv_tokens INTEGER DEFAULT 0,
                quizzes_passed INTEGER DEFAULT 0,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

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
    except Exception as e:
        print(f"Database initialization error: {e}")
    finally:
        conn.close()

init_db()

# --- PUBLIC ROUTES ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()

        if not username or not email or not password:
            flash('All fields are required to sign up!', 'danger')
            return redirect(url_for('signup'))

        # SECURITY: Hash password before saving to database
        hashed_password = generate_password_hash(password)

        try:
            conn = sqlite3.connect('database.db')
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO users (username, email, password)
                VALUES (?, ?, ?)
            ''', (username, email, hashed_password))
            conn.commit()
            conn.close()

            flash('Account created successfully! Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Username or Email already exists! Try logging in.', 'warning')
            return redirect(url_for('login'))

    return render_template('signup.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '').strip()

        try:
            conn = sqlite3.connect('database.db')
            cursor = conn.cursor()
            cursor.execute("SELECT username, password FROM users WHERE username = ? OR email = ?", (username, username))
            user_row = cursor.fetchone()
            conn.close()
        except Exception as e:
            print(f"Database query error: {e}")
            user_row = None

        # SECURITY: Use check_password_hash to securely verify plaintext against hash
        if user_row and check_password_hash(user_row[1], password):
            session['user'] = user_row[0]
            session['is_admin'] = False
            flash('Welcome back to your portal!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid credentials or account not found. Please sign up first!', 'danger')
            return redirect(url_for('login'))

    return render_template('login.html')

@app.route('/ceo-login', methods=['GET', 'POST'])
def ceo_login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '').strip()

        # SECURITY: Verify against environment-secured hash and proper username
        if username == "atolagbeking" and check_password_hash(ADMIN_PASSWORD_HASH, password):
            session['user'] = "master_ceo"
            session['is_admin'] = True  # Strict admin flag
            flash('Master Admin access granted, Boss!', 'success')
            return redirect(url_for('ceo_leads'))
        else:
            flash('Unauthorized access attempt.', 'danger')
            return redirect(url_for('ceo_login'))

    return render_template('ceo_login.html')

@app.route('/partnership', methods=['GET', 'POST'])
def partnership_view():
    if request.method == 'POST':
        full_name = request.form.get('full_name')
        email = request.form.get('email')
        company = request.form.get('company')
        proposal_type = request.form.get('proposal_type')
        message = request.form.get('message')

        try:
            conn = sqlite3.connect('database.db')
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO partnerships (full_name, email, company, proposal_type, message)
                VALUES (?, ?, ?, ?, ?)
            ''', (full_name, email, company, proposal_type, message))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Partnership submission error: {e}")

        return render_template('partnership_success.html', name=full_name)

    return render_template('partnership.html')

@app.route('/privacy')
def privacy():
    return render_template('privacy.html')

@app.route('/terms')
def terms():
    return render_template('terms.html')


# --- PROTECTED STUDENT & COMMAND CENTER ROUTES ---

@app.route('/dashboard')
def dashboard():
    if 'user' not in session:
        return redirect(url_for('login'))
    return render_template('dashboard.html')

@app.route('/reader')
def reader():
    if 'user' not in session:
        return redirect(url_for('login'))

    sample_title = "Atolagbe Academy: Digital Wealth Blueprint"
    sample_content = "Welcome to the core reading room..."

    total_ecosystem_tokens = 0
    try:
        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='student_rewards'")
        if cursor.fetchone():
            cursor.execute("SELECT SUM(akv_tokens) FROM student_rewards")
            result = cursor.fetchone()
            total_ecosystem_tokens = result[0] if result and result[0] else 0
        conn.close()
    except Exception as e:
        print("Database error:", e)

    return render_template('reader_view.html', title=sample_title, content=sample_content, tokens=total_ecosystem_tokens)

@app.route('/ai-mentor', methods=['GET', 'POST'])
def ai_mentor():
    if 'user' not in session:
        return redirect(url_for('login'))

    response_text = ""
    selected_persona = request.form.get('persona', 'general')
    user_prompt = request.form.get('prompt', '')

    if request.method == 'POST' and user_prompt:
        system_instruction = PERSONAS.get(selected_persona, PERSONAS['general'])
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0.7,
                )
            )
            response_text = response.text
        except Exception as e:
            response_text = f"Error communicating with AI Mentor: {str(e)}"

    return render_template('ai_mentor.html', personas=PERSONAS, selected=selected_persona, response=response_text, prompt=user_prompt)

@app.route('/quiz')
def quiz_view():
    if 'user' not in session:
        return redirect(url_for('login'))
    return render_template('quiz.html')

@app.route('/submit-quiz', methods=['POST'])
def submit_quiz():
    user_email = request.form.get('email', 'guest@academy.com')

    try:
        correct_answers = int(request.form.get('score', 0))
    except (ValueError, TypeError):
        correct_answers = 0

    total_questions = 4 
    score_percentage = (correct_answers / total_questions) * 100

    earned_tokens = 0
    passed = False

    try:
        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()

        if score_percentage >= 75:
            passed = True
            earned_tokens = 100

            cursor.execute("SELECT akv_tokens FROM student_rewards WHERE email = ?", (user_email,))
            row = cursor.fetchone()

            if row:
                cursor.execute("UPDATE student_rewards SET akv_tokens = akv_tokens + ?, quizzes_passed = quizzes_passed + 1 WHERE email = ?", (earned_tokens, user_email))
            else:
                cursor.execute("INSERT INTO student_rewards (email, akv_tokens, quizzes_passed) VALUES (?, ?, 1)", (user_email, earned_tokens))

            conn.commit()
        conn.close()
    except Exception as e:
        print(f"Quiz submission database error: {e}")

    return render_template('quiz_result.html', percentage=score_percentage, passed=passed, tokens=earned_tokens)

@app.route('/sandbox')
def sandbox():
    if 'user' not in session:
        return redirect(url_for('login'))
    return render_template('sandbox.html')

@app.route('/support', methods=['GET', 'POST'])
def support():
    if request.method == 'POST':
        flash('Support ticket submitted successfully! Our team is on it.', 'success')
        return redirect(url_for('support'))
    return render_template('support.html')


# --- DOWNLOAD & LEAD ROUTES ---

@app.route('/download-ebook-1')
def download_ebook_1():
    return "Downloading Ebook 1..."

@app.route('/download-ebook-2')
def download_ebook_2():
    return "Downloading Ebook 2..."

@app.route('/download-ebook-3')
def download_ebook_3():
    return "Downloading Ebook 3..."

@app.route('/download-ebook-4')
def download_ebook_4():
    return "Downloading Ebook 4..."

@app.route('/download-ebook-5')
def download_ebook_5():
    return "Downloading Ebook 5..."

@app.route('/download-ebook-6')
def download_ebook_6():
    return "Downloading Ebook 6..."

@app.route('/send-download', methods=['POST'])
def send_download():
    user_email = request.form.get('user_email')
    if user_email:
        try:
            conn = sqlite3.connect('database.db')
            cursor = conn.cursor()
            cursor.execute("INSERT INTO leads (email) VALUES (?)", (user_email,))
            conn.commit()
            conn.close()
            flash('Email registered successfully for download!', 'success')
        except Exception as e:
            print(f"Lead insertion error: {e}")
    return redirect(url_for('index'))


# --- CEO & ADMIN COMMAND ROUTES (Strictly Protected) ---

@app.route('/ceo-leads')
def ceo_leads():
    # SECURITY: Strict authorization check ensuring only the verified admin can access
    if 'user' not in session or not session.get('is_admin'):
        flash('Unauthorized access restricted to Master Admin.', 'danger')
        return redirect(url_for('ceo_login'))

    leads = []
    try:
        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        cursor.execute("SELECT email, timestamp FROM leads ORDER BY timestamp DESC")
        leads = cursor.fetchall()
        conn.close()
    except Exception as e:
        print("Error fetching leads:", e)

    return render_template('ceo_leads.html', leads=leads)

@app.route('/admin')
def admin():
    # SECURITY: Strict authorization check ensuring only the verified admin can access
    if 'user' not in session or not session.get('is_admin'):
        flash('Unauthorized access restricted to Master Admin.', 'danger')
        return redirect(url_for('ceo_login'))

    subs = []
    try:
        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        cursor.execute("SELECT email FROM leads")
        subs = [{'email': row[0]} for row in cursor.fetchall()]
        conn.close()
    except:
        subs = [{'email': 'student1@atolagbe.com'}]

    chats = [{'user_msg': 'How do I earn tokens?', 'bot_msg': 'Complete chapters and pass quizzes!'}]
    links = [{'link_name': 'Core Ebook Vault', 'clicks': 42}]

    return render_template('admin.html', subs=subs, chats=chats, links=links)


# --- AUTH TERMINATION ---

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('login'))

if __name__ == '__main__':
    # SECURITY: Debug mode turned off for production deployment
    app.run(debug=False)