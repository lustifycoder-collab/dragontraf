import asyncio
import os
import random
import time
from datetime import datetime
from telethon import functions, types, errors
from config import USER_FILES

class TargetParser:
    def __init__(self, clients, bot, log_func, folder_path):
        self.clients = clients
        self.bot = bot
        self.log = log_func
        self.folder = folder_path
        self.filter_no_bots = True
        self.filter_active_only = True
        self.active_days_limit = 30

    async def _join_target_safe(self, client, link):
        try:
            try:
                entity = await client.get_entity(link)
                return entity
            except:
                pass
            if "+" in link or "joinchat" in link:
                hash_arg = link.split("/")[-1].replace("+", "").replace("joinchat/", "").strip()
                try:
                    await client(functions.messages.ImportChatInviteRequest(hash=hash_arg))
                except errors.UserAlreadyParticipantError:
                    pass
            else:
                clean_username = link.split("/")[-1].replace("@", "").strip()
                try:
                    await client(functions.channels.JoinChannelRequest(clean_username))
                except errors.UserAlreadyParticipantError:
                    pass
            await asyncio.sleep(2)
            return await client.get_entity(link)
        except Exception:
            return None

    def _is_user_valid(self, user):
        if not hasattr(user, 'username') or not user.username:
            return False
        if self.filter_no_bots and user.bot:
            return False
        if self.filter_active_only:
            if isinstance(user.status, types.UserStatusOnline):
                return True
            if isinstance(user.status, types.UserStatusRecently):
                return True
            if isinstance(user.status, types.UserStatusLastWeek):
                return True
            if isinstance(user.status, types.UserStatusOffline):
                if user.status.was_online:
                    was_online = user.status.was_online.replace(tzinfo=None)
                    diff = datetime.utcnow() - was_online
                    if diff.days > self.active_days_limit:
                        return False
                else:
                    return False
            if isinstance(user.status, types.UserStatusEmpty):
                return False
        return True

    async def _worker_history_scan(self, client, link, min_id, max_id, result_set):
        count_local = 0
        try:
            entity = await self._join_target_safe(client, link)
            if not entity:
                return 0
            async for message in client.iter_messages(entity, min_id=min_id, max_id=max_id, limit=None):
                if message.sender and isinstance(message.sender, types.User):
                    if self._is_user_valid(message.sender):
                        result_set.add(f"@{message.sender.username}")
                        count_local += 1
                # Small sleep to avoid hitting flood limits during intensive scan
                if count_local % 50 == 0:
                    await asyncio.sleep(0.1)
        except Exception as e:
            self.log(0, "WARNING", f"Worker history scan error: {e}")
        return count_local

    async def _scrape_aggressive(self, client, entity, limit, result_set):
        symbols = "abcdefghijklmnopqrstuvwxyz"
        total_found = 0
        async for user in client.iter_participants(entity, limit=None):
            if self._is_user_valid(user):
                result_set.add(f"@{user.username}")
                total_found += 1
            if total_found >= limit: return
        if total_found < limit:
            for char in symbols:
                if len(result_set) >= limit: break
                try:
                    async for user in client.iter_participants(entity, search=char, limit=None):
                        if self._is_user_valid(user):
                            result_set.add(f"@{user.username}")
                except:
                    pass
                await asyncio.sleep(1)

    async def run_distributed_parsing(self, target_link, limit=1000, deep_scan=True):
        if not self.clients:
            return 0
        leader = self.clients[0]
        entity = await self._join_target_safe(leader, target_link)
        if not entity:
            self.log(0, "ERROR", f"Parser: Access denied to {target_link}")
            return 0
        collected_users = set()
        try:
            self.log(0, "INFO", "Trying to scrape Member List (Aggressive mode)...")
            await self._scrape_aggressive(leader, entity, limit, collected_users)
            if len(collected_users) > 0:
                self.log(0, "INFO", f"Scraped {len(collected_users)} from Members List.")
        except errors.ChatAdminRequiredError:
            self.log(0, "WARNING", "Members hidden by admins. Switching to History Mode.")
        except Exception as e:
            self.log(0, "WARNING", f"Members scrape error: {e}")
        if deep_scan and len(collected_users) < (limit * 0.1):
            self.log(0, "INFO", f"Activating Distributed History Scan ({len(self.clients)} workers)...")
            try:
                last_msgs = await leader.get_messages(entity, limit=1)
                if last_msgs:
                    top_id = last_msgs[0].id
                    scan_depth = 10000 
                    chunk_size = scan_depth // len(self.clients)
                    tasks = []
                    for i, worker in enumerate(self.clients):
                        w_max = top_id - (i * chunk_size)
                        w_min = max(0, w_max - chunk_size)
                        if w_max <= 0: break
                        tasks.append(self._worker_history_scan(worker, target_link, w_min, w_max, collected_users))
                    await asyncio.gather(*tasks)
            except Exception as e:
                self.log(0, "ERROR", f"History scan failed: {e}")
        save_path = os.path.join(self.folder, USER_FILES["prs"])
        existing_users = set()
        if os.path.exists(save_path):
            try:
                with open(save_path, "r", encoding="utf-8") as f:
                    for line in f:
                        l = line.strip()
                        if l: existing_users.add(l)
            except: pass
        before_count = len(existing_users)
        existing_users.update(collected_users)
        new_added = len(existing_users) - before_count
        with open(save_path, "w", encoding="utf-8") as f:
            f.write("\n".join(existing_users))
        self.log(0, "SUCCESS", f"Parsing Done. Total in DB: {len(existing_users)} (+{new_added} new).")
        return len(collected_users)
