import os
import time
import logging
import json
import secrets
from datetime import datetime
from typing import Optional
from hashlib import sha256
from flask import Flask, request, render_template, redirect, url_for, session, jsonify, send_from_directory, abort, Response
from werkzeug.middleware.proxy_fix import ProxyFix
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_compress import Compress
from sqlalchemy.orm import Session
from config import API_ID, API_HASH, VAULT_DIR, STATIC_DIR, TEMPLATES_DIR, USER_FILES, START_TIME, WEB_PORT, WEB_HOST
from models import SessionLocal, User, SessionConfig, TaskQueue, SystemLog, ActionLog, TelegramSession

def log_action(db: Session, user_id: int, action: str, details: Optional[str] = None):
    try:
        ip = request.remote_addr if request else "System"
        db.add(ActionLog(user_id=user_id, action=action, details=details, ip_address=ip))
        db.commit()
    except: pass
import asyncio
import threading
from telethon import TelegramClient, errors

# Установка политики цикла событий для Windows
if os.name == 'nt':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Глобальный цикл событий для Telethon
telethon_loop = asyncio.new_event_loop()

def run_telethon_loop(loop):
    asyncio.set_event_loop(loop)
    loop.run_forever()

threading.Thread(target=run_telethon_loop, args=(telethon_loop,), daemon=True).start()

def run_async(coro):
    return asyncio.run_coroutine_threadsafe(coro, telethon_loop).result()

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler("web_server.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("DragonWeb")

pending_auths = {}
failed_logins = {}

app = Flask(__name__, static_folder=STATIC_DIR, template_folder=TEMPLATES_DIR)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.secret_key = "DRAGON_TRAFFIC_SECRET_KEY_998"

Compress(app)
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["200 per day", "50 per hour"],
    storage_uri="memory://",
)

@app.after_request
def add_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval' cdn.tailwindcss.com cdn.jsdelivr.net cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' fonts.googleapis.com cdnjs.cloudflare.com; "
        "font-src 'self' fonts.gstatic.com cdnjs.cloudflare.com; "
        "img-src 'self' data:; "
        "connect-src 'self';"
    )
    return response  

os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)

def get_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]

def verify_csrf_token(token_to_verify):
    return token_to_verify == session.get("csrf_token")

@app.context_processor
def inject_csrf():
    return dict(csrf_token=get_csrf_token())

def get_db():
    return SessionLocal()

def get_current_user(db: Session):
    user_id = session.get("user_id")
    return db.query(User).filter(User.id == user_id).first() if user_id else None

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        db = get_db()
        try:
            user = get_current_user(db)
            if not user:
                if request.is_json:
                    return jsonify({"status": "error", "message": "Unauthorized"}), 401
                return redirect(url_for("login_page"))
            if user.is_banned:
                session.clear()
                if request.is_json:
                    return jsonify({"status": "error", "message": "Account banned"}), 403
                return redirect(url_for("login_page", error="banned"))
            return f(*args, **kwargs)
        finally:
            db.close()
    return decorated_function

def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        db = get_db()
        try:
            user = get_current_user(db)
            if not user or not user.is_admin:
                abort(403)
            return f(*args, **kwargs)
        finally:
            db.close()
    return decorated_function

@app.route("/login", methods=["GET"])
def login_page():
    return render_template("login.html", csrf_token=get_csrf_token())

