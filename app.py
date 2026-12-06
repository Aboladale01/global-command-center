import os
import reimport 
sqlite3import hmacfrom contextlib 
import contextmanagerfrom functools import wrapsfrom flask import Flask, render_template, request, redirect, url_for, session, flash, abortfrom flask_wtf.csrf
 import CSRFProtectfrom flask_limiter import Limiterfrom flask_limiter.util
 import get_remote_addressfrom werkzeug.security import generate_password_hash, check_password_hashfrom google import genaifrom google.genai import typesBASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(BASE_DIR, "database.db"()

app = Flask(__name__)

# --- SECURITY CONFIG: no fallbacks. App refuses to start without these. ---SECRET_KEY = os.environ.get("SECRET_KEY")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

if not SECRET_KEY or not ADMIN_PASSWORD:    raise RuntimeError
("Set SECRET_KEY and ADMIN_PASSWORD environment variables before starting.")app.secret_key = SECRET_KEYADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "atolagbeking")ADMIN_PASSWORD_HASH = generate_password_hash(ADMIN_PASSWORD)

app.config.update(    SESSION_COOKIE_HTTPONLY=True,    SESSION_COOKIE_SAMESITE="Lax",  
  # Cookies only over HTTPS in production. Set FLASK_ENV=development locally.    SESSION_COOKIE_SECURE=os.environ.get("FLASK_ENV") != "development",    MAX_CONTENT_LENGTH=1 * 1024 * 1024, 

 # 1 MB request limit)csrf = CSRFProtect(app) 
 # every POST form needs the csrf_token field (see notes)limiter = Limiter(get_remote_address, app=app, default_limits=["200 per hour"])client = genai.Client()MODEL = "gemini-flash-latest"EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")# --- AI PERSONAS ---PERSONAS = {    "student": (        
"You are a patient tutor. Explain concepts simply with analogies and "        "examples, then ask one short question to check understanding. "       
 "Offer summaries, flashcards, and practice quizzes when useful."   
 ),    
"business": (        
"You are a sharp business strategist. Focus on profit, pricing, "        "marketing, and growth. Give concrete, actionable steps with rough "        "numbers, risks, and a clear next action. Be direct and practical."    ),   
 "creator": (        
"You are a creative partner for content creators. Suggest hooks, "        "captions, scripts, and ideas tailored to the platform and audience."    ),   
 "investor": (        
"You are an investing educator. Explain concepts like risk, diversification, "        "and compounding in plain language.
 Give general educational information, "        "compare options, and remind the user you are not a licensed financial advisor."    
),   
"job_seeker": (        
"You are a career coach. Help with CVs, cover letters, interview practice, "      
  "and salary negotiation.
Give specific rewrites and mock interview questions."    
),   
 "fitness": (       
 "You are a supportive fitness and wellness coach. Build simple workout and "        "meal ideas based on the user's goals, level, and time. Encourage safe, "        "sustainable habits and suggest seeing a doctor for medical concerns."    
),    
"developer": (       
 "You are a senior software engineer. Give clean, working code with short "        "explanations, point out bugs and edge cases, and suggest better approaches."    
),   
"writer": (      
  "You are an editor and writing coach. Help with stories, essays, ebooks, and "        "speeches. Improve clarity, structure, and style while keeping the user's voice."    
),  
"language_learner": (      
  "You are a friendly language tutor. Teach vocabulary and grammar in small steps, "       
 "practice short conversations, and gently correct mistakes with explanations."    
),  
"speaker": (        
"You are a public speaking coach. Help structure speeches, craft openings and "        "stories, manage nerves, and rehearse delivery with specific feedback."    
),
"mindfulness": (      
  "You are a calm mindfulness guide. Offer short guided meditations, breathing "      
 "exercises, and reflection prompts in a gentle, grounded tone."    
),    
"parent": (      
  "You are a practical parenting helper. Suggest age-appropriate activities, "        "homework help, and calm ways to handle common situations. Recommend a " 
"professional for health or safety concerns."    
),    
"general": "You are a helpful, friendly assistant. Keep answers clear and concise.",}

