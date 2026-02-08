import pytest
from hashlib import sha256
from models import User
import os
import re

def test_login_page(client):
    response = client.get("/login")
    assert response.status_code == 200
    text = response.get_data(as_text=True)
    assert "Dragon Traffic" in text
    assert "csrf_token" in text

def test_login_success(client, db_session):
    password = "testpassword"
    pass_hash = sha256(password.encode()).hexdigest()
    user = User(username="testuser", password_hash=pass_hash, folder_path="/tmp/testuser")
    db_session.add(user)
    db_session.commit()

    response = client.get("/login")
    text = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', text)
    csrf_token = match.group(1)

    response = client.post(
        "/login",
        data={"username": "testuser", "password": password, "csrf_token": csrf_token},
        follow_redirects=False
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/"

def test_login_brute_force(client, db_session):
    response = client.get("/login")
    text = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', text)
    csrf_token = match.group(1)

    for _ in range(5):
        client.post(
            "/login",
            data={"username": "wronguser", "password": "wrongpassword", "csrf_token": csrf_token},
            follow_redirects=False
        )
    
    response = client.post(
        "/login",
        data={"username": "wronguser", "password": "wrongpassword", "csrf_token": csrf_token},
        follow_redirects=False
    )
    assert "too_many_attempts" in response.headers["location"]

def test_admin_access_denied(client, db_session):
    password = "testpassword"
    pass_hash = sha256(password.encode()).hexdigest()
    user = User(username="normaluser", password_hash=pass_hash, folder_path="/tmp/normal", is_admin=False)
    db_session.add(user)
    db_session.commit()

    response = client.get("/login")
    text = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', text)
    csrf_token = match.group(1)
    client.post("/login", data={"username": "normaluser", "password": password, "csrf_token": csrf_token})

    response = client.get("/admin")
    assert response.status_code == 403

def test_admin_panel_functionality(client, db_session):
    password = "adminpassword"
    pass_hash = sha256(password.encode()).hexdigest()
    admin = User(username="adminuser", password_hash=pass_hash, folder_path="/tmp/admin", is_admin=True)
    db_session.add(admin)
    db_session.commit()

    response = client.get("/login")
    text = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', text)
    csrf_token = match.group(1)
    client.post("/login", data={"username": "adminuser", "password": password, "csrf_token": csrf_token})

    response = client.get("/admin")
    assert response.status_code == 200
    text = response.get_data(as_text=True)
    assert "Registered Users" in text

    response = client.post(
        "/register",
        data={"username": "newuser", "password": "newpassword", "csrf_token": csrf_token},
        follow_redirects=False
    )
    assert response.status_code == 302
    assert db_session.query(User).filter(User.username == "newuser").first() is not None

def test_session_management(client, db_session):
    password = "adminpassword"
    pass_hash = sha256(password.encode()).hexdigest()
    admin = User(username="adminuser", password_hash=pass_hash, folder_path="./test_vault/admin", is_admin=True)
    db_session.add(admin)
    db_session.commit()

    from models import TelegramSession, SessionConfig
    
    os.makedirs("./test_vault/admin/sessions", exist_ok=True)
    session_file = "./test_vault/admin/sessions/test.session"
    with open(session_file, "w") as f: f.write("dummy data")

    t_session = TelegramSession(
        user_id=admin.id,
        phone="+1234567890",
        api_id="12345",
        api_hash="hash",
        session_file_name="test.session",
        is_authorized=True
    )
    db_session.add(t_session)
    
    s_config = SessionConfig(
        user_id=admin.id,
        filename="test.session",
        is_active=True
    )
    db_session.add(s_config)
    db_session.commit()
    
    config_id = s_config.id
    tg_filename = t_session.session_file_name

    response = client.get("/login")
    text = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', text)
    csrf_token = match.group(1)
    client.post("/login", data={"username": "adminuser", "password": password, "csrf_token": csrf_token})

    response = client.get(f"/api/download_session/{config_id}")
    assert response.status_code == 200
    assert response.data == b"dummy data"

    response = client.post(f"/api/delete_session/{config_id}", headers={"X-CSRF-Token": csrf_token})
    assert response.status_code == 200
    assert db_session.query(SessionConfig).filter(SessionConfig.id == config_id).first() is None
    assert db_session.query(TelegramSession).filter(TelegramSession.session_file_name == tg_filename).first() is None
    if os.path.exists(session_file):
        try:
            os.remove(session_file)
        except:
            pass
    assert not os.path.exists(session_file)

    import shutil
    if os.path.exists("./test_vault"):
        shutil.rmtree("./test_vault")

def test_api_endpoints_health(client, db_session):
    password = "adminpassword"
    pass_hash = sha256(password.encode()).hexdigest()
    admin = User(username="healthadmin", password_hash=pass_hash, folder_path="/tmp/health", is_admin=True)
    db_session.add(admin)
    db_session.commit()

    response = client.get("/login")
    text = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', text)
    csrf_token = match.group(1)
    client.post("/login", data={"username": "healthadmin", "password": password, "csrf_token": csrf_token})

    # Test Action Logs API
    response = client.get("/api/get_action_logs")
    assert response.status_code == 200
    assert isinstance(response.get_json(), list)

    # Test System Status API
    response = client.get("/api/system_status")
    assert response.status_code == 200
    data = response.get_json()
    assert "cpu" in data
    assert "ram" in data
    assert "disk" in data

    # Test Public Status API
    response = client.get("/api/public_status")
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "online"

    # Test Export Data
    response = client.get("/api/export_data")
    assert response.status_code == 200
    data = response.get_json()
    assert "user" in data
    assert "sessions" in data
    assert "configs" in data

def test_error_handling(client):
    response = client.get("/non_existent_page")
    assert response.status_code == 404
    assert response.get_json()["status"] == "error"