@app.route("/login", methods=["POST"])
@limiter.limit("5 per minute")
def login_submit():
    db = get_db()
    try:
        username, password, csrf_token = request.form.get("username"), request.form.get("password"), request.form.get("csrf_token")
        if not verify_csrf_token(csrf_token):
            return redirect(url_for("login_page", error="csrf_error"))

        ip, now = request.remote_addr, time.time()
        if ip in failed_logins:
            data = failed_logins[ip]
            if data["blocked_until"] > now:
                return redirect(url_for("login_page", error="too_many_attempts", wait=int(data["blocked_until"] - now)))
            if data["count"] >= 5: failed_logins[ip]["count"] = 0

        pass_hash = sha256(password.encode()).hexdigest()
        user = db.query(User).filter(User.username == username).first()
        
        if user and user.password_hash == pass_hash:
            if user.is_banned:
                return redirect(url_for("login_page", error="banned"))
            if ip in failed_logins: del failed_logins[ip]
            session["user_id"] = user.id
            user.last_active = datetime.utcnow() 
            log_action(db, user.id, "LOGIN", f"User {username} logged in successfully")
            db.commit()
            return redirect(url_for("dashboard"))
        else:
            if ip not in failed_logins: failed_logins[ip] = {"count": 1, "blocked_until": 0}
            else:
                failed_logins[ip]["count"] += 1
                if failed_logins[ip]["count"] >= 5: failed_logins[ip]["blocked_until"] = now + 300
            return redirect(url_for("login_page", error="invalid_credentials"))
    finally:
        db.close()

@app.route("/register", methods=["POST"])
@admin_required
def register_submit():
    db = get_db()
    try:
        admin = get_current_user(db)
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        csrf_token = request.form.get("csrf_token")
        
        if not verify_csrf_token(csrf_token):
            return redirect(url_for("admin_panel", error="csrf"))
            
        if len(username) < 3 or len(password) < 6:
            return redirect(url_for("admin_panel", error="too_short"))
            
        if not all(c.isalnum() or c in '_-' for c in username):
            return redirect(url_for("admin_panel", error="invalid_chars"))
            
        if db.query(User).filter(User.username == username).first():
            return redirect(url_for("admin_panel", error="exists"))
        
        folder_name = f"u_{int(time.time())}_{''.join(x for x in username if x.isalnum())}"
        user_vault_path = os.path.join(VAULT_DIR, folder_name)
        os.makedirs(os.path.join(user_vault_path, "sessions"), exist_ok=True)
        
        for key in USER_FILES:
            with open(os.path.join(user_vault_path, USER_FILES[key]), "w", encoding="utf-8") as f: f.write("")
        
        new_user = User(username=username, password_hash=sha256(password.encode()).hexdigest(), folder_path=user_vault_path, is_admin=False)
        db.add(new_user)
        db.commit()
        log_action(db, admin.id, "CREATE_USER", f"Created user {username}")
        return redirect(url_for("admin_panel", success="created"))
    finally:
        db.close()

@app.route("/admin")
@admin_required
def admin_panel():
    db = get_db()
    try:
        return render_template("admin.html", users=db.query(User).all(), admin=get_current_user(db), csrf_token=get_csrf_token())
    finally:
        db.close()

@app.route("/admin/ban/<int:user_id>", methods=["POST"])
@admin_required
def ban_user(user_id):
    if not verify_csrf_token(request.form.get("csrf_token")): abort(403)
    db = get_db()
    try:
        admin = get_current_user(db)
        user = db.query(User).filter(User.id == user_id).first()
        if user and user.id != admin.id and not user.is_admin:
            user.is_banned = not user.is_banned
            db.commit()
            log_action(db, admin.id, "BAN_TOGGLE", f"{'Banned' if user.is_banned else 'Unbanned'} user {user.username}")
        return redirect(url_for("admin_panel"))
    finally:
        db.close()

@app.route("/admin/edit/<int:user_id>", methods=["POST"])
@admin_required
def edit_user(user_id):
    if not verify_csrf_token(request.form.get("csrf_token")): abort(403)
    db = get_db()
    try:
        admin = get_current_user(db)
        user = db.query(User).filter(User.id == user_id).first()
        if user:
            new_username = request.form.get("username", "").strip()
            new_password = request.form.get("password", "").strip()
            
            if new_username and new_username != user.username:
                if len(new_username) < 3:
                    return redirect(url_for("admin_panel", error="username_too_short"))
                if not all(c.isalnum() or c in '_-' for c in new_username):
                    return redirect(url_for("admin_panel", error="username_invalid_chars"))
                if not db.query(User).filter(User.username == new_username).first():
                    user.username = new_username
            
            if new_password:
                if len(new_password) < 6:
                    return redirect(url_for("admin_panel", error="password_too_short"))
                user.password_hash = sha256(new_password.encode()).hexdigest()
            
            db.commit()
            log_action(db, admin.id, "EDIT_USER", f"Modified user {user.username}")
        return redirect(url_for("admin_panel", success="updated"))
    finally:
        db.close()

