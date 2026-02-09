import asyncio
import random
import os
import time
from telethon import functions, types, errors
from config import USER_FILES, REACTIONS

try:
    from scen_data import WARMUP_SCRIPTS
except ImportError:
    WARMUP_SCRIPTS = []

class AccountWarmer:
    def __init__(self, clients, log_func):
        self.clients = clients
        self.log = log_func

    async def _join_chat_if_needed(self, client, chat_link):
        try:
            # Clean link
            link = str(chat_link).strip()
            if "t.me/" in link:
                link = link.split("t.me/")[-1].replace("+", "").replace("joinchat/", "").split("?")[0]
            
            try:
                entity = await client.get_entity(link)
                return entity
            except Exception:
                pass
            
            # Try to join
            if len(link) > 20 or "+" in link:
                from telethon.tl.functions.messages import ImportChatInviteRequest
                try:
                    await client(ImportChatInviteRequest(hash=link.replace("+", "")))
                except Exception: pass
            else:
                from telethon.tl.functions.channels import JoinChannelRequest
                try:
                    await client(JoinChannelRequest(link.replace("@", "")))
                except Exception: pass
            
            await asyncio.sleep(2)
            return await client.get_entity(link)
        except Exception:
            return None

    async def _human_typing(self, client, entity):
        try:
            async with client.action(entity, 'typing'):
                await asyncio.sleep(random.uniform(5, 12))
        except:
            await asyncio.sleep(3)

    async def _add_reactions(self, message, entity, current_speaker_index):
        # Filter reactors that are actually online/ready
        potential_reactors = [c for i, c in enumerate(self.clients) if i != current_speaker_index]
        if not potential_reactors:
            return
            
        count = random.randint(0, min(3, len(potential_reactors)))
        reactors = random.sample(potential_reactors, count)
        
        for bot in reactors:
            try:
                await asyncio.sleep(random.uniform(3, 15))
                emoji = random.choice(REACTIONS)
                # Ensure bot has entity access
                bot_entity = await self._join_chat_if_needed(bot, entity.id)
                if bot_entity:
                    await bot(functions.messages.SendReactionRequest(
                        peer=bot_entity,
                        msg_id=message.id,
                        reaction=[types.ReactionEmoji(emoticon=emoji)]
                    ))
            except Exception:
                pass

    async def run_scenario(self, chat_link, user_folder_path, duration=600, task_id=None, session_maker=None):
        if not self.clients:
            self.log(0, "ERROR", "Warmup: No active sessions.")
            return

        phrases = []
        warm_file = os.path.join(user_folder_path, USER_FILES["warm"])
        if os.path.exists(warm_file):
            try:
                with open(warm_file, "r", encoding="utf-8") as f:
                    phrases = [line.strip() for line in f if line.strip()]
            except Exception as e:
                self.log(0, "ERROR", f"Failed to read warmup file: {e}")

        if not phrases:
            phrases = ["Всем привет!", "Как дела?", "Работаем?", "Где актив?", "Крипта растет", "Кто тут?", "Доброе утро", "На связи", "Скиньте инфу", "Ждем новостей", "Погнали", "🚀", "🔥", "Интересно...", "Согласен", "++", "Красавцы", "Что думаете?", "Есть кто живой?"]
            self.log(0, "WARNING", "Warmup file empty or missing. Using default phrases.")

        self.log(0, "INFO", f"Starting Account Warmup in: {chat_link}")
        
        # Initial check/join for all bots
        active_bots = []
        for i, client in enumerate(self.clients):
            entity = await self._join_chat_if_needed(client, chat_link)
            if entity:
                active_bots.append((client, entity, i))
            else:
                self.log(0, "WARNING", f"Bot #{i} failed to join {chat_link}")

        if not active_bots:
            self.log(0, "ERROR", "Warmup: All bots failed to join the target chat.")
            return

        end_time = time.time() + duration
        self.log(0, "SUCCESS", f"Warmup ACTIVE for {duration}s with {len(active_bots)} bots.")
        
        last_msg_id = None
        while time.time() < end_time:
            # Task status check
            if task_id and session_maker:
                db = session_maker()
                from models import TaskQueue
                t = db.get(TaskQueue, task_id)
                status = t.status if t else 'stopped'
                db.close()
                if status == 'stopped':
                    self.log(0, "INFO", "Warmup task stopped by user.")
                    break

            # Pick random speaker from active bots
            speaker, speaker_entity, speaker_orig_idx = random.choice(active_bots)
            text = random.choice(phrases)
            
            try:
                await self._human_typing(speaker, speaker_entity)
                
                # Decide if it's a reply
                reply_to = last_msg_id if (last_msg_id and random.random() < 0.4) else None
                
                msg = await speaker.send_message(speaker_entity, text, reply_to=reply_to)
                last_msg_id = msg.id
                
                self.log(0, "INFO", f"Bot #{speaker_orig_idx} sent message.")
                
                # Async reaction task
                asyncio.create_task(self._add_reactions(msg, speaker_entity, speaker_orig_idx))
                
            except errors.FloodWaitError as e:
                self.log(0, "WARNING", f"FloodWait on bot #{speaker_orig_idx}: {e.seconds}s")
                await asyncio.sleep(e.seconds)
            except Exception as e:
                self.log(0, "ERROR", f"Warmup error on bot #{speaker_orig_idx}: {e}")
            
            # Random delay between messages
            await asyncio.sleep(random.uniform(20, 60))

        self.log(0, "SUCCESS", "Warmup session completed.")