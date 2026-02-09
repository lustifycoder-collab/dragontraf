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
            # Clean link
            link = link.strip()
            if "t.me/" in link:
                link = link.split("t.me/")[-1].replace("+", "").replace("joinchat/", "").split("?")[0]
            
            try:
                entity = await client.get_entity(link)
                return entity
            except Exception:
                pass

            if len(link) > 20 or "+" in link: # Likely a hash or private link
                hash_arg = link.replace("+", "").replace("joinchat/", "").strip()
                try:
                    await client(functions.messages.ImportChatInviteRequest(hash=hash_arg))
                except errors.UserAlreadyParticipantError:
                    pass
                except Exception as e:
                    self.log(0, "WARNING", f"Failed to join via hash {hash_arg}: {e}")
            else:
                clean_username = link.replace("@", "").strip()
                try:
                    await client(functions.channels.JoinChannelRequest(clean_username))
                except errors.UserAlreadyParticipantError:
                    pass
                except Exception as e:
                    self.log(0, "WARNING", f"Failed to join channel {clean_username}: {e}")
            
            await asyncio.sleep(2)
            return await client.get_entity(link)
        except Exception as e:
            self.log(0, "ERROR", f"Critical error in _join_target_safe for {link}: {e}")
            return None

    def _is_user_valid(self, user):
        if not user or not hasattr(user, 'username') or not user.username:
            return False
        if self.filter_no_bots and getattr(user, 'bot', False):
            return False
        
        if not self.filter_active_only:
            return True

        status = getattr(user, 'status', None)
        if isinstance(status, (types.UserStatusOnline, types.UserStatusRecently, types.UserStatusLastWeek)):
            return True
        
        if isinstance(status, types.UserStatusOffline):
            if status.was_online:
                was_online = status.was_online.replace(tzinfo=None)
                diff = datetime.utcnow() - was_online
                if diff.days <= self.active_days_limit:
                    return True
        
        return False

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
        symbols = "abcdefghijklmnopqrstuvwxyz0123456789"
        total_found = 0
        try:
            async for user in client.iter_participants(entity, limit=None):
                if self._is_user_valid(user):
                    result_set.add(f"@{user.username}")
                    total_found += 1
                if total_found >= limit: return
        except Exception as e:
            self.log(0, "WARNING", f"Initial participants scrape failed: {e}")

        if total_found < limit:
            self.log(0, "INFO", f"Aggressive search: Scanned {total_found} users. Starting symbol search...")
            for char in symbols:
                if len(result_set) >= limit: break
                try:
                    async for user in client.iter_participants(entity, search=char, limit=None):
                        if self._is_user_valid(user):
                            result_set.add(f"@{user.username}")
                    await asyncio.sleep(random.uniform(0.5, 1.5))
                except errors.FloodWaitError as e:
                    self.log(0, "WARNING", f"FloodWait during aggressive scrape: {e.seconds}s")
                    await asyncio.sleep(e.seconds)
                except Exception:
                    pass

    async def run_distributed_parsing(self, target_link, limit=1000, deep_scan=True):
        if not self.clients:
            self.log(0, "ERROR", "Parser: No active sessions.")
            return 0
        
        self.log(0, "INFO", f"Starting Global Parsing for: {target_link}")
        
        # Try different clients if the first one fails
        leader = None
        entity = None
        for client in self.clients:
            entity = await self._join_target_safe(client, target_link)
            if entity:
                leader = client
                break
        
        if not leader or not entity:
            self.log(0, "ERROR", f"Parser: All clients failed to access {target_link}")
            return 0

        collected_users = set()
        try:
            self.log(0, "INFO", "Scraping Member List...")
            await self._scrape_aggressive(leader, entity, limit, collected_users)
            self.log(0, "INFO", f"Found {len(collected_users)} users in Members List.")
        except errors.ChatAdminRequiredError:
            self.log(0, "WARNING", "Members list is hidden. Distributed Scan will handle it.")
        except Exception as e:
            self.log(0, "WARNING", f"Members scrape error: {e}")

        if deep_scan and len(collected_users) < limit:
            needed = limit - len(collected_users)
            self.log(0, "INFO", f"Deep Scan activated. Target: {needed} more users.")
            try:
                # Use leader to get message bounds
                last_msgs = await leader.get_messages(entity, limit=1)
                if last_msgs:
                    top_id = last_msgs[0].id
                    scan_depth = 20000 # Increased depth
                    chunk_size = scan_depth // len(self.clients)
                    
                    self.log(0, "INFO", f"Distributed Scan: {len(self.clients)} workers, depth {scan_depth}")
                    tasks = []
                    for i, worker in enumerate(self.clients):
                        w_max = top_id - (i * chunk_size)
                        w_min = max(0, w_max - chunk_size)
                        if w_max <= 0: continue
                        tasks.append(self._worker_history_scan(worker, target_link, w_min, w_max, collected_users))
                    
                    await asyncio.gather(*tasks)
            except Exception as e:
                self.log(0, "ERROR", f"Distributed History Scan failed: {e}")

        # Finalize and Save
        save_path = os.path.join(self.folder, USER_FILES["prs"])
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        
        existing_users = set()
        if os.path.exists(save_path):
            try:
                with open(save_path, "r", encoding="utf-8") as f:
                    for line in f:
                        l = line.strip()
                        if l: existing_users.add(l)
            except Exception as e:
                self.log(0, "ERROR", f"Failed to read existing results: {e}")

        before_count = len(existing_users)
        existing_users.update(collected_users)
        new_added = len(existing_users) - before_count
        
        try:
            with open(save_path, "w", encoding="utf-8") as f:
                f.write("\n".join(sorted(list(existing_users))))
            self.log(0, "SUCCESS", f"Parsing Finished. Total in DB: {len(existing_users)} (+{new_added} new).")
        except Exception as e:
            self.log(0, "ERROR", f"Failed to save results: {e}")
            
        return len(collected_users)
