from sqlalchemy import create_engine, Column, Integer, String, Boolean, Float, Text, ForeignKey, DateTime
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from datetime import datetime
import time
import os
from config import DB_NAME

Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(128), nullable=False)
    is_admin = Column(Boolean, default=False)
    is_banned = Column(Boolean, default=False)
    telegram_id = Column(Integer, unique=True, nullable=True)
    folder_path = Column(String(255), nullable=False)
    sent_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    parsed_count = Column(Integer, default=0)
    warmup_minutes = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_active = Column(DateTime, default=datetime.utcnow)
    config_min_delay = Column(Integer, default=25)
    config_max_delay = Column(Integer, default=45)
    config_humanize = Column(Boolean, default=True)
    config_stop_at_night = Column(Boolean, default=False)
    config_loop_wait = Column(Float, default=0.5)
    config_parse_limit = Column(Integer, default=1000)
    config_parse_depth = Column(Boolean, default=True)
    config_parse_members = Column(Boolean, default=True)
    config_threads = Column(Integer, default=3)
    config_auto_answer = Column(Boolean, default=False)
    sessions_config = relationship("SessionConfig", back_populates="owner", cascade="all, delete-orphan")
    tasks = relationship("TaskQueue", back_populates="owner", cascade="all, delete-orphan")
    logs = relationship("SystemLog", back_populates="owner", cascade="all, delete-orphan")
    telegram_sessions = relationship("TelegramSession", back_populates="owner", cascade="all, delete-orphan")
    action_logs = relationship("ActionLog", back_populates="user", cascade="all, delete-orphan")

class ActionLog(Base):
    __tablename__ = 'action_logs'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    action = Column(String(100), nullable=False)
    details = Column(Text, nullable=True)
    ip_address = Column(String(45), nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="action_logs")

class TelegramSession(Base):
    __tablename__ = 'telegram_sessions'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    phone = Column(String(20), nullable=False)
    api_id = Column(Integer, nullable=True)
    api_hash = Column(String(100), nullable=True)
    session_file_name = Column(String(255), nullable=False)
    session_data = Column(Text, nullable=True)
    is_authorized = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    owner = relationship("User", back_populates="telegram_sessions")

class SessionConfig(Base):
    __tablename__ = 'session_configs'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    filename = Column(String(100), nullable=False)
    can_spam = Column(Boolean, default=True)
    can_parse = Column(Boolean, default=True)
    can_warm = Column(Boolean, default=True)
    can_invite = Column(Boolean, default=True)
    is_active = Column(Boolean, default=True)
    last_used = Column(Float, default=0.0)
    owner = relationship("User", back_populates="sessions_config")

class TaskQueue(Base):
    __tablename__ = 'task_queue'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    command = Column(String(50), nullable=False)
    target_value = Column(String(500), nullable=True) 
    amount = Column(Integer, default=0)
    status = Column(String(20), default='pending')
    created_at = Column(Float, default=time.time)
    updated_at = Column(Float, default=time.time)
    owner = relationship("User", back_populates="tasks")

class SystemLog(Base):
    __tablename__ = 'system_logs'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    level = Column(String(10), default="INFO")
    message = Column(Text, nullable=False)
    timestamp = Column(Float, default=time.time)
    owner = relationship("User", back_populates="logs")

engine = create_engine(f'sqlite:///{DB_NAME}', pool_recycle=3600, connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