@app.route("/admin/delete/<int:user_id>", methods=["POST"])
@admin_required
def delete_user(user_id):
    if not verify_csrf_token(request.form.get("csrf_token")): abort(403)
    db = get_db()
    try:
        admin = get_current_user(db)
        user = db.query(User).filter(User.id == user_id).first()
        if user and user.id != admin.id and not user.is_admin:
            username = user.username
            if os.path.exists(user.folder_path):
                import shutil
                # Extra check to prevent deleting something outside VAULT_DIR
                if os.path.abspath(user.folder_path).startswith(os.path.abspath(VAULT_DIR)):
                    shutil.rmtree(user.folder_path, ignore_errors=True)
            db.delete(user)
            db.commit()
            log_action(db, admin.id, "DELETE_USER", f"Deleted user {username}")
        return redirect(url_for("admin_panel"))
    finally:
        db.close()

@app.route("/setup_telegram")
def setup_telegram_page():
    db = get_db()
    try:
        user = get_current_user(db)
        return render_template("setup_telegram.html", user=user) if user else redirect(url_for("login_page"))
    finally:
        db.close()

@app.route("/setup_telegram/send_code", methods=["POST"])
@login_required
def send_code():
    db = get_db()
    try:
        user = get_current_user(db)
        if not verify_csrf_token(request.form.get("csrf_token")): 
            return jsonify({"status": "error", "message": "Unauthorized"}), 403
        
        api_id_str = request.form.get("api_id")
        api_hash = request.form.get("api_hash")
        phone = request.form.get("phone")
        
        if not api_id_str or not api_hash or not phone:
            return jsonify({"status": "error", "message": "Missing parameters"}), 400
            
        try:
            api_id = int(api_id_str)
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid API ID"}), 400
            
        # Basic validation for phone
        phone = phone.strip()
        if not phone.startswith('+') or not phone[1:].isdigit() or len(phone) < 7:
            return jsonify({"status": "error", "message": "Invalid phone format"}), 400
            
        session_path = os.path.join(user.folder_path, "sessions", f"setup_{user.id}_{phone.replace('+', '')}")
        
        async def _connect_and_send():
            # Создаем клиент прямо внутри цикла событий
            cl = TelegramClient(session_path, api_id, api_hash, loop=telethon_loop)
            try:
                await cl.connect()
                sent = await cl.send_code_request(phone)
                return cl, sent
            except Exception as e:
                await cl.disconnect()
                raise e

        try:
            client, sent_code = run_async(_connect_and_send())
            pending_auths[user.id] = {
                "client": client, 
                "phone": phone, 
                "api_id": api_id, 
                "api_hash": api_hash, 
                "phone_code_hash": sent_code.phone_code_hash
            }
            return jsonify({"status": "success"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 400
    finally:
        db.close()

@app.route("/setup_telegram/verify", methods=["POST"])
@login_required
def verify_code():
    db = get_db()
    try:
        user = get_current_user(db)
        if user.id not in pending_auths or not verify_csrf_token(request.form.get("csrf_token")): 
            return jsonify({"status": "error", "message": "Invalid session"}), 400
            
        code = request.form.get("code")
        password_2fa = request.form.get("password_2fa")
        
        if not code:
            return jsonify({"status": "error", "message": "Code required"}), 400
            
        auth_data = pending_auths[user.id]
        client = auth_data["client"]
        
        async def _do_verify():
            try:
                try:
                    await client.sign_in(phone=auth_data["phone"], code=code, phone_code_hash=auth_data["phone_code_hash"])
                except errors.SessionPasswordNeededError:
                    if not password_2fa:
                        return "2fa_required", None
                    await client.sign_in(password=password_2fa)
                
                fname = client.session.filename
                await client.disconnect()
                return "success", fname
            except Exception as e:
                if client:
                    await client.disconnect()
                raise e

        try:
            result, old_path = run_async(_do_verify())
            if result == "2fa_required":
                return jsonify({"status": "2fa_required"})
            
            phone_clean = auth_data['phone'].replace('+', '')
            session_file = f"{phone_clean}.session"
            new_path = os.path.join(user.folder_path, "sessions", session_file)
            
            if os.path.exists(new_path): os.remove(new_path)
            # Перемещаем файл сессии в папку пользователя
            os.rename(old_path, new_path)
            
            db.add(TelegramSession(
                user_id=user.id, 
                phone=auth_data["phone"], 
                api_id=auth_data["api_id"], 
                api_hash=auth_data["api_hash"], 
                session_file_name=session_file, 
                is_authorized=True
            ))
            db.add(SessionConfig(
                user_id=user.id, 
                filename=session_file, 
                can_spam=True, 
                can_parse=True, 
                can_warm=True, 
                can_invite=True
            ))
            db.commit()
            log_action(db, user.id, "ADD_SESSION", f"Successfully added session for {auth_data['phone']}")
            del pending_auths[user.id]
            return jsonify({"status": "success"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 400
    finally:
        db.close()

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))

@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal Server Error: {error}")
    return jsonify({"status": "error", "message": "Internal server error"}), 500

@app.errorhandler(404)
def not_found_error(error):
    return jsonify({"status": "error", "message": "Resource not found"}), 404

@app.route("/")
@login_required
def dashboard():
    db = get_db()
    try:
        user = get_current_user(db)
        sessions = db.query(SessionConfig).filter(SessionConfig.user_id == user.id).all()
        tasks = db.query(TaskQueue).filter(TaskQueue.user_id == user.id, TaskQueue.status.in_(['pending', 'processing'])).count()
        logs = db.query(SystemLog).filter(SystemLog.user_id == user.id).order_by(SystemLog.timestamp.desc()).limit(20).all()
        stats = {"active_sessions": len([s for s in sessions if s.is_active]), "total_sessions": len(sessions), "uptime": time.strftime("%H:%M:%S", time.gmtime(time.time() - START_TIME)), "active_tasks": tasks, "ping": 12}
        return render_template("index.html", user=user, stats=stats, sessions_config=sessions, logs=logs, admin=user.is_admin)
    finally:
        db.close()

@app.route("/api/toggle_session", methods=["POST"])
@login_required
def api_toggle_session():
    db = get_db()
    try:
        user = get_current_user(db)
        payload = request.json
        if not payload or not verify_csrf_token(payload.get("csrf_token")):
            return jsonify({"status": "error", "message": "Unauthorized"}), 403
        
        session_id = payload.get("id")
        field = payload.get("field")
        
        if not session_id or not field:
            return jsonify({"status": "error", "message": "Missing parameters"}), 400
            
        session_record = db.query(SessionConfig).filter(SessionConfig.id == session_id, SessionConfig.user_id == user.id).first()
        if session_record:
            if field in ['can_spam', 'can_parse', 'can_warm', 'can_invite', 'is_active']:
                new_state = not getattr(session_record, field)
                setattr(session_record, field, new_state)
                db.commit()
                log_action(db, user.id, "TOGGLE_SESSION_PERM", f"Set {field} to {new_state} for session {session_record.filename}")
                return jsonify({"status": "success", "new_state": new_state})
        return jsonify({"status": "error", "message": "Session not found"}), 404
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        db.close()

@app.route("/api/download_session/<int:session_id>")
@login_required
def download_session(session_id):
    db = get_db()
    try:
        user = get_current_user(db)
        session_config = db.query(SessionConfig).filter(SessionConfig.id == session_id, SessionConfig.user_id == user.id).first()
        if not session_config: abort(404)
        return send_from_directory(os.path.join(user.folder_path, "sessions"), session_config.filename, as_attachment=True)
    finally:
        db.close()

@app.route("/api/delete_session/<int:session_id>", methods=["POST"])
@login_required
def delete_session(session_id):
    csrf_token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    if not csrf_token or not verify_csrf_token(csrf_token): 
        return jsonify({"status": "error", "message": "Invalid CSRF token"}), 403
    
    db = get_db()
    try:
        user = get_current_user(db)
        
        session_config = db.query(SessionConfig).filter(SessionConfig.id == session_id, SessionConfig.user_id == user.id).first()
        if session_config:
            filename = session_config.filename
            # Sanitize filename to prevent path traversal
            if '..' in filename or '/' in filename or '\\' in filename:
                 return jsonify({"status": "error", "message": "Invalid filename"}), 400
                 
            file_path = os.path.join(user.folder_path, "sessions", filename)
            # Extra safety check
            if not os.path.abspath(file_path).startswith(os.path.abspath(user.folder_path)):
                 return jsonify({"status": "error", "message": "Access denied"}), 403
                 
            try: 
                if os.path.exists(file_path):
                    os.remove(file_path)
                    # Также удаляем .journal и другие временные файлы сессии
                    for ext in ['.session-journal', '-journal']:
                        if os.path.exists(file_path + ext):
                            os.remove(file_path + ext)
            except Exception as e:
                logger.error(f"Error deleting session file: {e}")
            
            db.delete(session_config)
            # Также удаляем из telegram_sessions
            ts = db.query(TelegramSession).filter_by(user_id=user.id, session_file_name=filename).first()
            if ts: db.delete(ts)
            
            db.commit()
            log_action(db, user.id, "DELETE_SESSION", f"Deleted session {filename}")
            return jsonify({"status": "success"})
        return jsonify({"status": "error", "message": "Session not found"}), 404
    finally:
        db.close()

@app.route("/api/update_settings", methods=["POST"])
@login_required
def api_update_settings():
    db = get_db()
    try:
        user, payload = get_current_user(db), request.json
        if not payload or not verify_csrf_token(payload.get("csrf_token")): 
            return jsonify({"status": "error", "message": "Unauthorized"}), 403
            
        try:
            min_delay = int(payload.get("min_delay", 25))
            max_delay = int(payload.get("max_delay", 45))
            parse_limit = int(payload.get("parse_limit", 1000))
            threads = int(payload.get("threads", 3))
            humanize = bool(payload.get("humanize", True))
            
            # Validation
            if min_delay < 1 or max_delay < min_delay or max_delay > 3600:
                return jsonify({"status": "error", "message": "Invalid delay values"}), 400
            if parse_limit < 1 or parse_limit > 10000:
                return jsonify({"status": "error", "message": "Invalid parse limit"}), 400
            if threads < 1 or threads > 50:
                return jsonify({"status": "error", "message": "Invalid thread count"}), 400
                
            user.config_min_delay = min_delay
            user.config_max_delay = max_delay
            user.config_parse_limit = parse_limit
            user.config_threads = threads
            user.config_humanize = humanize
            
            db.commit()
            log_action(db, user.id, "UPDATE_SETTINGS", "Updated core configuration")
            return jsonify({"status": "success"})
        except (ValueError, TypeError):
            return jsonify({"status": "error", "message": "Invalid input data types"}), 400
    finally:
        db.close()

@app.route("/api/create_task", methods=["POST"])
@login_required
@limiter.limit("10 per minute")
def api_create_task():
    db = get_db()
    try:
        user, payload = get_current_user(db), request.json
        if not payload or not verify_csrf_token(payload.get("csrf_token")): 
            return jsonify({"status": "error", "message": "Unauthorized"}), 403
            
        command = payload.get("command")
        target = payload.get("target")
        
        if not command or command not in ['spam', 'parse', 'warmup', 'invite']:
            return jsonify({"status": "error", "message": "Invalid command"}), 400
            
        if not target or not isinstance(target, str) or len(target) > 500:
            return jsonify({"status": "error", "message": "Invalid target"}), 400
            
        # Basic sanitization for target (preventing obvious script tags or other oddities)
        import html
        target = html.escape(target).strip()
            
        new_task = TaskQueue(user_id=user.id, command=command, target_value=target, status='pending')
        db.add(new_task)
        db.commit()
        log_action(db, user.id, "CREATE_TASK", f"Queued task: {command} on {target}")
        return jsonify({"status": "queued", "task_id": new_task.id})
    finally:
        db.close()

@app.route("/api/get_tasks")
@login_required
def get_tasks_api():
    db = get_db()
    try:
        user = get_current_user(db)
        tasks = db.query(TaskQueue).filter(
            TaskQueue.user_id == user.id,
            TaskQueue.status.in_(['pending', 'processing'])
        ).order_by(TaskQueue.created_at.desc()).all()
        return jsonify([{
            "id": t.id,
            "command": t.command,
            "status": t.status,
            "target": t.target_value,
            "time": t.created_at.strftime("%H:%M:%S")
        } for t in tasks])
    finally:
        db.close()

@app.route("/api/stop_task/<int:task_id>", methods=["POST"])
@login_required
def stop_task_api(task_id):
    data = request.get_json()
    if not data or not verify_csrf_token(data.get("csrf_token")):
        return jsonify({"status": "error", "message": "Invalid CSRF token"}), 403
    
    db = get_db()
    try:
        user = get_current_user(db)
        task = db.query(TaskQueue).filter_by(id=task_id, user_id=user.id).first()
        if task:
            if task.status in ['pending', 'processing']:
                task.status = 'stopped'
                db.commit()
                log_action(db, user.id, "STOP_TASK", f"Stopped task #{task_id} ({task.command})")
                return jsonify({"status": "success"})
            else:
                return jsonify({"status": "error", "message": f"Task already in status: {task.status}"}), 400
        return jsonify({"status": "error", "message": "Task not found"}), 404
    finally:
        db.close()

@app.route("/api/get_logs")
@login_required
def api_get_logs():
    db = get_db()
    try:
        user = get_current_user(db)
        logs = db.query(SystemLog).filter(SystemLog.user_id == user.id).order_by(SystemLog.timestamp.desc()).limit(20).all()
        return jsonify([{"level": l.level, "message": l.message, "time": time.strftime("%H:%M:%S", time.gmtime(l.timestamp))} for l in logs])
    finally:
        db.close()

@app.route("/api/logs/sse")
@login_required
def logs_sse():
    def generate():
        last_log_id = 0
        while True:
            db = get_db()
            try:
                user = get_current_user(db)
                if not user:
                    break
                # Fetch only new logs since the last poll
                logs = db.query(SystemLog).filter(
                    SystemLog.user_id == user.id, 
                    SystemLog.id > last_log_id
                ).order_by(SystemLog.id.asc()).all()
                
                for log in logs:
                    color = "text-gray-400"
                    if log.level == "ERROR": color = "text-red-500"
                    elif log.level == "SUCCESS": color = "text-green-400"
                    elif log.level == "WARNING": color = "text-yellow-400"
                    elif log.level == "SYSTEM": color = "text-blue-400 font-bold"
                    
                    time_str = time.strftime("%H:%M:%S", time.gmtime(log.timestamp))
                    yield f"data: {json.dumps({'time': time_str, 'message': log.message, 'color': color})}\n\n"
                    last_log_id = log.id
            finally:
                db.close()
            time.sleep(1) # Wait for 1 second before checking for new logs
    return Response(generate(), mimetype="text/event-stream")

@app.route("/api/admin/action_logs/sse")
@admin_required
def admin_action_logs_sse():
    def generate():
        last_log_id = 0
        # Get last 10 logs initially
        db_init = get_db()
        try:
            initial_logs = db_init.query(ActionLog).order_by(ActionLog.id.desc()).limit(10).all()
            if initial_logs:
                last_log_id = initial_logs[0].id
        finally:
            db_init.close()

        while True:
            db = get_db()
            try:
                # Fetch only new logs since the last poll for ALL users (since it's admin)
                logs = db.query(ActionLog).filter(
                    ActionLog.id > last_log_id
                ).order_by(ActionLog.id.asc()).all()
                
                for log in logs:
                    username = log.user.username if log.user else "System"
                    time_str = log.timestamp.strftime("%H:%M:%S")
                    msg = f"[{username}] {log.action}: {log.details or ''}"
                    yield f"data: {json.dumps({'time': time_str, 'message': msg, 'color': 'text-blue-400'})}\n\n"
                    last_log_id = log.id
            finally:
                db.close()
            time.sleep(1)
    return Response(generate(), mimetype="text/event-stream")

@app.route("/api/get_action_logs")
@login_required
def api_get_action_logs():
    db = get_db()
    try:
        user = get_current_user(db)
        logs = db.query(ActionLog).filter(ActionLog.user_id == user.id).order_by(ActionLog.timestamp.desc()).limit(50).all()
        return jsonify([{"action": l.action, "details": l.details, "ip": l.ip_address, "time": l.timestamp.strftime("%d.%m %H:%M:%S")} for l in logs])
    finally:
        db.close()

@app.route("/api/system_status")
@login_required
def api_system_status():
    try:
        import psutil
        cpu = psutil.cpu_percent()
        ram = psutil.virtual_memory().percent
        disk = psutil.disk_usage('/').percent
        return jsonify({"cpu": cpu, "ram": ram, "disk": disk})
    except:
        return jsonify({"cpu": 0, "ram": 0, "disk": 0})

@app.route("/api/export_data")
@login_required
def api_export_data():
    db = get_db()
    try:
        user = get_current_user(db)
        
        sessions = db.query(TelegramSession).filter(TelegramSession.user_id == user.id).all()
        configs = db.query(SessionConfig).filter(SessionConfig.user_id == user.id).all()
        
        data = {
            "user_settings": {
                "min_delay": user.config_min_delay,
                "max_delay": user.config_max_delay,
                "threads": user.config_threads,
                "humanize": user.config_humanize,
                "parse_limit": user.config_parse_limit
            },
            "sessions": [
                {
                    "phone": s.phone,
                    "api_id": s.api_id,
                    "api_hash": s.api_hash,
                    "file": s.session_file_name
                } for s in sessions
            ],
            "configs": [
                {
                    "file": c.filename,
                    "can_spam": c.can_spam,
                    "can_parse": c.can_parse,
                    "can_warm": c.can_warm,
                    "can_invite": c.can_invite
                } for c in configs
            ]
        }
        return jsonify(data)
    finally:
        db.close()

@app.route("/api/import_data", methods=["POST"])
@login_required
@limiter.limit("5 per minute")
def api_import_data():
    db = get_db()
    try:
        user = get_current_user(db)
        payload_csrf = request.form.get("csrf_token")
        if not verify_csrf_token(payload_csrf): 
            return jsonify({"error": "Unauthorized"}), 403
        
        file = request.files.get("file")
        if not file: return jsonify({"error": "No file"}), 400
        
        data = json.load(file)
        
        # Update settings
        s = data.get("user_settings", {})
        user.config_min_delay = int(s.get("min_delay", user.config_min_delay))
        user.config_max_delay = int(s.get("max_delay", user.config_max_delay))
        user.config_threads = int(s.get("threads", user.config_threads))
        user.config_humanize = bool(s.get("humanize", user.config_humanize))
        user.config_parse_limit = int(s.get("parse_limit", user.config_parse_limit))
        
        db.commit()
        log_action(db, user.id, "IMPORT_DATA", "Imported settings and data from JSON")
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()

@app.route("/api/backup_db")
@admin_required
def api_backup_db():
    import shutil
    from config import DB_NAME
    # Sanitize DB_NAME if it's dynamic, though it's usually from config
    safe_db_name = os.path.basename(DB_NAME)
    backup_name = f"backup_{int(time.time())}_{safe_db_name}"
    
    # Ensure we only copy from current directory to current directory
    try:
        if not os.path.exists(safe_db_name):
            return jsonify({"error": "Database file not found"}), 404
            
        shutil.copy2(safe_db_name, backup_name)
        return jsonify({"status": "success", "backup_file": backup_name})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/public_status")
def api_public_status():
    db = get_db()
    try:
        total_users = db.query(User).count()
        total_sessions = db.query(TelegramSession).count()
        return jsonify({
            "status": "online",
            "users": total_users,
            "sessions": total_sessions,
            "version": "7.0.0"
        })
    finally:
        db.close()

@app.route("/editor/<file_key>")
@login_required
def editor_page(file_key):
    db = get_db()
    try:
        user = get_current_user(db)
        if not user: return redirect(url_for("login_page"))
        
        # Безопасная проверка ключа файла
        if file_key not in USER_FILES:
            abort(404)
            
        file_path = os.path.join(user.folder_path, USER_FILES[file_key])
        # Дополнительная защита: убеждаемся, что итоговый путь находится внутри папки пользователя
        if not os.path.abspath(file_path).startswith(os.path.abspath(user.folder_path)):
            abort(403)
            
        content = ""
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
                
        return render_template("editor.html", 
                             user=user, 
                             file_key=file_key, 
                             content=content, 
                             file_map=USER_FILES,
                             current_filename=USER_FILES[file_key],
                             admin=user.is_admin)
    finally:
        db.close()

@app.route("/admin/db_manager")
@admin_required
def admin_db_manager():
    db = get_db()
    try:
        user = get_current_user(db)
        # Fetch data from various tables to display
        users = db.query(User).all()
        tasks = db.query(TaskQueue).order_by(TaskQueue.id.desc()).limit(50).all()
        sessions = db.query(TelegramSession).all()
        
        return render_template("db_manager.html", 
                             user=user, 
                             users=users, 
                             tasks=tasks, 
                             sessions=sessions,
                             admin=user.is_admin)
    finally:
        db.close()

@app.route("/admin/db_manager/delete_task/<int:task_id>", methods=["POST"])
@admin_required
def admin_delete_task(task_id):
    if not verify_csrf_token(request.form.get("csrf_token")): abort(403)
    db = get_db()
    try:
        task = db.query(TaskQueue).get(task_id)
        if task:
            db.delete(task)
            db.commit()
        return redirect(url_for("admin_db_manager"))
    finally:
        db.close()

@app.route("/health")
def health_check():
    return jsonify({"status": "healthy", "time": time.time()})

@app.route("/editor")
@login_required
def editor_root():
    return redirect(url_for("editor_page", file_key="trg"))

@app.route("/editor/<file_key>/save", methods=["POST"])
@login_required
@limiter.limit("20 per minute")
def save_file(file_key):
    if not verify_csrf_token(request.form.get("csrf_token")): abort(403)
    db = get_db()
    try:
        user = get_current_user(db)
        if not user or file_key not in USER_FILES: abort(404)
        
        file_path = os.path.join(user.folder_path, USER_FILES[file_key])
        # Защита от Path Traversal
        if not os.path.abspath(file_path).startswith(os.path.abspath(user.folder_path)):
            abort(403)
            
        content = request.form.get("content", "")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)
            
        log_action(db, user.id, "EDIT_FILE", f"Saved file {USER_FILES[file_key]}")
        return redirect(url_for("editor_page", file_key=file_key, success=1))
    finally:
        db.close()

if __name__ == "__main__":
    from init_admin import init_admin
    print("[DEBUG] Running init_admin from web_server...")
    init_admin()
    app.run(host=WEB_HOST, port=WEB_PORT)
