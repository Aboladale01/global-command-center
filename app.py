import os
import random
import sqlite3
import re
from contextlib import contextmanager
from functools import wraps
from flask import Flask, request, jsonify, session
from pypdf import PdfReader
from google import genai
from google.genai import types

from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, jsonify
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database.db")

app = Flask(__name__)

# --- AI CLIENT SETUP ---
api_key = os.environ.get("GEMINI_API_KEY")
client = genai.Client(api_key=api_key) if api_key else genai.Client()
MODEL = "gemini-2.5-flash"

# --- SECURITY CONFIG & APP DEFAULTS ---
SECRET_KEY = os.environ.get("SECRET_KEY", "Atolagbe_2027")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "Boss12345")

app.secret_key = SECRET_KEY
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "atolagbeking")
ADMIN_PASSWORD_HASH = generate_password_hash(ADMIN_PASSWORD)

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("FLASK_ENV") != "development",
    MAX_CONTENT_LENGTH=1 * 1024 * 1024,  # 1 MB request limit
)

csrf = CSRFProtect(app)
limiter = Limiter(get_remote_address, app=app, default_limits=["200 per hour"])

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# --- AI PERSONAS ---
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

# --- TOPICS & FAST QUIZ GENERATION ---
TOPICS = {
    "anchor":   {"title": "The Anchor Protocol", "pdf": "ebooks/anchor_protocol.pdf"},
    "grid":     {"title": "Resilient and Grid", "pdf": "ebooks/resilient_grid.pdf"},
    "grit":     {"title": "Grit and Resilient", "pdf": "ebooks/grit_resilient.pdf"},
    "mindful":  {"title": "Mindful Meditation", "pdf": "ebooks/mindful.pdf"},
    "speaking": {"title": "Public Speaking", "pdf": "ebooks/public_speaking.pdf"},
    "manifest": {"title": "Manifestation", "pdf": "ebooks/manifestation.pdf"},
    "wealth":   {"title": "Wealth Blueprint", "pdf": "ebooks/wealth_blueprint.pdf"},
}

BOOK_CACHE = {}


def get_fast_excerpt(topic_key: str, max_pages: int = 4, max_chars: int = 6000) -> str:
    topic = TOPICS[topic_key]

    if topic_key not in BOOK_CACHE:
        try:
            BOOK_CACHE[topic_key] = PdfReader(topic["pdf"])
        except Exception as e:
            app.logger.error("PDF load error for %s: %s", topic_key, e)
            return ""

    reader = BOOK_CACHE[topic_key]
    total_pages = len(reader.pages)
    if total_pages == 0:
        return ""

    start_page = random.randint(0, max(0, total_pages - 1))
    end_page = min(total_pages, start_page + max_pages)

    chunks = []
    for idx in range(start_page, end_page):
        text = reader.pages[idx].extract_text() or ""
        if text.strip():
            chunks.append(text)
        if sum(len(c) for c in chunks) >= max_chars:
            break

    return "\n".join(chunks)[:max_chars]


@app.route("/api/generate-quiz", methods=["POST"])
def generate_quiz():
    try:
        data = request.get_json() or {}
        key = data.get("topic")
        seen = data.get("seen", [])

        try:
            count = max(1, min(10, int(data.get("count", 3))))
        except (TypeError, ValueError):
            count = 3

        if key not in TOPICS:
            return jsonify({"error": "Invalid topic selected."}), 400

        excerpt = get_fast_excerpt(key)
        if not excerpt:
            return jsonify({"error": "Could not read content from this ebook."}), 500

        prompt = f"""You are a mentor quizzing a student on "{TOPICS[key]['title']}".
Using ONLY this book excerpt, write {count} multiple-choice questions.
Avoid repeating these questions: {seen}
Return ONLY a valid JSON array of objects with keys:
"question", "options" (array of 4 strings), "answer_index" (integer 0-3), and "explanation".

EXCERPT:
{excerpt}"""

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.7,
                response_mime_type="application/json",
            ),
        )

        return response.text, 200, {"Content-Type": "application/json"}

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": "Failed to generate quiz.", "details": str(e)}), 500

