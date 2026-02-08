import sys
import os
import asyncio
import random
import logging
import time
import threading
import re
from datetime import datetime

# Lazy loading imports to save RAM on shared hosting
# from telethon import TelegramClient, events, functions, types, errors
# from config import *
# from models import SessionLocal, User, SessionConfig, TaskQueue, SystemLog, engine

logging.basicConfig(level=logging.ERROR)

class DragonKernel:
    def __init__(self):
        from session_add import SessionManager
        from autocomment import AutoCommenter
        self.clients_map = {} 
        self.admin_bot = None
        self.is_running = True
        self.session_mgr = SessionManager(self)
        self.commenter = AutoCommenter([], self.db_log)
        self.active_tasks = {}
        self.last_sync_time = 0

    def db_log(self, user_id, level, message):
        from models import SessionLocal, SystemLog
        db = SessionLocal()
        try:
            db.add(SystemLog(user_id=user_id, level=level, message=message, timestamp=time.time()))
            db.commit()
        except: pass
        finally: db.close()

    async def radical_watcher_handler(self, client, event, user_id):
        from config import SPONSOR_TRIGGERS
        try:
            text = (event.message.message or "").lower()
            links = re.findall(r"(?:https?://)?t\.me/[\w\+\-]+|@[\w\d_]+", text)
            if event.message.reply_markup and hasattr(event.message.reply_markup, 'rows'):
                for row in event.message.reply_markup.rows:
                    for btn in row.buttons:
                        if hasattr(btn, 'url') and btn.url: links.append(btn.url)
            if not links: return
            for link in set(links):
                if any(trigger in text for trigger in SPONSOR_TRIGGERS):
                    await self.join_target(client, link, user_id)
        except: pass

    async def join_target(self, client, link, user_id):
        from telethon import errors, types
        from telethon.tl.functions.messages import ImportChatInviteRequest, StartBotRequest
        from telethon.tl.functions.channels import JoinChannelRequest
        try:
            if not link: return
            link = link.strip().replace("https://", "").replace("http://", "").replace("t.me/", "")
            
            # Обработка ботов с параметрами ?start=
            start_param = None
            if "?" in link:
                parts = link.split("?")
                link = parts[0]
                for p in parts[1].split("&"):
                    if p.startswith("start="):
                        start_param = p.replace("start=", "")

            try:
                if "joinchat/" in link or "+" in link:
                    clean_hash = link.replace("joinchat/", "").replace("+", "").split("/")[0]
                    try:
                        await client(ImportChatInviteRequest(hash=clean_hash))
                    except errors.InviteRequestSentError:
                        # Это успех для приватных каналов с заявками
                        return True
                else:
                    entity = await client.get_entity(link)
                    
                    if isinstance(entity, (types.Channel, types.Chat)):
                        await client(JoinChannelRequest(entity))
                    elif isinstance(entity, types.User):
                        if entity.bot:
                            # Если это бот, "вступаем" через /start
                            await client(StartBotRequest(bot=entity, peer=entity, start_param=start_param or ""))
                        else:
                            # Если это просто пользователь, ничего не делаем (нельзя "вступить" в пользователя)
                            return True
                return True
            except errors.UserAlreadyParticipantError: 
                return True
            except errors.FloodWaitError as e:
                self.db_log(user_id, "WARNING", f"Flood wait for {e.seconds}s on {link}")
                await asyncio.sleep(e.seconds)
                return False
            except Exception as e:
                err_msg = str(e)
                # Игнорируем специфические ошибки, которые по сути не являются критическими провалами
                if "successfully requested to join" in err_msg: return True
                
                self.db_log(user_id, "ERROR", f"Join failed {link}: {err_msg}")
                return False
        except Exception as e: 
            return False

    async def sync_sessions(self):
        from models import SessionLocal, User, SessionConfig
        from config import API_ID, API_HASH
        from telethon import TelegramClient, events
        db = SessionLocal()
        try:
            total_loaded = 0
            for u in db.query(User).all():
                if u.id not in self.clients_map: self.clients_map[u.id] = {}
                sessions_dir = os.path.join(u.folder_path, "sessions")
                os.makedirs(sessions_dir, exist_ok=True)
                for f_name in [f for f in os.listdir(sessions_dir) if f.endswith('.session')]:
                    config = db.query(SessionConfig).filter_by(user_id=u.id, filename=f_name).first()
                    if not config:
                        config = SessionConfig(user_id=u.id, filename=f_name)
                        db.add(config); db.commit()
                    if not config.is_active:
                        if f_name in self.clients_map[u.id]:
                            await self.clients_map[u.id][f_name].disconnect()
                            del self.clients_map[u.id][f_name]
                        continue
                    if f_name not in self.clients_map[u.id]:
                        try:
                            client = TelegramClient(os.path.join(sessions_dir, f_name).replace('.session', ''), API_ID, API_HASH)
                            await client.connect()
                            if await client.is_user_authorized():
                                @client.on(events.NewMessage(incoming=True))
                                async def handler(ev, _cl=client, _uid=u.id): await self.radical_watcher_handler(_cl, ev, _uid)
                                self.clients_map[u.id][f_name] = client
                                total_loaded += 1
                            else: await client.disconnect()
                        except: pass
            return total_loaded
        finally: db.close()

    def get_authorized_workers(self, user_id, capability):
        from models import SessionLocal, SessionConfig
        db = SessionLocal()
        try:
            configs = db.query(SessionConfig).filter_by(user_id=user_id).all()
            allowed = {c.filename for c in configs if getattr(c, capability, False) and c.is_active}
        finally: db.close()
        workers = []
        if user_id in self.clients_map:
            for fname, cl in self.clients_map[user_id].items():
                if fname in allowed and cl.is_connected(): workers.append(cl)
        return workers

    async def task_spam_chat(self, task_id, user_id):
        from models import SessionLocal, TaskQueue, User
        from config import USER_FILES
        from telethon import errors
        db = SessionLocal()
        try:
            task, user = db.query(TaskQueue).get(task_id), db.query(User).get(user_id)
            msg_file = os.path.join(user.folder_path, USER_FILES["msg"])
            if not os.path.exists(msg_file):
                task.status = 'failed'; db.commit(); return
            content = open(msg_file, "r", encoding="utf-8").read()
            if not content.strip():
                task.status = 'failed'; db.commit(); return
            workers = self.get_authorized_workers(user_id, 'can_spam')
            if not workers:
                task.status = 'failed'; db.commit(); return
            for cl in workers:
                db.refresh(task)
                if task.status == 'stopped': break
                try:
                    async for dialog in cl.iter_dialogs(limit=100):
                        if dialog.is_group or dialog.is_channel:
                            await asyncio.sleep(random.uniform(user.config_min_delay, user.config_max_delay))
                            if user.config_humanize:
                                async with cl.action(dialog.entity, 'typing'): await asyncio.sleep(3)
                            await cl.send_message(dialog.entity, content)
                            user.sent_count += 1
                            db.commit()
                except errors.FloodWaitError as e: await asyncio.sleep(e.seconds)
                except: continue
            task.status = 'completed'; db.commit()
        finally: db.close()

    async def task_dm_spam(self, task_id, user_id):
        from models import SessionLocal, TaskQueue, User
        from config import USER_FILES
        db = SessionLocal()
        try:
            task, user = db.query(TaskQueue).get(task_id), db.query(User).get(user_id)
            targets = [l.strip() for l in open(os.path.join(user.folder_path, USER_FILES["prs"]), "r", encoding="utf-8") if l.strip()]
            content = open(os.path.join(user.folder_path, USER_FILES["msg"]), "r", encoding="utf-8").read()
            workers = self.get_authorized_workers(user_id, 'can_spam')
            if not workers or not targets:
                task.status = 'failed'; db.commit(); return
            for i, target in enumerate(targets):
                db.refresh(task)
                if task.status == 'stopped': break
                try:
                    await asyncio.sleep(random.uniform(30, 90))
                    await workers[i % len(workers)].send_message(target, content)
                    user.sent_count += 1
                    db.commit()
                except: continue
            task.status = 'completed'; db.commit()
        finally: db.close()

    async def task_parser(self, task_id, user_id):
        from models import SessionLocal, TaskQueue, User
        from deep_parser import TargetParser
        db = SessionLocal()
        try:
            task, user = db.query(TaskQueue).get(task_id), db.query(User).get(user_id)
            workers = self.get_authorized_workers(user_id, 'can_parse')
            if not workers or not task.target_value:
                task.status = 'failed'; db.commit(); return
            await self.join_target(workers[0], task.target_value, user_id)
            count = await TargetParser(workers, self.admin_bot, self.db_log, user.folder_path).run_distributed_parsing(task.target_value, limit=user.config_parse_limit, deep_scan=user.config_parse_depth)
            user.parsed_count += count
            task.status = 'completed'; db.commit()
        except: task.status = 'failed'; db.commit()
        finally: db.close()

    async def task_monitor_loop(self):
        from models import SessionLocal, TaskQueue
        while self.is_running:
            # Синхронизация сессий раз в 60 секунд
            current_time = time.time()
            if current_time - self.last_sync_time > 60:
                await self.sync_sessions()
                self.last_sync_time = current_time

            db = SessionLocal()
            try:
                task = db.query(TaskQueue).filter_by(status='pending').order_by(TaskQueue.created_at.asc()).first()
                if task:
                    task.status = 'processing'; db.commit()
                    if task.command == 'spam_chat': self.active_tasks[task.id] = asyncio.create_task(self.task_spam_chat(task.id, task.user_id))
                    elif task.command == 'spam_dm': self.active_tasks[task.id] = asyncio.create_task(self.task_dm_spam(task.id, task.user_id))
                    elif task.command == 'parse': self.active_tasks[task.id] = asyncio.create_task(self.task_parser(task.id, task.user_id))
                    elif task.command == 'autocomment':
                        # Запуск автокомментинга для пользователя
                        user_folder = db.query(User).get(task.user_id).folder_path
                        clients = list(self.clients_map.get(task.user_id, {}).values())
                        if clients:
                            self.commenter.clients = clients
                            asyncio.create_task(self.commenter.start_observer(task.user_id, user_folder))
                            task.status = 'completed'; db.commit()
                        else:
                            task.status = 'failed'; db.commit()
                            self.db_log(task.user_id, "ERROR", "AutoComment: No active clients for user.")
                    elif task.command == 'stop_all':
                        for ut in db.query(TaskQueue).filter_by(user_id=task.user_id, status='processing').all(): ut.status = 'stopped'
                        task.status = 'completed'; db.commit()
                await asyncio.sleep(2)
            except Exception as e:
                print(f"[ERROR] Monitor loop error: {e}")
                await asyncio.sleep(3)
            finally: db.close()

    async def run(self):
        from config import WEB_HOST, WEB_PORT, API_ID, API_HASH, BOT_TOKEN
        from telethon import TelegramClient, events
        from web_server import app as web_app
        
        # Инъекция login_required если он еще не в глобальной области видимости
        import web_server
        if not hasattr(web_server, 'login_required'):
            # Это на случай если импорт произошел до того как мы добавили декоратор
            # Но так как мы правим файл на диске, это маловероятно
            pass

        print(f"[*] Starting Dragon Traffic Web Server on {WEB_HOST}:{WEB_PORT}")
        threading.Thread(target=lambda: web_app.run(host=WEB_HOST, port=WEB_PORT, debug=False, use_reloader=False), daemon=True).start()
        print(f"[*] Web Server is running. Access it at http://{WEB_HOST}:{WEB_PORT}")
        self.admin_bot = TelegramClient('admin_bot_session', API_ID, API_HASH)
        await self.admin_bot.start(bot_token=BOT_TOKEN)
        self.admin_bot.add_event_handler(self.session_mgr.bot_start_login, events.CallbackQuery(data=b"auth_phone"))
        self.admin_bot.add_event_handler(self.session_mgr.keypad_handler, events.CallbackQuery(pattern=b"d_.*"))
        await self.task_monitor_loop()

if __name__ == '__main__':
    print("[DEBUG] Dragon Traffic System Starting...")
    try:
        # Run initialization
        from init_admin import init_admin
        print("[DEBUG] Initializing admin user...")
        init_admin()
        
        print("[DEBUG] Creating directories...")
        from config import VAULT_DIR
        os.makedirs(VAULT_DIR, exist_ok=True)
        
        print("[DEBUG] Setting event loop policy...")
        if sys.platform == 'win32': asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        
        print("[DEBUG] Starting DragonKernel...")
        asyncio.run(DragonKernel().run())
    except Exception as e:
        print(f"[ERROR] Fatal error: {e}")
    except KeyboardInterrupt:
        print("\n[!] Stopped by user")
