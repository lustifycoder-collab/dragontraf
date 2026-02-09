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
            try:
                entity = await client.get_entity(chat_link)
                return entity
            except:
                pass
            
            # Try to join
            if "t.me/" in chat_link or "+" in chat_link:
                from telethon.tl.functions.messages import ImportChatInviteRequest
                clean_hash = chat_link.split("/")[-1].replace("+", "").replace("joinchat/", "").strip()
                try:
                    await client(ImportChatInviteRequest(hash=clean_hash))
                except: pass
            else:
                from telethon.tl.functions.channels import JoinChannelRequest
                clean_username = chat_link.split("/")[-1].replace("@", "").strip()
                try:
                    await client(JoinChannelRequest(clean_username))
                except: pass
            
            await asyncio.sleep(2)
            return await client.get_entity(chat_link)
        except Exception:
            return None

    async def _human_typing(self, client, entity):
        try:
            async with client.action(entity, 'typing'):
                await asyncio.sleep(random.uniform(3, 8))
        except:
            await asyncio.sleep(2)

    async def _add_reactions(self, message, entity, current_speaker_index):
        potential_reactors = [c for i, c in enumerate(self.clients) if i != current_speaker_index]
        if not potential_reactors:
            return
        count = random.randint(0, min(2, len(potential_reactors)))
        reactors = random.sample(potential_reactors, count)
        for bot in reactors:
            try:
                await asyncio.sleep(random.uniform(2, 10))
                emoji = random.choice(REACTIONS)
                await bot(functions.messages.SendReactionRequest(
                    peer=entity,
                    msg_id=message.id,
                    reaction=[types.ReactionEmoji(emoticon=emoji)]
                ))
            except Exception:
                pass

    async def run_scenario(self, chat_link, user_folder_path, duration=600, task_id=None, session_maker=None):
        if not self.clients:
            return
        phrases = []
        warm_file = os.path.join(user_folder_path, USER_FILES["warm"])
        if os.path.exists(warm_file):
            with open(warm_file, "r", encoding="utf-8") as f:
                phrases = [line.strip() for line in f if line.strip()]
        if not phrases:
            phrases = ["Всем привет!", "Как дела?", "Работаем?", "Где актив?", "Крипта растет", "Кто тут?", "Доброе утро", "На связи", "Скиньте инфу", "Ждем новостей", "Погнали", "🚀", "🔥"]
            self.log(0, "WARNING", "Warmup file empty. Using default phrases.")
        try:
            main_client = self.clients[0]
            if "t.me" in chat_link or "@" in chat_link:
                entity = await main_client.get_entity(chat_link)
            else:
                entity = await main_client.get_entity(int(chat_link))
        except Exception as e:
            self.log(0, "ERROR", f"Warmup: Can't access chat {chat_link}. {e}")
            return
        end_time = time.time() + duration
        self.log(0, "INFO", f"Warmup initialized. Duration: {duration}s. Chat: {chat_link}")
        last_msg_id = None
        while time.time() < end_time:
            if task_id and session_maker:
                db = session_maker()
                from models import TaskQueue
                t = db.get(TaskQueue, task_id)
                status = t.status if t else 'stopped'
                db.close()
                if status == 'stopped':
                    self.log(0, "WARNING", "Warmup stopped manually.")
                    break
            speaker_idx = random.randrange(len(self.clients))
            speaker = self.clients[speaker_idx]
            text = random.choice(phrases)
            try:
                # Ensure speaker has joined and has their own entity
                speaker_entity = await self._join_chat_if_needed(speaker, chat_link)
                if not speaker_entity:
                    continue

                await self._human_typing(speaker, speaker_entity)
                reply_to = last_msg_id if (last_msg_id and random.random() < 0.3) else None
                msg = await speaker.send_message(speaker_entity, text, reply_to=reply_to)
                last_msg_id = msg.id
                asyncio.create_task(self._add_reactions(msg, speaker_entity, speaker_idx))
            except errors.FloodWaitError as e:
                self.log(0, "WARNING", f"FloodWait on bot #{speaker_idx}: {e.seconds}s")
                await asyncio.sleep(e.seconds)
            except Exception as e:
                self.log(0, "ERROR", f"Warmup error on bot #{speaker_idx}: {e}")
            await asyncio.sleep(random.uniform(15, 45))