# --- DATABASE HELPERS ---
@contextmanager
def get_db():
    """Always commits on success, rolls back on error, and always closes."""
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE TABLE IF NOT EXISTS student_rewards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            akv_tokens INTEGER DEFAULT 0,
            quizzes_passed INTEGER DEFAULT 0,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE TABLE IF NOT EXISTS quiz_awards (
            email TEXT NOT NULL,
            quiz_id TEXT NOT NULL,
            awarded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (email, quiz_id))''')
        c.execute('''CREATE TABLE IF NOT EXISTS partnerships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT, email TEXT, company TEXT,
            proposal_type TEXT, message TEXT)''')


init_db()


# --- AUTH DECORATORS ---
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            flash("Unauthorized access restricted to Master Admin.", "danger")
            return redirect(url_for("ceo_login"))
        return view(*args, **kwargs)
    return wrapped


# --- PUBLIC ROUTES ---
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/signup", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def signup():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("All fields are required.", "danger")
            return redirect(url_for("signup"))

        hashed_pw = generate_password_hash(password)
        try:
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO users (username, email, password) VALUES (?, ?, ?)",
                    (username, email, hashed_pw),
                )
                conn.commit()
            flash("Account created successfully! You can now log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Username or email already exists. Please log in!", "warning")
            return redirect(url_for("login"))
        except Exception as e:
            app.logger.error("Signup error: %s", e)
            flash("An error occurred during registration.", "danger")

    return render_template("auth.html", mode="signup")

@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if request.method == "POST":
        identifier = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        user_row = None
        try:
            with get_db() as conn:
                user_row = conn.execute(
                    "SELECT username, email, password FROM users WHERE username = ? OR email = ?",
                    (identifier, identifier),
                ).fetchone()
        except Exception as e:
            app.logger.error("Login query error: %s", e)

        if user_row and check_password_hash(user_row[2], password):
            session.clear()
            session["user"] = user_row[0]
            session["email"] = user_row[1]
            session["is_admin"] = False
            flash("Welcome back to your portal!", "success")
            return redirect(url_for("dashboard"))

        flash("Invalid credentials or account not found. Please sign up first!", "danger")
        return redirect(url_for("login"))

    return render_template("auth.html", mode="login")

@app.route("/ceo-login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def ceo_login():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        username_ok = hmac.compare_digest(username, ADMIN_USERNAME.lower())
        password_ok = check_password_hash(ADMIN_PASSWORD_HASH, password)
        if username_ok and password_ok:
            session.clear()
            session["user"] = "master_ceo"
            session["is_admin"] = True
            flash("Master Admin access granted, Boss!", "success")
            return redirect(url_for("ceo_leads"))
        flash("Unauthorized access attempt.", "danger")
        return redirect(url_for("ceo_login"))

    return render_template("ceo_login.html")

@app.route("/partnership", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def partnership_view():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()[:120]
        email = request.form.get("email", "").strip()[:120]
        company = request.form.get("company", "").strip()[:120]
        proposal_type = request.form.get("proposal_type", "").strip()[:60]
        message = request.form.get("message", "").strip()[:3000]

        if not full_name or not EMAIL_RE.match(email) or not message:
            flash("Please fill in your name, a valid email, and a message.", "danger")
            return redirect(url_for("partnership_view"))

        try:
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO partnerships (full_name, email, company, proposal_type, message) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (full_name, email, company, proposal_type, message),
                )
        except Exception as e:
            app.logger.error("Partnership submission error: %s", e)
            flash("We couldn't save your proposal. Please try again.", "danger")
            return redirect(url_for("partnership_view"))

        return render_template("partnership_success.html", name=full_name)

    return render_template("partnership.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/terms")
def terms():
    return render_template("terms.html")


# --- PROTECTED STUDENT ROUTES ---

@app.route("/dashboard")
@login_required
def dashboard():
    user_email = session.get("email")
    akv_balance = 0
    try:
        with get_db() as conn:
            row = conn.execute("SELECT akv_tokens FROM student_rewards WHERE email = ?", (user_email,)).fetchone()
            if row:
                akv_balance = row[0]
    except Exception as e:
        app.logger.error("Dashboard balance fetch error: %s", e)

    return render_template("dashboard.html", user_name=session.get("user", "Boss"), akv_balance=akv_balance)

@app.route("/reader")
@login_required
def reader():
    sample_title = "Atolagbe Academy: Digital Wealth Blueprint"
    sample_content = "Welcome to the core reading room..."
    total_ecosystem_tokens = 0
    try:
        with get_db() as conn:
            result = conn.execute("SELECT SUM(akv_tokens) FROM student_rewards").fetchone()
            total_ecosystem_tokens = result[0] if result and result[0] else 0
    except Exception as e:
        app.logger.error("Reader token total error: %s", e)

    return render_template("reader_view.html", title=sample_title,
                           content=sample_content, tokens=total_ecosystem_tokens)

# --- TOPICS & BOOKS CONFIGURATION ---
TOPICS = {
    "anchor":   {"title": "The Anchor Protocol", "pdf": "ebooks/anchor_protocol.pdf"},
    "grid":     {"title": "Resilient and Grid", "pdf": "ebooks/resilient_grid.pdf"},
    "grit":     {"title": "Grit and Resilient", "pdf": "ebooks/grit_resilient.pdf"},
    "mindful":  {"title": "Mindful Meditation", "pdf": "ebooks/mindful.pdf"},
    "speaking": {"title": "Public Speaking", "pdf": "ebooks/public_speaking.pdf"},
    "manifest": {"title": "Manifestation", "pdf": "ebooks/manifestation.pdf"},
    "wealth":   {"title": "Wealth Blueprint", "pdf": "ebooks/wealth_blueprint.pdf"},
}

# Helper to load books safely (with fallback if a PDF file is missing)
def load_book(path):
    try:
        reader = PdfReader(path)
        return "\n".join(p.extract_text() or "" for p in reader.pages)
    except Exception as e:
        return f"Content unavailable for this topic."

# Load all books into memory upon startup
BOOKS = {k: load_book(v["pdf"]) for k, v in TOPICS.items()}

def random_excerpt(text, size=6000):
    if not text or len(text) <= size:
        return text
    start = random.randint(0, max(0, len(text) - size))
    return text[start:start + size]

# --- QUIZ GENERATION ROUTE ---
@app.route("/api/generate-quiz", methods=["POST"])
def generate_quiz():
    data = request.get_json() or {}
    key = data.get("topic")
    count = data.get("count", 3)
    seen = data.get("seen", [])

    if key not in TOPICS:
        return jsonify({"error": "Invalid topic selected."}), 400

    book_text = BOOKS.get(key, "")
    excerpt = random_excerpt(book_text)

    prompt = f"""You are a mentor quizzing a student on "{TOPICS[key]['title']}".
Using ONLY this book excerpt, write {count} multiple-choice questions.
Don't repeat: {seen}
Return ONLY a valid JSON array of objects with keys: "question", "options" (an array of 4 choices), "answer_index" (0-3), and "explanation".

EXCERPT:
{excerpt}"""

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.7,
                response_mime_type="application/json"
            ),
        )
        return response.text, 200, {'Content-Type': 'application/json'}
    except Exception as e:
        app.logger.error("Quiz generation error: %s", str(e))
        return jsonify({"error": "Failed to generate quiz at this time."}), 500

import traceback

@app.route("/ai-mentor/quiz", methods=["POST"])
def generate_quiz():
    try:
        # ... your existing code here ...
        return jsonify(quiz)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@login_required
@limiter.limit("20 per hour", methods=["POST"])
def ai_mentor():
    response_text = ""
    selected_persona = request.form.get("persona", "general")
    if selected_persona not in PERSONAS:
        selected_persona = "general"
    user_prompt = request.form.get("prompt", "").strip()[:4000]

    if request.method == "POST" and user_prompt:
        try:
            # Using the core standard stable model name
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=PERSONAS[selected_persona],
                    temperature=0.7,
                ),
            )
            response_text = response.text or "The AI Mentor had no answer this time. Please rephrase."
        except Exception as e:
            # This will print the exact reason to your Render logs so we can see it if it happens again
            app.logger.error("Gemini API Error: %s", str(e))
            response_text = f"AI Mentor is temporarily resting. (Error details logged)"

    return render_template("ai_mentor.html", personas=PERSONAS, selected=selected_persona,
                           response=response_text, prompt=user_prompt)

@app.route("/quiz")
@login_required
def quiz_view():
    return render_template("quiz.html")


QUIZ_ID = "quiz-1"
QUIZ_TOTAL_QUESTIONS = 4
PASS_PERCENT = 75
REWARD_TOKENS = 100


@app.route("/submit-quiz", methods=["POST"])
@login_required
def submit_quiz():
    user_email = session.get("email")
    if not user_email:
        flash("Please log in to submit your quiz.", "warning")
        return redirect(url_for("login"))

    try:
        correct_answers = int(request.form.get("score", 0))
    except (ValueError, TypeError):
        correct_answers = 0

    score_percentage = (correct_answers / QUIZ_TOTAL_QUESTIONS) * 100
    earned_tokens = 0
    passed = False

    try:
        with get_db() as conn:
            if score_percentage >= PASS_PERCENT:
                passed = True
                earned_tokens = REWARD_TOKENS

                already_awarded = conn.execute(
                    "SELECT 1 FROM quiz_awards WHERE email = ? AND quiz_id = ?",
                    (user_email, QUIZ_ID)
                ).fetchone()

                if not already_awarded:
                    conn.execute(
                        "INSERT INTO quiz_awards (email, quiz_id) VALUES (?, ?)",
                        (user_email, QUIZ_ID)
                    )
                    
                    row = conn.execute(
                        "SELECT akv_tokens, quizzes_passed FROM student_rewards WHERE email = ?", 
                        (user_email,)
                    ).fetchone()

                    if row:
                        conn.execute(
                            "UPDATE student_rewards SET akv_tokens = akv_tokens + ?, quizzes_passed = quizzes_passed + 1, last_updated = CURRENT_TIMESTAMP WHERE email = ?", 
                            (earned_tokens, user_email)
                        )
                    else:
                        conn.execute(
                            "INSERT INTO student_rewards (email, akv_tokens, quizzes_passed) VALUES (?, ?, 1)", 
                            (user_email, earned_tokens)
                        )
                else:
                    flash("You have already earned your reward for this quiz!", "info")
    except Exception as e:
        app.logger.error("Quiz submission database error: %s", e)
        flash("An error occurred while saving your reward. Please try again.", "danger")

    return render_template("quiz_result.html", percentage=score_percentage, passed=passed, tokens=earned_tokens)


@app.route("/sandbox")
@login_required
def sandbox():
    return render_template("sandbox.html")


@app.route("/support", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def support():
    if request.method == "POST":
        email = request.form.get("email", "").strip()[:120]
        category = request.form.get("category", "").strip()[:60]
        message = request.form.get("message", "").strip()[:2000]
        
        if not EMAIL_RE.match(email) or not message:
            flash("Please enter a valid email and a description of your issue.", "danger")
            return redirect(url_for("support"))
            
        flash("Support ticket submitted successfully! Our team is on it.", "success")
        return redirect(url_for("support"))
    return render_template("support.html")


# --- DOWNLOAD & LEAD ROUTES ---

@app.route("/download-ebook-1")
def download_ebook_1():
    return "Downloading Ebook 1..."


@app.route("/download-ebook-2")
def download_ebook_2():
    return "Downloading Ebook 2..."


@app.route("/download-ebook-3")
def download_ebook_3():
    return "Downloading Ebook 3..."


@app.route("/download-ebook-4")
def download_ebook_4():
    return "Downloading Ebook 4..."


@app.route("/download-ebook-5")
def download_ebook_5():
    return "Downloading Ebook 5..."


@app.route("/download-ebook-6")
def download_ebook_6():
    return "Downloading Ebook 6..."


@app.route("/send-download", methods=["POST"])
@limiter.limit("10 per hour", methods=["POST"])
def send_download():
    user_email = request.form.get("user_email", "").strip()[:120]
    if user_email and EMAIL_RE.match(user_email):
        try:
            with get_db() as conn:
                conn.execute("INSERT INTO leads (email) VALUES (?)", (user_email,))
            flash("Email registered successfully for download!", "success")
        except Exception as e:
            app.logger.error("Lead insertion error: %s", e)
    else:
        flash("Please provide a valid email address.", "danger")
    return redirect(url_for("index"))


# --- CEO & ADMIN COMMAND ROUTES (Strictly Protected) ---

@app.route("/ceo-leads")
@admin_required
def ceo_leads():
    leads = []
    try:
        with get_db() as conn:
            leads = conn.execute("SELECT email, timestamp FROM leads ORDER BY timestamp DESC").fetchall()
    except Exception as e:
        app.logger.error("Error fetching leads: %s", e)

    return render_template("ceo_leads.html", leads=leads)


@app.route("/admin")
@admin_required
def admin():
    subs = []
    try:
        with get_db() as conn:
            rows = conn.execute("SELECT email FROM leads").fetchall()
            subs = [{"email": row[0]} for row in rows]
    except Exception as e:
        app.logger.error("Admin fetch leads error: %s", e)
        subs = [{"email": "student1@atolagbe.com"}]

    chats = [{"user_msg": "How do I earn tokens?", "bot_msg": "Complete chapters and pass quizzes!"}]
    links = [{"link_name": "Core Ebook Vault", "clicks": 42}]

    return render_template("admin.html", subs=subs, chats=chats, links=links)


# --- AUTH TERMINATION ---

@app.route("/logout", methods=["GET", "POST"])
def logout():
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=False)