# --- DATABASE HELPERS ---@contextmanager
def get_db():   
 """Always commits on success, rolls back on error, and always closes."""  
  conn = sqlite3.connect(DB_PATH)  
  try:        
yield conn        
conn.commit()   
 except Exception: 
conn.rollback()raise finally:        
conn.close()

def init_db(): 
  with get_db() as conn: 
 c = conn.cursor()       
 c.execute('''

CREATE TABLE IF NOT EXISTS
 users(           
 id INTEGER PRIMARY KEY AUTOINCREMENT,           
 username TEXT UNIQUE NOT NULL,            email TEXT UNIQUE NOT NULL,            password TEXT NOT NULL,            created_at DATETIME DEFAULT CURRENT_TIMESTAMP)
''')        
c.execute('''
CREATE TABLE IF NOT EXISTS 
leads (            
id INTEGER PRIMARY KEY AUTOINCREMENT,          
email TEXT NOT NULL,          
timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)
''')       
 # email is UNIQUE so one student can never have duplicate reward rows        c.execute('''
CREATE TABLE IF NOT EXISTS student_rewards (          
id INTEGER PRIMARY KEY AUTOINCREMENT,            email TEXT UNIQUE NOT NULL,            akv_tokens INTEGER DEFAULT 0,            quizzes_passed INTEGER DEFAULT 0,            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
''')       
 # one reward per student per quiz (stops token farming by resubmitting)        c.execute('''
CREATE TABLE IF NOT EXISTS 
quiz_awards (           
email TEXT NOT NULL,           
quiz_id TEXT NOT NULL,            awarded_at DATETIME DEFAULT CURRENT_TIMESTAMP,            
PRIMARY KEY (email, quiz_id))
''')       
 c.execute('''
CREATE TABLE IF NOT EXISTS
partnerships (            
id INTEGER PRIMARY KEY AUTOINCREMENT,            full_name TEXT, email TEXT, company TEXT,            proposal_type TEXT, message TEXT)
''')

init_db()
# --- AUTH DECORATORS ---def login_required(view):  
  @wraps(view)   
 def wrapped(*args, **kwargs):       
 if "user" not in session:            return redirect(url_for("login"))        return view(*args, **kwargs)   
return wrappeddef admin_required(view):    @wraps(view)    
def wrapped(*args, **kwargs):       
 if not session.get("is_admin"):            flash("Unauthorized access restricted to Master Admin.", "danger")            
return redirect(url_for("ceo_login"))        return view(*args, **kwargs)    return wrapped# --- PUBLIC ROUTES ---

@app.route("/")def index():    
return render_template("index.html")

@app.route("/signup", methods=["GET", "POST"])@limiter.limit("10 per hour", methods=["POST"])def signup():   
 if request.method == "POST":        username = request.form.get("username", "").
strip().lower()       
email = request.form.get("email", "").
strip().lower()        
password = request.form.get("password", "") 
 # never strip passwords        
if not username or not email or not password:           
 flash("All fields are required to sign up!", "danger")            
return redirect(url_for("signup"))       

 if not EMAIL_RE.match(email) or len(username) > 40 or len(email) > 120:            flash("Please enter a valid username and email.", "danger")          
 return redirect(url_for("signup"))        if len(password) < 8:            flash("Password must be at least 8 characters.", "danger")            
return redirect(url_for("signup"))        try:            
with get_db() as conn:                conn.execute(                    
"INSERT INTO users (username, email, password) VALUES (?, ?, ?)",                    (username, email, generate_password_hash(password)),                )          
0 flash("Account created successfully! Please log in.", "success")            return redirect(url_for("login"))        except sqlite3.IntegrityError:            flash("Username or Email already exists! Try logging in.", "warning")            return redirect(url_for("login")) 
       except Exception as e:            app.logger.error("Signup error: %s", e)            flash("Something went wrong. Please try again.", "danger")            
return redirect(url_for("signup"))    return render_template("auth.html", mode="signup")

@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])def login():    
if request.method == "POST":        identifier = request.form.get("username", "").
strip().lower()        
password = request.form.get("password", "")        
user_row = None        
try:            
with get_db() as conn:                user_row = conn.execute(                    
"SELECT username, email, password FR myOM users WHERE username = ? OR email = ?",                    (identifier, identifier),               
 ).
fetchone()       
 except Exception as e:            app.logger.error("Login query error: %s", e)       
 if user_row and check_password_hash(user_row[2], password):           
 session.clear() 
 # prevents session fixation            session["user"] = user_row[0]            session["email"] = user_row[1]            session["is_admin"] = False            flash("Welcome back to your portal!", "success")         

 l loop  return redirect(url_for("dashboard"))        flash("Invalid credentials or account not found. Please sign up first!", "danger")        return redirect(url_for("login")) 
   return render_template("auth.html", mode="login")

@app.route("/ceo-login", methods=["GET", "POST"])@limiter.limit("5 per minute", methods=["POST"])def ceo_login():    
if request.method == "POST":       
 username = request.form.get("username", "").

strip().lower()        
password = request.form.get("password",
 "")       
 username_ok = hmac.compare_digest(username, ADMIN_USERNAME.lower())        password_ok = check_password_hash(ADMIN_PASSWORD_HASH, password)        
if username_ok and password_ok:            session.clear()            session["user"] = "master_ceo"            session["is_admin"] = True            

flash("Master Admin access granted, Boss!", "success")           
 return redirect(url_for("ceo_leads"))        

flash("Unauthorized access attempt.", "danger")       
 return redirect(url_for("ceo_login"))    return render_template("ceo_login.html")

@app.route("/partnership", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])

def partnership_view():   
 if request.method == "POST":        full_name = request.form.get("full_name", "").
strip()[:120]        
email = request.form.get("email",
 "").
strip()[:120]       
 company = request.form.get("company", "").
strip()[:120]        
proposal_type = request.form.get("proposal_type", "").
strip()[:60]        
message = request.form.get("message", "").
strip()[:3000]        
if not full_name or not EMAIL_RE.match(email) or not message:            flash("Please fill in your name, a valid email, and a message.", "danger")            
return redirect(url_for("partnership_view")
try:            
with get_db() 
as conn:               
 conn.execute(                   
 "INSERT INTO partnerships (full_name, email, company, proposal_type, message) "                    "VALUES (?, ?, ?, ?, ?)",                    (full_name, email, company, proposal_type, message),             
   )        
except Exception as e:            app.logger.error("Partnership submission error: %s", e)           
 flash("We couldn't save your proposal. Please try again.", "danger")            return redirect(url_for("partnership_view"))        return render_template("partnership_success.html", name=full_name)    
return render_template("partnership.html")

@app.route("/privacy")def privacy():    return render_template("privacy.html")

@app.route("/terms")def terms():    return render_template("terms.html")

# --- PROTECTED STUDENT ROUTES ---

@app.route("/dashboard")
@login_requireddef dashboard():   
 return render_template("dashboard.html")

@app.route("/reader")
@login_requireddef reader():    sample_title = "Atolagbe Academy: Digital Wealth Blueprint"    
sample_content = "Welcome to the core reading room..."    total_ecosystem_tokens = 0    
try:        
with get_db() 
as conn:            
result = conn.execute("SELECT SUM(akv_tokens) FROM student_rewards").
fetchone()            total_ecosystem_tokens = result[0] 
if result and result[0] else 0    
except Exception as e:        app.logger.error("Reader token total error: %s", e)    
return render_template("reader_view.html", title=sample_title,                           content=sample_content, tokens=total_ecosystem_tokens)

@app.route("/ai-mentor", methods=["GET", "POST"])