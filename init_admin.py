import os
import sys
from hashlib import sha256
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from models import SessionLocal, User
from config import VAULT_DIR, ADMIN_USERNAME, ADMIN_PASSWORD

def init_admin():
    db = SessionLocal()
    try:
        admin_username = ADMIN_USERNAME
        admin_password = ADMIN_PASSWORD
        pass_hash = sha256(admin_password.encode()).hexdigest()
        
        print(f"INIT ADMIN DEBUG: Target user={admin_username}, hash={pass_hash}")
        
        # Проверяем, существует ли уже админ
        existing_admin = db.query(User).filter(User.username == admin_username).first()
        if existing_admin:
            print(f"INIT ADMIN: Admin {admin_username} already exists. Updating password...")
            existing_admin.password_hash = pass_hash
            db.commit()
            return

        print(f"INIT ADMIN: Creating fresh admin {admin_username}...")
        folder_name = f"u_admin_{admin_username}"
        user_vault_path = os.path.join(VAULT_DIR, folder_name)
        os.makedirs(user_vault_path, exist_ok=True)
        os.makedirs(os.path.join(user_vault_path, "sessions"), exist_ok=True)

        new_admin = User(
            username=admin_username,
            password_hash=pass_hash,
            folder_path=user_vault_path,
            is_admin=True,
            created_at=datetime.utcnow(),
            last_active=datetime.utcnow()
        )
        db.add(new_admin)
        db.commit()
        print(f"INIT ADMIN: Admin {admin_username} created successfully.")
    except Exception as e:
        print(f"INIT ADMIN ERROR: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    init_admin()
