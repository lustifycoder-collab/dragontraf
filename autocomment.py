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
                # Handle full t.me links
                if "t.me/" in l:
                    l = l.split("t.me/")[-1].replace("+", "").replace("joinchat/", "").split("?")[0]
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
        self.log(user_id, "INFO", f"AutoComment: Resolving {len(targets)} targets and joining...")
        
        resolved_chats = []
        for t in targets:
            try:
                # Use a helper to join if needed
                from telethon.tl.functions.channels import JoinChannelRequest
                from telethon.tl.functions.messages import ImportChatInviteRequest
                
                try:
                    entity = await observer_client.get_entity(t)
                except:
                    # Try joining if not found/accessible
                    if len(t) > 20: # Likely a hash
                        await observer_client(ImportChatInviteRequest(hash=t))
                    else:
                        await observer_client(JoinChannelRequest(t))
                    entity = await observer_client.get_entity(t)
                
                resolved_chats.append(entity.id)
                self.log(user_id, "INFO", f"Joined/Resolved target: {t}")
            except Exception as e:
                self.log(user_id, "WARNING", f"Could not join/resolve target {t}: {e}")
        
        if not resolved_chats:
            self.log(user_id, "ERROR", "No valid targets resolved.")
            return

        self.log(user_id, "SUCCESS", f"Observer started on {len(resolved_chats)} channels.")

        # Get own ID to avoid self-replying
        me = await observer_client.get_me()
        my_id = me.id

        @observer_client.on(events.NewMessage(chats=resolved_chats))
        async def comment_handler(event):
            # Check if it's a new post in a channel (not a service message, not a reply)
            if not event.is_channel or event.is_reply:
                return

            # Avoid infinite loops
            if event.sender_id == my_id:
                return

            try:
                # Human-like delay
                wait_time = random.uniform(10, 30)
                await asyncio.sleep(wait_time)

                worker_pool = self.clients
                worker = random.choice(worker_pool)
                comment_text = random.choice(comments)

                # Ensure worker has joined too
                try:
                    await worker.get_entity(event.chat_id)
                except:
                    from telethon.tl.functions.channels import JoinChannelRequest
                    await worker(JoinChannelRequest(event.chat_id))

                # Send comment (reply to the post)
                await worker.send_message(
                    entity=event.chat_id,
                    message=comment_text,
                    reply_to=event.id
                )
                self.log(user_id, "SUCCESS", f"Commented on new post in {event.chat_id}")

            except errors.ChatWriteForbiddenError:
                self.log(user_id, "WARNING", f"Forbidden to write in {event.chat_id}")
            except errors.FloodWaitError as e:
                self.log(user_id, "WARNING", f"FloodWait {e.seconds}s during autocomment.")
                await asyncio.sleep(e.seconds)
            except Exception as e:
                self.log(user_id, "ERROR", f"Comment failed: {e}")

        self.active_observers.append(comment_handler)
