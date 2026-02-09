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
            self.log(user_id, "ERROR", f"AutoComment: {USER_FILES['trg']} not found.")
            return

        targets = []
        with open(target_file, "r", encoding="utf-8") as f:
            for line in f:
                l = line.strip()
                if not l: continue
                # Better link parsing
                if "t.me/" in l:
                    l = l.split("t.me/")[-1].replace("+", "").replace("joinchat/", "").split("?")[0]
                targets.append(l)

        comments_file = os.path.join(user_folder_path, USER_FILES["com"])
        if not os.path.exists(comments_file):
            self.log(user_id, "ERROR", f"AutoComment: {USER_FILES['com']} not found.")
            return

        comments = [l.strip() for l in open(comments_file, "r", encoding="utf-8") if l.strip()]

        if not targets or not comments:
            self.log(user_id, "ERROR", "AutoComment: Targets or Comments file is empty.")
            return

        # Start observer on the first stable client
        observer_client = self.clients[0]
        self.log(user_id, "INFO", f"AutoComment: Resolving {len(targets)} targets...")
        
        resolved_chats = []
        for t in targets:
            try:
                from telethon.tl.functions.channels import JoinChannelRequest
                from telethon.tl.functions.messages import ImportChatInviteRequest
                
                entity = None
                try:
                    entity = await observer_client.get_entity(t)
                except Exception:
                    # Try joining
                    if len(t) > 20 or "+" in t:
                        await observer_client(ImportChatInviteRequest(hash=t.replace("+", "")))
                    else:
                        await observer_client(JoinChannelRequest(t.replace("@", "")))
                    entity = await observer_client.get_entity(t)
                
                if entity:
                    resolved_chats.append(entity.id)
                    self.log(user_id, "INFO", f"Listening to: {getattr(entity, 'title', t)}")
            except Exception as e:
                self.log(user_id, "WARNING", f"Could not join/resolve {t}: {e}")
        
        if not resolved_chats:
            self.log(user_id, "ERROR", "AutoComment: No valid targets could be resolved.")
            return

        self.log(user_id, "SUCCESS", f"Observer ACTIVE on {len(resolved_chats)} channels.")

        me = await observer_client.get_me()
        my_id = me.id

        @observer_client.on(events.NewMessage(chats=resolved_chats))
        async def comment_handler(event):
            # Only new posts in channels/groups, not replies or service messages
            if not event.is_channel or event.is_reply:
                return
            if event.sender_id == my_id:
                return

            try:
                # Human-like delay before commenting
                delay = random.uniform(15, 60)
                await asyncio.sleep(delay)

                # Pick a random worker to comment
                worker = random.choice(self.clients)
                comment_text = random.choice(comments)

                # Ensure worker is in the chat
                try:
                    await worker.get_entity(event.chat_id)
                except Exception:
                    from telethon.tl.functions.channels import JoinChannelRequest
                    await worker(JoinChannelRequest(event.chat_id))

                # Send the comment
                await worker.send_message(
                    entity=event.chat_id,
                    message=comment_text,
                    reply_to=event.id
                )
                self.log(user_id, "SUCCESS", f"Replied to post {event.id} in {event.chat_id} with: {comment_text[:20]}...")

            except errors.FloodWaitError as e:
                await asyncio.sleep(e.seconds)
            except Exception as e:
                self.log(user_id, "ERROR", f"AutoComment handler error: {e}")

        self.active_observers.append(comment_handler)
