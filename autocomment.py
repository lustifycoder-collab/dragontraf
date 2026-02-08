import asyncio
import random
import os
from telethon import events, errors
from config import USER_FILES

class AutoCommenter:
    def __init__(self, clients, log_func):
        self.clients = clients
        self.log = log_func
        self.active_observers = []

    async def start_observer(self, user_id, user_folder_path):
        if not self.clients:
            self.log(user_id, "ERROR", "AutoComment: No active sessions.")
            return

        target_file = os.path.join(user_folder_path, USER_FILES["trg"])
        if not os.path.exists(target_file):
            self.log(user_id, "ERROR", "AutoComment: channelstarget.txt not found.")
            return

        targets = []
        with open(target_file, "r", encoding="utf-8") as f:
            for line in f:
                l = line.strip()
                if not l: continue
                if "t.me/" in l:
                    l = l.split("t.me/")[-1].replace("+", "joinchat/")
                targets.append(l)

        comments_file = os.path.join(user_folder_path, USER_FILES["com"])
        if not os.path.exists(comments_file):
            self.log(user_id, "ERROR", "AutoComment: comments.txt not found.")
            return

        comments = []
        with open(comments_file, "r", encoding="utf-8") as f:
            comments = [l.strip() for l in f if l.strip()]

        if not targets or not comments:
            self.log(user_id, "ERROR", "AutoComment: Targets or Comments file is empty.")
            return

        observer_client = self.clients[0]
        self.log(user_id, "INFO", f"AutoComment: Resolving {len(targets)} targets...")
        resolved_chats = []
        for t in targets:
            try:
                entity = await observer_client.get_entity(t)
                resolved_chats.append(entity)
            except:
                self.log(user_id, "WARNING", f"Could not find target: {t}")
        
        if not resolved_chats:
            self.log(user_id, "ERROR", "No valid targets resolved.")
            return

        self.log(user_id, "SUCCESS", f"Observer started on {len(resolved_chats)} channels.")

        @observer_client.on(events.NewMessage(chats=resolved_chats))
        async def comment_handler(event):
            if not event.is_channel or event.is_reply:
                return

            if event.sender_id == (await observer_client.get_me()).id:
                return

            try:
                wait_time = random.uniform(4, 10)
                await asyncio.sleep(wait_time)

                worker_pool = self.clients[1:] if len(self.clients) > 1 else self.clients
                if not worker_pool:
                    self.log(user_id, "ERROR", "AutoComment: No worker clients available.")
                    return

                worker = random.choice(worker_pool)
                comment_text = random.choice(comments)

                await worker.send_message(
                    entity=event.chat_id,
                    message=comment_text,
                    comment_to=event.id 
                )
                self.log(user_id, "SUCCESS", f"Commented on post in {event.chat.title}")

            except errors.ChatWriteForbiddenError:
                pass
            except errors.FloodWaitError as e:
                self.log(user_id, "WARNING", f"FloodWait {e.seconds}s on worker.")
            except Exception as e:
                self.log(user_id, "ERROR", f"Comment failed: {e}")

        self.active_observers.append(comment_handler)
