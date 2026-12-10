import math
import os
import hmac
import hashlib
import json
import time
import copy
import re
import signal
import threading
import random
import gzip
from collections import deque
from urllib.parse import parse_qsl, quote
from flask import Flask, request, jsonify
from flask_cors import CORS
import requests

TOKEN = os.environ.get('BOT_TOKEN')
if not TOKEN:
    raise ValueError("ОШИБКА: Переменная BOT_TOKEN не найдена на Render!")

WEB_APP_URL = os.environ.get('WEB_APP_URL', 'https://pbakitkan-hash.github.io/New-agme-3/')
TELEGRAM_API_URL = f"https://api.telegram.org/bot{TOKEN}"

# --- ссылки, база игроков (npoint — только для сохранения), промокоды, звёзды ---
NPOINT_URL = os.environ.get('NPOINT_URL', 'https://api.npoint.io/2816c8000051e7c162ec')
OWNER_ID = int(os.environ.get('OWNER_ID', '6638127989'))
NEWS_URL = 'https://t.me/Brainrotscase'
SUPPORT_URL = 'https://t.me/parasras'
PROMO_PROMPT = '🎁 Отправьте бонус-код ответом на это сообщение 👇'
STAR_RATE = 1.5                  # 1 звезда = 1.5 монеты
NEWS_CHAT = '@Brainrotscase'     # канал для проверки подписки (бот должен быть админом канала)
BOT_USERNAME = os.environ.get('BOT_USERNAME', 'Brainrotscase_bot')
SHARE_IMAGE = os.environ.get('SHARE_IMAGE', WEB_APP_URL.rstrip('/') + '/banner.jpg')       # картинка в сообщении для друзей
SHARE_THUMB = os.environ.get('SHARE_THUMB', WEB_APP_URL.rstrip('/') + '/banner_s.jpg')
SHARE_TEXT = "🎁 Получай бесплатный кейс в нашем боте\n\n» Апгрейди брейнрота\n» Забирай бонус\n\n🏆 Заходи в Brainrot Case"
SHARE_COOLDOWN_MS = 12 * 3600 * 1000
BOT_NICK = 'brainrotscase_bot'   # что должно быть в имени игрока для «кейса за ник»
WELCOME_TEXT = "Привет! 🔥\n\nДобро пожаловать в BRAINROT CASE!\nНажми кнопку ниже, чтобы открыть приложение, крутить кейсы и фармить BC!"
DEFAULT_PROMOS = {}            # старые промокоды (Uuu, ADMIN1000) удалены
PROMO_USER_REWARD = 50           # личный промокод игрока: друг получает
PROMO_OWNER_REWARD = 25          # ...а владелец кода получает
SNAP_KEYS = ("score", "energy", "level", "clicks", "freeAt", "nickAt", "subAt", "shareCredits", "refTickets",
             "inv", "ts", "grantSeen", "tkSeen", "shareSeen", "giftSeen", "resetSeen", "clearSeen")

# ---------- защита: лимиты, каталог предметов, чистка данных, пришедших из игры ----------
JUMP_SOFT = float(os.environ.get('JUMP_SOFT', '50000'))                # рост богатства выше этого без объяснения в журнале действий — считается подозрительным
STRIKE_WIN = int(os.environ.get('STRIKE_WIN', '3600'))                   # сек: второе подозрение за это время → заморозка
JUMP_BLOCK = float(os.environ.get('JUMP_BLOCK', '500000'))             # рост богатства за одну отправку, выше которого (и в 20+ раз) — явная подделка
JUMP_RATIO = float(os.environ.get('JUMP_RATIO', '20'))
FREEZE_DELAY = int(os.environ.get('FREEZE_DELAY', '60'))                # через сколько секунд после замечания аккаунт замораживается
FREEZE_PEND = {}                                                         # id игрока -> таймер заморозки (отменяется командой /unban)
MAX_BC = float(os.environ.get('MAX_BC', '2000000'))                     # потолок баланса игрока
UNKNOWN_ITEM_MAX = float(os.environ.get('UNKNOWN_ITEM_MAX', '3000'))     # макс. цена предмета, которого нет в каталоге
INITDATA_MAX_AGE = int(os.environ.get('INITDATA_MAX_AGE', '172800'))     # сколько секунд жив вход из Telegram (0 — не проверять)
BACKUP_HOURS = float(os.environ.get('BACKUP_HOURS', '24'))               # как часто бот сам присылает бэкап владельцу (0 — выключить)
REF_MIN_ACTIONS = 3                    # реферал засчитывается, когда приглашённый сделал столько действий в игре
REF_MIN_AGE_MS = 5 * 60 * 1000         # ...и прошло столько времени с его первого входа
REF_DAILY_MAX = 20                     # не больше стольких рефералов в сутки на одного пригласившего
IMG_RE = re.compile(r'^https://(i\.ibb\.co(?:\.com)?|files\.catbox\.moe)/[^\s"\'<>`\\]{1,250}$')

CATALOG = {   # name -> (цена, иконка, картинка); собрано из index.html — при новых предметах обновить
    'Noobini Pizzanini': (20.0, '🍕', ''),
    'Noobini Santanini': (45.0, '🎅', ''),
    'Skibidi Bot': (120.0, '🤖', ''),
    'Golden Raccoon': (400.0, '👑', ''),
    'Garama': (52.0, '🎁', 'https://i.ibb.co/jvNNf89p/Screenshot-20261013-024819.jpg'),
    'Ketupat Kepat': (27.0, '🍙', 'https://i.ibb.co/fYnY2ZxL/IMG-20261102-132511-666.jpg'),
    'La Grande Combinasion': (14.0, '🎰', ''),
    '67': (12.0, '6️⃣', 'https://i.ibb.co/v6h0f083/IMG-1fe8f16a-7c5e-4fa8-901d-af86fa65153c.jpg'),
    'Los Tralalelitos': (7.0, '🎸', 'https://i.ibb.co/DPd1xTKp/IMG-ba204a7f-f8ea-4180-b6ba-eb1ac1538da4.jpg'),
    'Los Burritos': (4.0, '🌯', 'https://i.ibb.co/20HdNFX7/IMG-1cf33fa7-e466-4873-b3e9-8a330d95c1d9.jpg'),
    'Bobrito Bandito': (25.0, '🦫', ''),
    'Burbaloni Luliloli': (45.0, '🥥', ''),
    'Brr Brr Patapim': (85.0, '🌳', ''),
    'Chimpanzini Bananini': (140.0, '🍌', ''),
    'Bombardiro Crocodilo': (380.0, '✈️', ''),
    'Tralalero Tralala': (1400.0, '🦈', ''),
    'Lirili Larila': (60.0, '🐘', ''),
    'Ballerina Cappuccina': (110.0, '💃', ''),
    'Frigo Camelo': (210.0, '🐪', ''),
    'La Vaca Saturno Saturnita': (360.0, '🐄', ''),
    'Graipuss Medussi': (900.0, '🐙', ''),
    'Los Tralaleritos': (7000.0, '🎸', ''),
    'Tacorillo Crocodillo': (35.0, '🐊', ''),
    'Nachorilla': (110.0, '🦍', ''),
    'Nacho Spyder': (250.0, '🕷️', ''),
    'Burguro And Fryuro': (550.0, '🍔', ''),
    'Los Amigos': (1100.0, '🌵', ''),
    'Sammiggi Trakini': (4500.0, '🚚', ''),
    'Svinina Bombardino': (25.0, '🐖', ''),
    'Bombombini Gusini': (70.0, '🪿', ''),
    'Kaboom Bombini': (600.0, '💥', ''),
    'Atomic Bomba': (2500.0, '☢️', ''),
    'Mega Bomba': (10000.0, '🌋', ''),
    'Tung Tung Tung Sahur': (12.0, '🪵', ''),
    'Cappuccino Assassino': (100.0, '☕', ''),
    'Boneca Ambalabu': (4.0, '🐸', ''),
    'Trulimero Trulicina': (8.0, '🐟', ''),
    'Lucky Case': (150.0, '🍀', ''),
    'La Lucky Combinasion': (50.0, '🎰', ''),
    'Gold Gold Gold': (90.0, '🪙', ''),
    'Cloverat Cerat': (170.0, '🐀', ''),
    'Lucky And Money': (500.0, '💰', ''),
    'Fishini Pescatini': (40.0, '🎣', ''),
    'Orcalero Orcala': (90.0, '🐋', ''),
    'Medusa Gelatini': (180.0, '🪼', ''),
    'Golden Carpini': (400.0, '🐠', ''),
    'Kraken Brainrotini': (10000.0, '🦑', ''),
    'Beezini Honeyini': (30.0, '🐝', ''),
    'Honeyo Bandito': (60.0, '🍯', ''),
    'Waspo Stingatto': (130.0, '🐝', ''),
    'Queen Beelerina': (360.0, '👸', ''),
    'Hive Tralala': (900.0, '🏆', ''),
    'Golden Beezilla': (9000.0, '🌟', ''),
    'Glitchini Bytini': (40.0, '💾', ''),
    'Pixel Phishini': (80.0, '🖥️', ''),
    'Trojan Horsini': (150.0, '🐴', ''),
    'Matrix Cappuccino': (330.0, '☕', ''),
    'Zero-Day Tralala': (800.0, '🦈', ''),
    'Root Admin Sahur': (6000.0, '👑', ''),
    'Lollipopi Sweetini': (14.0, '🍭', ''),
    'Gumdrop Bandito': (30.0, '🍬', ''),
    'Cupcake Assassino': (70.0, '🧁', ''),
    'Donuto Tralala': (160.0, '🍩', ''),
    'Candy Crocodilo': (450.0, '🐊', ''),
    'Sugar Kraken': (4000.0, '🦑', ''),
    'Strawberry Elephant': (48230.0, '🐘', 'https://i.ibb.co/twbVrfzB/IMG-20261102-132436-035.jpg'),
    '10 Coins': (10.0, '🪙', 'https://i.ibb.co/5xg7ZFhY/file-00000000230481f49cf959cac09bc978.png'),
    'Meowl': (22150.0, '🦉', 'https://i.ibb.co/S7J83VDZ/IMG-20261102-132431-952.jpg'),
    'Skibidi Toilet': (17880.0, '🚽', 'https://i.ibb.co/YFgNZfWF/IMG-20261102-132430-107.jpg'),
    'Dragon Cannelloni': (955.0, '🐉', 'https://i.ibb.co/C3zH1Z5T/IMG-4ffa8d88-2812-4b10-8046-131a85bd0a3d.jpg'),
}


CATALOG.update({   # новые предметы из кейсов (декабрь)
    'Fishino Clownino': (2465.0, '🎣', 'https://i.ibb.co.com/gFbkDSYv/IMG-93d09bab-1f52-4086-a2f1-bdac8511b0b3.webp'),
    'Aquatic Base': (25.0, '🎣', 'https://i.ibb.co.com/605DmYhx/81077992-ad14-4ee6-94ba-014bf2eccaed-1.jpg'),
    'Waverider': (44.0, '🎣', 'https://i.ibb.co.com/N2c1wgPv/lv-0-20261124185202.jpg'),
    'Capytano Moby': (111.0, '🎣', 'https://i.ibb.co.com/mVv6L9k3/IMG-81c34fa5-a8de-412f-ba77-62ac832b12dd.jpg'),
    'Venuspino': (435.0, '🎣', 'https://i.ibb.co.com/4RmfWJg6/IMG-d35ec557-f71e-4d42-97d3-1b94c34275ce.webp'),
    'Jelly Moby': (943.0, '🎣', 'https://i.ibb.co.com/9H2cJNbT/IMG-1513dccf-6132-4702-8d58-1a7cbe658f27.jpg'),
    'Candy Slap': (36.0, '🍬', 'https://i.ibb.co.com/gMWrF6fk/lv-0-20261125160739.jpg'),
    'Popcuru And Frizzuru': (90.0, '🍬', 'https://i.ibb.co.com/rRrW6xcK/IMG-e81de8e4-f5b1-4f33-bf50-839e6df0a675.jpg'),
    'Fragrama': (120.0, '🍬', 'https://i.ibb.co.com/qY7Nn7jM/IMG-e475f06b-4b0a-4a45-afe7-ce2e1d2ab8df.jpg'),
    'Pancake And Syrup': (922.0, '🍬', 'https://i.ibb.co.com/0RkpMBDQ/IMG-46d1458c-8fa9-4943-8bf3-6ca9b9741350.jpg'),
    'Quackini Snackini': (222.0, '🍬', 'https://i.ibb.co.com/SXSDG2sR/IMG-d62e84b2-9c77-4953-9ee1-9707ce44eaf0.webp'),
    'Los Tictaks': (48.0, '🎒', 'https://i.ibb.co.com/cKcdpWZv/IMG-e59ed7fc-f3fa-4ee7-a889-94632913d3ee.jpg'),
    'Los Admins': (191.0, '🎒', 'https://i.ibb.co.com/Gf5xhH7Q/IMG-02d4ca92-d02d-46a4-80b9-2b65ca8a8e70.jpg'),
    'Los Hotspositos': (237.0, '🎒', 'https://i.ibb.co.com/HpGvh6wM/IMG-929d7a82-21c3-4a61-80c3-42ab2a21481b.jpg'),
    'Rubrikiko': (101.0, '🎒', 'https://i.ibb.co.com/7JjpW0tc/IMG-703ef024-0bfe-49f3-800d-8ee103ad649d.jpg'),
    'Los Sekolahs': (252.0, '🎒', 'https://i.ibb.co.com/Q3XZ2RLQ/IMG-cecf7b44-8fda-4dc9-b983-cbb8e94f6a39.png'),
    'Sammyni Fattini': (208.0, '🌮', 'https://i.ibb.co.com/Z6KsjNmt/IMG-2b721d37-5064-4f79-ba60-298a6cacf00c.jpg'),
    'Guest 777': (105.0, '💻', 'https://i.ibb.co.com/4RqS3kYj/IMG-b69f7a31-4ea7-4897-974e-8eac7f525766.jpg'),
    'Cash Or Card': (50.0, '💻', 'https://i.ibb.co.com/rKmdwdTr/IMG-d06377bb-61d6-4c73-ae88-e7f80b494fa8.jpg'),
    'John Doe': (60.0, '💻', 'https://i.ibb.co.com/9k4Fqkhx/IMG-c6535179-0fd8-4b4e-9b9e-95ada036b070.jpg'),
    'Los Hackers': (270.0, '💻', 'https://i.ibb.co.com/FqK4VVrD/IMG-1dae66b7-8613-422f-bfea-4e77a2c478f2.jpg'),
    'Grabatron': (737.0, '💻', 'https://i.ibb.co.com/Y7VrbF0S/IMG-9c0361e8-f3bd-44bf-b74f-786205d1dafa.jpg'),
    'Tralaledon': (59.0, '💣', 'https://i.ibb.co.com/QjnH78kK/IMG-e6255b71-8846-48ea-9d20-a7a56e01d6af.jpg'),
    'Rhino Helicopterino': (103.0, '💣', 'https://i.ibb.co.com/SDRX4fjd/IMG-5ccd6659-7e19-4cd1-b34f-8c8d8475c28a.jpg'),
    'Gorillo Subwoofero': (278.0, '💣', 'https://i.ibb.co.com/4nc3Yjwt/IMG-6d694116-d8e8-4cc7-888a-55451969041b.webp'),
    'Duggy Bros': (473.0, '💣', 'https://i.ibb.co.com/TDh1G7Cv/IMG-8f7c42f4-cace-4203-a712-30c1ce6dead7.jpg'),
    'Honey Bear': (37.0, '🐝', 'https://i.ibb.co.com/h1BxNvZd/IMG-eca16b50-45af-4287-bb71-7d31bfdb407d.webp'),
    'Queen Bee': (67.0, '🐝', 'https://i.ibb.co.com/NdsB7rKG/IMG-c52fcbd1-baa9-467e-ac61-3c85eae2b00e.jpg'),
    "S'more Serat": (124.0, '🐝', 'https://i.ibb.co.com/XkGj77Jw/IMG-eaa450cb-d224-4728-a5f9-992b97f53951.webp'),
    'Bearito Cabinito': (235.0, '🐝', 'https://i.ibb.co.com/CpYwNBGf/IMG-5f30d85f-a212-46dd-9217-69f29806de6f.jpg'),
    'Bumbatron': (547.0, '🐝', 'https://i.ibb.co.com/S7yW9j4S/IMG-2768c1da-00c3-435d-823b-7fe816d7c764.webp'),
    'Yetimatic': (122.0, '💰', 'https://i.ibb.co.com/Q7gNby1G/IMG-c752c765-88d7-4c73-8140-9d67b9eab812.jpg'),
    'Fortunu And Cashuru': (204.0, '💰', 'https://i.ibb.co.com/4g1zZyGB/IMG-5d580285-0c68-43e1-9bfb-9d12a7c4ff69.jpg'),
    'Gold And Diamond': (323.0, '💰', 'https://i.ibb.co.com/hvLCcTb/IMG-1fd298d2-a60f-4404-95ab-55bf4c04318a.jpg'),
})
CATALOG_ALT = {   # одно имя — разные цены/картинки в разных кейсах: допустимы все варианты
    'Venuspino': [(435.0, 'https://i.ibb.co.com/4RmfWJg6/IMG-d35ec557-f71e-4d42-97d3-1b94c34275ce.webp'), (421.0, 'https://i.ibb.co.com/przrXt34/IMG-4574951d-bab5-4878-9489-c97bac8d518b.jpg')],
    'Los Admins': [(191.0, 'https://i.ibb.co.com/Gf5xhH7Q/IMG-02d4ca92-d02d-46a4-80b9-2b65ca8a8e70.jpg'), (230.0, 'https://i.ibb.co.com/Lz61xp03/IMG-8de14d5e-f7c5-4bb9-be19-32c258fffc06.jpg')],
    'Rubrikiko': [(101.0, 'https://i.ibb.co.com/7JjpW0tc/IMG-703ef024-0bfe-49f3-800d-8ee103ad649d.jpg'), (202.0, 'https://i.ibb.co.com/4nQDL4Wh/IMG-a1e12c07-bcc6-46ed-8f08-23ccdc958ef3.jpg')],
    'Grabatron': [(737.0, 'https://i.ibb.co.com/Y7VrbF0S/IMG-9c0361e8-f3bd-44bf-b74f-786205d1dafa.jpg'), (747.0, 'https://i.ibb.co.com/gMCkP6Dy/IMG-7596a276-d3d4-4504-be3e-a643c17e6153.jpg')],
    'Duggy Bros': [(473.0, 'https://i.ibb.co.com/TDh1G7Cv/IMG-8f7c42f4-cace-4203-a712-30c1ce6dead7.jpg'), (473.0, 'https://i.ibb.co.com/DP8QKk4Z/IMG-c5e4e5b1-8a63-40e7-acfd-5cc8cdc921a8.jpg')],
}
EXTRA = {}                             # предметы, выданные ботом (админ «выдать»): name -> {"sellPrice", "icon", "img"}


def safe_text(s, n):
    """Короткий безопасный текст: без угловых скобок, кавычек и обратного слэша — такое нельзя вставлять в страницу."""
    return re.sub(r'[<>"`\\]', '', str(s if s is not None else ''))[:n].strip()


def item_info(name):
    c = CATALOG.get(name)
    if c:
        return {"sellPrice": c[0], "icon": c[1], "img": c[2]}
    return EXTRA.get(name)


def canon_item(it, old=None, lenient=False):
    """Предмет из присланного инвентаря -> чистая копия. (None, False) — выбросить; True — предмета нет в каталоге.
    old — что уже лежало у игрока на сервере (старые предметы не выбрасываем); lenient — при загрузке базы ничего не выбрасываем."""
    if not isinstance(it, dict):
        return None, False
    name = safe_text(it.get("name"), 40)
    if not name:
        return None, False
    info = item_info(name)
    if info:
        out = {"name": name, "icon": info["icon"], "sellPrice": info["sellPrice"]}
        if info.get("img"):
            out["img"] = info["img"]
        alts = CATALOG_ALT.get(name)
        if alts:                                   # то же имя с разной ценой в разных кейсах — берём ближайший допустимый вариант
            try:
                sp = float(it.get("sellPrice"))
            except Exception:
                sp = info["sellPrice"]
            im = it.get("img")
            price, img = min(alts, key=lambda a: (abs(a[0] - sp), a[1] != im))
            out["sellPrice"] = price
            if img:
                out["img"] = img
            else:
                out.pop("img", None)
        return out, False
    try:
        p = float(it.get("sellPrice"))
    except Exception:
        return None, False
    if not (0 <= p <= 1e9):
        return None, False
    if p > UNKNOWN_ITEM_MAX and not lenient and not (old and (name, round(p, 2)) in old):
        return None, "forged"                 # новый дорогой предмет вне каталога — подделка
    out = {"name": name, "icon": safe_text(it.get("icon") or "🎁", 8) or "🎁", "sellPrice": round(p, 2)}
    img = it.get("img")
    if isinstance(img, str) and IMG_RE.match(img):
        out["img"] = img
    return out, True


def canon_inv(inv, old_inv=None, lenient=False):
    out, unknown, forged = [], 0, 0
    old = {(i.get("name"), round(float(i.get("sellPrice") or 0), 2)) for i in (old_inv or []) if isinstance(i, dict)} if old_inv else None
    for it in (inv if isinstance(inv, list) else [])[:500]:
        c, u = canon_item(it, old, lenient)
        if c:
            out.append(c)
            unknown += 1 if u else 0
        elif u == "forged":
            forged += 1
    return out, unknown, forged


def inv_value(inv):
    return sum(float(i.get("sellPrice") or 0) for i in (inv or []) if isinstance(i, dict))


def sanitize_snap(snap, rec):
    """Снимок игрока из игры: чистим предметы, ограничиваем числа, не даём откатить таймеры. Возвращает (снимок, странности, явные подделки)."""
    snap, odd, hard = dict(snap), 0, 0
    if "inv" in snap:
        snap["inv"], odd, hard = canon_inv(snap["inv"], rec.get("inv"))
    cap = MAX_BC + max(0.0, float(rec.get("grantT", 0)))        # монеты, выданные ботом (админ, промо, рефералы, оплата), потолок не режут
    if "score" in snap:
        v = snap["score"]
        if v < 0:
            snap["score"] = 0
        elif v > cap:
            snap["score"] = cap
            odd += 1
        else:
            snap["score"] = round(v, 2)
    for k in ("energy", "level", "clicks", "shareCredits", "refTickets"):
        if k in snap:
            snap[k] = max(0, min(1e9, snap[k]))
    if "refTickets" in snap:                                   # билеты выдаёт только бот: больше полученных не бывает (+ небольшой запас)
        snap["refTickets"] = min(snap["refTickets"], rec.get("tkT", 0) + 10)
    if "shareCredits" in snap:
        snap["shareCredits"] = min(snap["shareCredits"], 3)
    for k in ("freeAt", "nickAt", "subAt"):                    # таймер бесплатных кейсов нельзя отмотать назад, пока он идёт
        if k in snap and snap[k] < rec.get(k, 0) and rec.get(k, 0) > now_ms():
            snap[k] = rec[k]
    return snap, odd, hard


def wealth(rec):
    return float(rec.get("score", 0)) + float(rec.get("grantT", 0)) - float(rec.get("grantSeen", 0)) + inv_value(rec.get("inv"))


def wealth_after(rec, snap):
    sc = snap.get("score", rec.get("score", 0))
    gs = snap.get("grantSeen", rec.get("grantSeen", 0))
    inv = snap.get("inv", rec.get("inv"))
    return float(sc) + float(rec.get("grantT", 0)) - float(gs) + inv_value(inv)


# --- лимиты запросов (на игрока и адрес) ---
RATE = {"/api/sync": (90, 60), "/api/poll": (40, 60), "/api/promo": (10, 60), "/api/promo/new": (5, 60), "/api/promo/del": (10, 60),
        "/api/drop": (20, 60), "/api/profile": (30, 60), "/api/check": (20, 60), "/api/invoice": (10, 60), "/api/share": (10, 60),
        "/api/shared": (10, 60), "/api/rk/start": (40, 60), "/api/rk/cash": (40, 60), "/api/rk/state": (400, 60)}
RATE_HITS = {}
rate_lock = threading.Lock()
FAILS = {}                              # неверные промокоды: uid -> время попыток


def rate_ok(uid, path):
    lim = RATE.get(path)
    if not lim:
        return True
    n, w = lim
    t = time.time()
    with rate_lock:
        if len(RATE_HITS) > 20000:
            for k in [k for k, q in RATE_HITS.items() if not q or t - q[-1] > w]:
                del RATE_HITS[k]
        q = RATE_HITS.setdefault((uid, path), deque())
        while q and t - q[0] > w:
            q.popleft()
        if len(q) >= n:
            return False
        q.append(t)
        return True


app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 256 * 1024      # запрос больше 256 КБ отбрасывается
CORS(app)

http = requests.Session()        # одно соединение на все запросы — быстрее
http.mount('https://', requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=30))
known_ids = set()
CHECK = {}                       # кэш проверки подписки (45 сек) — не дёргаем Telegram каждый раз
PREP = {}                        # готовое сообщение для друзей (10 мин) — окно отправки открывается мгновенно

# ---------- ВСЕ данные игроков живут в памяти бота (мгновенно); npoint — только копия на диск ----------
state_lock = threading.RLock()
USERS = {}                       # id -> запись игрока
PROMOS = {}                      # код -> {reward, usedBy, [owner, ownerReward]}
FEED = []                        # общая лента дропов (LIVE)
META = {"closed": False, "mode": "tech", "text": ""}         # сервер закрыт для всех (кроме владельца)
TOP = {}                         # лучший дроп дня
GIVE = {"entries": [], "winner": None, "max": 5000, "min_stars": 50}   # розыгрыш Garama среди пополнивших от 50 ⭐
GARAMA_IMG = "https://i.ibb.co/jvNNf89p/Screenshot-20261013-024819.jpg"
HEALTH_CACHE = {"t": 0.0, "kb": 0}
S = {"loaded": False, "dirty": False, "last_save": 0.0, "empty_seen": False, "feedV": 0}


def now_ms():
    return int(time.time() * 1000)


def mark():
    S["dirty"] = True


LOG_KEEP = int(os.environ.get('LOG_KEEP', '20'))        # сколько последних действий хранить у каждого игрока (видит только владелец)


def add_log(rec, text, delta=0, bal=None, src="g"):
    """Запись в журнал игрока. src: 's' — событие самого бота (промокод, оплата, админ), 'g' — действие из игры."""
    row = {"t": now_ms(), "x": str(text)[:100], "d": round(float(delta or 0), 2), "s": src}
    if bal is not None:
        row["b"] = round(float(bal), 2)
    log = rec.setdefault("log", [])
    log.append(row)
    del log[:-LOG_KEEP]


def migrate(rec):
    """Старые поля (grant/tkAdd/shareAdd/gifts без номера) → накопительные счётчики."""
    g = rec.pop("grant", 0)
    if g:
        rec["grantT"] = round(rec.get("grantT", 0) + g, 2)
    t = rec.pop("tkAdd", 0)
    if t:
        rec["tkT"] = rec.get("tkT", 0) + t
    if rec.pop("shareAdd", 0):
        rec["shareT"] = rec.get("shareT", 0) + 1
    for gift in rec.get("gifts") or []:
        if not gift.get("n"):
            rec["giftN"] = rec.get("giftN", 0) + 1
            gift["n"] = rec["giftN"]
    if rec.get("ref") and "refDone" not in rec:
        rec["refDone"] = True            # реферал из старой версии уже был засчитан
    if isinstance(rec.get("inv"), list):
        rec["inv"] = canon_inv(rec["inv"], lenient=True)[0]     # при загрузке ничего не выбрасываем, только чистим поля
    if isinstance(rec.get("score"), (int, float)):
        rec["score"] = max(0, min(MAX_BC, rec["score"]))
    return rec


def read_npoint():
    r = http.get(NPOINT_URL, timeout=12)
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list):
        raise RuntimeError("npoint вернул не список")
    return data


def save_npoint(arr):
    # npoint обновляет документ методом POST; если не принял — пробуем PUT
    last = None
    for send in (http.post, http.put):
        try:
            r = send(NPOINT_URL, json=arr, timeout=12)
            if r.ok:
                return
            last = r.status_code
        except Exception as e:
            last = e
    raise RuntimeError(f"npoint: запись не удалась ({last})")


# ---------- хранилище ----------
# Если задана переменная MONGO_URI — игроки лежат в MongoDB Atlas, каждый отдельным документом,
# и бот записывает только тех, кто изменился (трафик в десятки раз меньше). Без MONGO_URI — по-старому, через npoint.
MONGO_URI = os.environ.get('MONGO_URI')
DB = None
if MONGO_URI:
    try:
        from pymongo import MongoClient, ReplaceOne
    except ImportError:
        raise ValueError("ОШИБКА: добавь строку pymongo[srv] в requirements.txt")
    DB = MongoClient(MONGO_URI, serverSelectionTimeoutMS=8000, connectTimeoutMS=8000, maxPoolSize=5)[os.environ.get('MONGO_DB', 'brainrot')]

SAVE_EVERY = int(os.environ.get('SAVE_EVERY', '20' if DB is not None else '90'))   # не чаще раза в N секунд
LAST_HASH = {"v": None}          # npoint: хэш всей базы
DOC_HASH = {}                    # Atlas: хэш каждого документа — что уже записано
META_IDS = ("__promos__", "__feed__", "__meta__")
STATE_FLAG = {"set": False}


def doc_json(entry):
    return json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str)


def doc_hash(js):
    return hashlib.md5(js.encode("utf-8")).hexdigest()


def read_mongo():
    """Всё из Atlas в том же виде, в каком раньше отдавал npoint (список записей)."""
    arr = []
    for d in DB["meta"].find({"_id": {"$in": list(META_IDS)}}):
        d.pop("_id", None)
        arr.append(d)
    for d in DB["users"].find():
        d.pop("_id", None)
        arr.append(d)
    return arr


def load_state():
    migrating = False
    if DB is not None:
        data = read_mongo()
        has_users = any(isinstance(e.get("id"), int) for e in data)
        flag = DB["meta"].find_one({"_id": "__state__"})
        STATE_FLAG["set"] = bool(flag)
        if not has_users and not flag:      # первый запуск с Atlas: один раз переносим игроков из npoint
            print("Atlas пуст — переношу игроков из npoint")
            data = read_npoint()
            migrating = True
    else:
        data = read_npoint()
    hashes = {}
    if DB is not None and not migrating:    # запоминаем, что уже лежит в Atlas, чтобы после перезапуска не писать всё заново
        for e in data:
            if isinstance(e, dict) and e.get("id") is not None:
                hashes[e["id"]] = doc_hash(doc_json(e))
    users, promos, feed, meta = {}, None, [], {}
    for e in data:
        if isinstance(e, dict) and e.get("id") == "__promos__":
            promos = e.get("codes") or {}
        elif isinstance(e, dict) and e.get("id") == "__feed__":
            feed = e.get("items") or []
        elif isinstance(e, dict) and e.get("id") == "__meta__":
            meta = e
        elif isinstance(e, dict) and isinstance(e.get("id"), int):
            users[e["id"]] = migrate(e)
    if not users and not S["empty_seen"]:       # пустой ответ может быть сбоем — перепроверим один раз
        S["empty_seen"] = True
        raise RuntimeError("пустая база — перепроверяю")
    with state_lock:
        USERS.clear()
        USERS.update(users)
        PROMOS.clear()
        PROMOS.update(promos if promos is not None else copy.deepcopy(DEFAULT_PROMOS))
        FEED[:] = feed
        META["closed"] = bool(meta.get("closed"))
        META["mode"], META["text"] = meta.get("mode") or "tech", str(meta.get("text") or "")[:300]
        TOP.clear()
        TOP.update(meta.get("top") or {})
        GIVE.update(meta.get("give") or {})
        EXTRA.clear()
        EXTRA.update(meta.get("extra") or {})
        for old in [k for k in PROMOS if k.lower() in ("uuu", "admin1000")]:      # удаляем старые промокоды
            del PROMOS[old]
            promos = None
        DOC_HASH.clear()
        DOC_HASH.update(hashes)
        S["loaded"] = True
        S["dirty"] = promos is None or migrating
    print(f"база загружена ({'Atlas' if DB is not None else 'npoint'}): {len(USERS)} игроков, {len(PROMOS)} промокодов")


def write_ops(coll, keys, ops):
    """Пишет пачку документов; возвращает ID тех, что не записались (если сломалась вся связь — исключение)."""
    if not ops:
        return set()
    try:
        DB[coll].bulk_write(ops, ordered=False)
        return set()
    except Exception as e:
        errs = (getattr(e, "details", None) or {}).get("writeErrors")
        if not errs:
            raise
        return {keys[x["index"]] for x in errs}


def flush_mongo():
    """Записывает в Atlas только изменившиеся документы."""
    with state_lock:
        entries = [("__promos__", {"id": "__promos__", "codes": PROMOS}),
                   ("__feed__", {"id": "__feed__", "items": FEED}),
                   ("__meta__", {"id": "__meta__", "closed": META["closed"], "mode": META["mode"], "text": META["text"], "top": TOP, "give": GIVE, "extra": EXTRA})]
        entries += [(uid, u) for uid, u in USERS.items()]
        dumped = [(k, doc_json(v)) for k, v in entries]      # под замком — только сериализация, быстро
        S["dirty"] = False
    ops_meta, ops_users, keys_meta, keys_users, new_hash = [], [], [], [], {}
    for key, js in dumped:
        h = doc_hash(js)
        if DOC_HASH.get(key) == h:
            continue
        doc = json.loads(js)
        doc["_id"] = key
        if key in META_IDS:
            ops_meta.append(ReplaceOne({"_id": key}, doc, upsert=True))
            keys_meta.append(key)
        else:
            ops_users.append(ReplaceOne({"_id": key}, doc, upsert=True))
            keys_users.append(key)
        new_hash[key] = h
    failed = write_ops("users", keys_users, ops_users) | write_ops("meta", keys_meta, ops_meta)
    for k in failed:                         # не записался только этот документ: остальные считаем записанными
        new_hash.pop(k, None)
        print("документ не записался в Atlas:", k)
    if failed:
        S["dirty"] = True
    if not STATE_FLAG["set"]:                # отметка «перенос сделан»: после неё пустой Atlas больше не заполняется из npoint
        DB["meta"].replace_one({"_id": "__state__"}, {"_id": "__state__", "migrated": True}, upsert=True)
        STATE_FLAG["set"] = True
    DOC_HASH.update(new_hash)
    return len(ops_users) + len(ops_meta) - len(failed)


def flush_now():
    try:
        if DB is not None:
            flush_mongo()
            S["last_save"] = time.time()
            if os.environ.get('WIPE_NPOINT') == '1' and STATE_FLAG["set"] and not S.get("wiped"):
                save_npoint([])              # старая публичная копия базы больше не нужна: Atlas уже всё хранит
                S["wiped"] = True
                print("npoint очищен")
            return
        with state_lock:
            arr = [{"id": "__promos__", "codes": copy.deepcopy(PROMOS)}, {"id": "__feed__", "items": list(FEED)}, {"id": "__meta__", "closed": META["closed"], "mode": META["mode"], "text": META["text"], "top": dict(TOP), "give": GIVE, "extra": EXTRA}] \
                  + [copy.deepcopy(u) for u in USERS.values()]
            S["dirty"] = False
        h = hashlib.md5(json.dumps(arr, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if h == LAST_HASH["v"]:          # ничего не изменилось — ничего не отправляем
            S["last_save"] = time.time()
            return
        save_npoint(arr)
        LAST_HASH["v"] = h
        S["last_save"] = time.time()
    except Exception as e:
        S["dirty"] = True
        S["last_save"] = time.time()     # повтор через SAVE_EVERY секунд, а не каждую секунду
        print("сохранение не удалось, повторю:", e)


def persist_loop():
    while True:
        time.sleep(1)
        try:
            if not S["loaded"]:
                load_state()
            elif S["dirty"] and time.time() - S["last_save"] >= SAVE_EVERY:
                flush_now()          # только если есть изменения; при остановке сервиса сохраняется сразу (SIGTERM)
        except Exception as e:
            print("база:", e)
            time.sleep(1.5)


def find_users(t):
    """Игроки по ID или @нику. Вызывать под state_lock."""
    t = str(t or "").strip()
    if not t:
        return []
    if t.lstrip("-").isdigit():
        u = USERS.get(int(t))
        return [u] if u else []
    low = t.lstrip("@").lower()
    return [u for u in USERS.values() if (u.get("username") or "").lower() == low]


def ban_cmd(chat_id, rest, unban=False):
    """/ban @ник|ID [причина] и /unban @ник|ID — только для владельца."""
    target, _, reason = rest.partition(" ")
    reason = safe_text(reason, 100)
    notify = None
    with state_lock:
        if not target:
            last = sorted((u for u in USERS.values() if isinstance(u.get("id"), int)), key=lambda u: u.get("seen", 0), reverse=True)[:5]
            lst = "\n".join(f"• @{u.get('username')} — {u['id']}" for u in last) or "пока никого"
            msg = ("Укажите игрока: /unban @ник или /unban ID" if unban else "Укажите игрока: /ban @ник причина или /ban ID причина") + f"\n\nПоследние заходившие:\n{lst}"
        elif target.lstrip("-").isdigit() and int(target) == OWNER_ID:
            msg = "Себя банить нельзя."
        else:
            found = find_users(target)
            if not found:
                msg = "Игрок не найден. Проверьте ник или ID."
            elif len(found) > 1:
                msg = "Найдено несколько, укажите ID:\n" + "\n".join(f"• @{u.get('username')} — {u['id']}" for u in found[:10])
            else:
                u = found[0]
                label = f"@{u.get('username')} ({u['id']})"
                if u["id"] == OWNER_ID:
                    msg = "Себя банить нельзя."
                elif unban:
                    pend = FREEZE_PEND.pop(u["id"], None)
                    if pend:
                        pend.cancel()
                        add_log(u, "❄ Заморозка отменена владельцем", 0, src="s")
                        mark()
                    if u.pop("banned", None):
                        add_log(u, "✅ Разбан", 0, src="s")
                        mark()
                        msg = f"✅ {label} разблокирован."
                        notify = (u["id"], "✅ Ваш аккаунт разблокирован.")
                    elif pend:
                        msg = f"❄ Заморозка {label} отменена."
                    else:
                        msg = f"{label} не был заблокирован."
                else:
                    u["banned"] = {"t": now_ms(), "why": reason}
                    add_log(u, "🚫 Бан" + (f": {reason}" if reason else ""), 0, src="s")
                    FEED[:] = [f for f in FEED if f.get("id") != u["id"]]
                    if TOP.get("id") == u["id"]:
                        TOP.clear()
                    mark()
                    msg = f"🚫 {label} заблокирован." + (f" Причина: {reason}" if reason else "")
                    notify = (u["id"], "🚫 Ваш аккаунт заблокирован." + (f" Причина: {reason}" if reason else ""))
    tg("sendMessage", chat_id=chat_id, text=msg)
    if notify:
        tg("sendMessage", chat_id=notify[0], text=notify[1])


def banlist_cmd(chat_id):
    with state_lock:
        rows = [f"• @{u.get('username')} — {u['id']}" + (f" ({u['banned'].get('why')})" if (u.get("banned") or {}).get("why") else "")
                for u in USERS.values() if u.get("banned")]
    tg("sendMessage", chat_id=chat_id, text=("🚫 Заблокированы:\n" + "\n".join(rows[:40])) if rows else "Заблокированных нет.")


# ---------- команды владельца ----------
SAY_PENDING = {"text": None}


def nf(x, sign=False):
    """1999900 -> '1 999 900', без научной записи."""
    t = f"{abs(x):,.2f}".rstrip("0").rstrip(".").replace(",", " ")
    return ("-" if x < 0 else "+" if sign else "") + t


def bal_of(u):
    return round(float(u.get("score", 0)) + float(u.get("grantT", 0)) - float(u.get("grantSeen", 0)), 2)


def pend_of(u):
    """Монеты, выданные ботом, которые игрок ещё не забрал (не заходил в игру после выдачи)."""
    return max(0.0, round(float(u.get("grantT", 0)) - float(u.get("grantSeen", 0)), 2))


def urow(u):
    p = pend_of(u)
    return (f"@{u.get('username')} — {u['id']} • {nf(float(u.get('score', 0)))} BC" + (f" (+{nf(p)} ждёт получения)" if p else "")
            + f" • предметов {len(u.get('inv') or [])}" + (" ⚠" if u.get("sus") else "") + (" 🚫" if u.get("banned") else "") + (" 🔕" if u.get("blocked") else ""))


def one_user(t):
    """Один игрок по @нику/ID или (None, текст ошибки). Вызывать под state_lock."""
    found = find_users(t)
    if not found:
        return None, "Игрок не найден. Проверьте ник или ID."
    if len(found) > 1:
        return None, "Найдено несколько, укажите ID:\n" + "\n".join(f"• @{u.get('username')} — {u['id']}" for u in found[:10])
    return found[0], None


def owner_help(chat_id):
    tg("sendMessage", chat_id=chat_id, text=(
        "🛠 Команды владельца\n\n"
        "/health — состояние бота и базы\n"
        "/sus — подозрительные игроки (⚠)\n"
        "/log ID|@ник — журнал игрока\n"
        "/find текст — найти игрока по нику или ID\n"
        "/top — самые богатые игроки\n"
        "/give @ник|ID сумма — выдать монеты (∞ — триллион, с минусом — забрать), с подтверждением\n"
        "/say текст — рассылка всем игрокам (с подтверждением)\n"
        "/stop — закрыть игру: тех. работы или обновление, с твоим текстом\n"
        "/run — запустить игру снова\n"
        "/ban ID|@ник причина — заблокировать\n"
        "/unban ID|@ник — разблокировать\n"
        "/banlist — список заблокированных\n"
        "/backup — файл с копией базы\n"
        "/help — это сообщение"))


def health_cmd(chat_id):
    with state_lock:
        users = list(USERS.values())
        day = now_ms() - 86400000
        text = ("🩺 Состояние\n"
                f"Хранилище: {'Atlas' if DB is not None else 'npoint'}\n"
                f"Игроков: {len(users)}, за сутки заходили: {sum(1 for u in users if u.get('seen', 0) > day)}\n"
                f"Подозрительных ⚠: {sum(1 for u in users if u.get('sus'))}, заблокировано: {sum(1 for u in users if u.get('banned'))}\n"
                f"Не сохранено: {'да' if S['dirty'] else 'нет'}, последнее сохранение: "
                + (f"{int(time.time() - S['last_save'])} сек назад" if S["last_save"] else "ещё не было") + "\n"
                f"Промокодов: {len(PROMOS)}, предметов в ленте: {len(FEED)}")
    tg("sendMessage", chat_id=chat_id, text=text)


def sus_cmd(chat_id):
    with state_lock:
        rows = [f"• {urow(u)} (×{u.get('sus')})" for u in sorted((u for u in USERS.values() if u.get("sus")), key=lambda u: u.get("susT", 0), reverse=True)[:30]]
    tg("sendMessage", chat_id=chat_id, text=("⚠ Подозрительные:\n" + "\n".join(rows)) if rows else "Подозрительных нет.")


def find_cmd(chat_id, rest):
    if not rest:
        tg("sendMessage", chat_id=chat_id, text="Напишите: /find ник или ID")
        return
    low = rest.lstrip("@").lower()
    with state_lock:
        rows = [f"• {urow(u)}" for u in USERS.values() if str(u["id"]) == low or low in (u.get("username") or "").lower()][:15]
    tg("sendMessage", chat_id=chat_id, text=("🔎 Найдено:\n" + "\n".join(rows)) if rows else "Никого не найдено.")


def top_cmd(chat_id):
    with state_lock:
        rows = [f"{i}. {urow(u)}" for i, u in enumerate(sorted((u for u in USERS.values() if isinstance(u.get("id"), int) and not u.get("blocked")), key=wealth, reverse=True)[:10], 1)]
    tg("sendMessage", chat_id=chat_id, text="🏆 Самые богатые (баланс + предметы), без заблокировавших бота:\n" + "\n".join(rows) if rows else "Пока никого.")


def log_cmd(chat_id, rest):
    if not rest:
        tg("sendMessage", chat_id=chat_id, text="Напишите: /log ID или /log @ник")
        return
    with state_lock:
        u, err = one_user(rest.split()[0])
        if err:
            msg = err
        else:
            rows = sorted(u.get("log") or [], key=lambda r: r.get("t", 0), reverse=True)[:LOG_KEEP]
            lines = []
            for r in rows:
                t = time.strftime("%d.%m %H:%M", time.gmtime(r.get("t", 0) / 1000 + 5 * 3600))     # время по Алматы (UTC+5)
                lines.append(f"{t} {r.get('x')}" + (f" ({nf(r.get('d'), True)})" if r.get("d") else ""))
            msg = f"📜 {urow(u)}\n\n" + ("\n".join(lines) if lines else "журнал пуст")
    tg("sendMessage", chat_id=chat_id, text=msg[:4000])


GIVE_PEND = {}          # ожидающая подтверждения выдача: {"id", "amount", "t"}
INF_WORDS = ("inf", "infinity", "∞", "беск", "бесконечно", "max", "макс")


def give_cmd(chat_id, rest):
    """/give ник|ID сумма|∞ — сначала показывает, что будет сделано, и ждёт нажатия «Подтвердить»."""
    parts = rest.split()
    inf, amount = False, None
    if len(parts) > 1:
        w = parts[1].lower()
        if w in INF_WORDS:
            inf = True
        else:
            try:
                amount = float(w.replace(",", "."))
                if amount != amount or abs(amount) > 1e12 or abs(amount) == float("inf"):
                    amount = None
            except ValueError:
                amount = None
    if len(parts) < 2 or (amount is None and not inf):
        tg("sendMessage", chat_id=chat_id, text="Напишите: /give @ник сумма или /give ID сумма\n∞ вместо суммы — выдать 1 000 000 000 000 BC. С минусом — забрать монеты.")
        return
    kb = None
    with state_lock:
        u, err = one_user(parts[0])
        if err:
            msg = err
        else:
            have = bal_of(u)
            if inf:
                amount = 1e12
            if not amount:
                msg = "Сумма не может быть нулевой."
            else:
                GIVE_PEND.clear()
                GIVE_PEND.update({"id": u["id"], "amount": amount, "t": time.time()})
                msg = (f"Выдать {nf(amount, True)} BC?\nИгрок: @{u.get('username')} (ID {u['id']})\nСейчас в игре: {nf(float(u.get('score', 0)))} BC"
                       + (f", ещё не забрано: {nf(pend_of(u))} BC" if pend_of(u) else ""))
                kb = {"inline_keyboard": [[{"text": "✅ Подтвердить", "callback_data": "giveok", "style": "success"},
                                           {"text": "❌ Отмена", "callback_data": "giveno", "style": "danger"}]]}
    if kb:
        tg("sendMessage", chat_id=chat_id, text=msg, reply_markup=kb)
    else:
        tg("sendMessage", chat_id=chat_id, text=msg)


def give_confirm(chat_id, ok):
    p = dict(GIVE_PEND)
    GIVE_PEND.clear()
    if not ok:
        tg("sendMessage", chat_id=chat_id, text="Выдача отменена.")
        return
    if not p or time.time() - p["t"] > 180:
        tg("sendMessage", chat_id=chat_id, text="Нет ожидающей выдачи (прошло больше 3 минут). Повторите /give.")
        return
    notify = None
    with state_lock:
        u = USERS.get(p["id"])
        if not u:
            msg = "Игрок не найден."
        else:
            amount = p["amount"]
            u["grantT"] = round(u.get("grantT", 0) + amount, 2)
            add_log(u, f"Админ выдал {nf(amount, True)} BC", amount, src="s")
            mark()
            msg = f"✅ {nf(amount, True)} BC → @{u.get('username')} ({u['id']})"
            if amount > 0:
                notify = (u["id"], f"🎁 Вам начислено {nf(amount)} BC")
    tg("sendMessage", chat_id=chat_id, text=msg)
    if notify:
        tg("sendMessage", chat_id=notify[0], text=notify[1])


def mark_blocked(uid, val):
    """Запоминаем, что игрок заблокировал бота (или вернулся). Заблокировавших не показываем в лентах и топах."""
    with state_lock:
        rec = USERS.get(uid)
        if not rec or bool(rec.get("blocked")) == bool(val):
            return
        if val:
            rec["blocked"] = now_ms()
            FEED[:] = [f for f in FEED if f.get("id") != uid]
            if TOP.get("id") == uid:
                TOP.clear()
            S["feedV"] += 1
        else:
            rec.pop("blocked", None)
        mark()


def send_checked(chat_id, text, tries=3):
    """Отправка с разбором причины отказа. Возвращает 'ok' | 'blocked' | 'nostart' | 'limit' | 'other'. При лимите Telegram ждёт и повторяет."""
    why = "other"
    for _ in range(tries):
        r = tg("sendMessage", chat_id=chat_id, text=text) or {}
        if r.get("ok"):
            mark_blocked(chat_id, False)
            return "ok"
        d = (r.get("description") or "").lower()
        if r.get("error_code") == 429:
            time.sleep(min(30, int((r.get("parameters") or {}).get("retry_after", 2)) + 1))
            why = "limit"
            continue
        if "blocked by the user" in d or "deactivated" in d:
            mark_blocked(chat_id, True)
            return "blocked"
        if "chat not found" in d or "can't initiate" in d:
            return "nostart"
        return "other"
    return why


STOP_PEND = {}                                          # владелец нажал «тех. работы/обновление» и мы ждём текст
MODES = {"tech": ("🛠", "Технические работы", "Мы немного чиним игру — загляни чуть позже."),
         "update": ("🔄", "Идёт обновление", "Добавляем новое — скоро вернёмся.")}


def closed_text():
    icon, title, dflt = MODES.get(META["mode"], MODES["tech"])
    return f"{icon} {title}\n\n{META['text'] or dflt}\n\nКогда всё заработает, нажми /start"


def stop_cmd(chat_id):
    state = ("Сейчас: 🔒 закрыто (" + MODES.get(META["mode"], MODES["tech"])[1] + "). Открыть: /run\n\n") if META["closed"] else ""
    kb = {"inline_keyboard": [[{"text": "🛠 Тех. работы", "callback_data": "stop_tech", "style": "primary"},
                               {"text": "🔄 Обновление", "callback_data": "stop_update", "style": "primary"}],
                              [{"text": "❌ Отмена", "callback_data": "stop_no", "style": "danger"}]]}
    tg("sendMessage", chat_id=chat_id, text=state + "Что показать игрокам вместо игры?", reply_markup=kb)


def stop_choose(chat_id, data):
    if data == "stop_no":
        STOP_PEND.clear()
        tg("sendMessage", chat_id=chat_id, text="Отменено, игра работает как раньше.")
        return
    STOP_PEND.clear()
    STOP_PEND.update({"mode": "update" if data == "stop_update" else "tech", "t": time.time()})
    tg("sendMessage", chat_id=chat_id, text="Напишите текст, который увидят игроки на экране (до 300 символов).\nИли отправьте /skip — тогда покажу стандартный.")


def stop_finish(chat_id, text):
    mode = STOP_PEND.get("mode")
    STOP_PEND.clear()
    with state_lock:
        META["closed"], META["mode"], META["text"] = True, mode or "tech", safe_text(text, 300) if text else ""
        mark()
    icon, title, dflt = MODES[META["mode"]]
    tg("sendMessage", chat_id=chat_id, text=f"🔒 Игра закрыта: {icon} {title}\nИгроки увидят: {META['text'] or dflt}\nВнизу у них кнопка «Новости» и подсказка /start.\n\nЗапустить снова: /run")


def run_cmd(chat_id):
    with state_lock:
        was = META["closed"]
        META["closed"], META["text"] = False, ""
        mark()
    tg("sendMessage", chat_id=chat_id, text="🔓 Игра запущена, все снова могут играть." if was else "Игра и так была запущена.")


def say_cmd(chat_id, rest):
    if not rest:
        tg("sendMessage", chat_id=chat_id, text="Напишите: /say текст сообщения\nПотом я покажу его и попрошу подтвердить командой /sayok")
        return
    SAY_PENDING["text"] = rest[:3500]
    with state_lock:
        n = sum(1 for u in USERS.values() if isinstance(u.get("id"), int) and not u.get("banned"))
    tg("sendMessage", chat_id=chat_id, text=f"Будет отправлено {n} игрокам:\n\n{SAY_PENDING['text']}\n\n✅ Отправить — /sayok\n❌ Отмена — /saycancel")


def sayok_cmd(chat_id):
    text = SAY_PENDING["text"]
    if not text:
        tg("sendMessage", chat_id=chat_id, text="Нечего отправлять. Сначала /say текст")
        return
    SAY_PENDING["text"] = None
    with state_lock:
        ids = [u["id"] for u in USERS.values() if isinstance(u.get("id"), int) and not u.get("banned")]
    tg("sendMessage", chat_id=chat_id, text=f"📣 Рассылка пошла: {len(ids)} игрокам.")

    def run():
        res = {"ok": 0, "blocked": 0, "nostart": 0, "limit": 0, "other": 0}
        for i in ids:
            try:
                res[send_checked(i, text)] += 1
            except Exception:
                res["other"] += 1
            time.sleep(0.05)                      # не чаще ~20 сообщений в секунду
        tg("sendMessage", chat_id=chat_id, text=(f"📣 Рассылка закончена. Доставлено: {res['ok']} из {len(ids)}.\n"
                                                 f"🔕 Заблокировали бота: {res['blocked']}\n🙈 Не запускали бота: {res['nostart']}\n"
                                                 f"⏳ Не прошло из-за лимита Telegram: {res['limit']}\n❓ Другая причина: {res['other']}"))
    threading.Thread(target=run, daemon=True).start()


def send_backup(chat_id):
    """Вся база одним обычным файлом (.json) — в личку владельцу."""
    with state_lock:
        arr = [{"id": "__promos__", "codes": copy.deepcopy(PROMOS)}, {"id": "__feed__", "items": list(FEED)},
               {"id": "__meta__", "closed": META["closed"], "mode": META["mode"], "text": META["text"], "top": dict(TOP), "give": copy.deepcopy(GIVE), "extra": copy.deepcopy(EXTRA)}] \
              + [copy.deepcopy(u) for u in USERS.values()]
        n = len(USERS)
    raw = json.dumps(arr, ensure_ascii=False, default=str).encode("utf-8")
    stamp = time.strftime("%Y%m%d_%H%M", time.gmtime())
    r = http.post(f"{TELEGRAM_API_URL}/sendDocument", data={
        "chat_id": chat_id, "caption": f"💾 Бэкап {stamp} UTC: игроков {n}, {len(raw) / 1048576:.1f} МБ"},
        files={"document": (f"backup_{stamp}.json", raw, "application/json")}, timeout=60)
    if not r.ok:
        print("бэкап не отправлен:", r.status_code, r.text[:200])


def backup_loop():
    while BACKUP_HOURS > 0:
        time.sleep(BACKUP_HOURS * 3600)
        try:
            if S["loaded"]:
                send_backup(OWNER_ID)
        except Exception as e:
            print("бэкап:", e)


def wait_loaded(timeout=8.0):
    t = time.time()
    while not S["loaded"] and time.time() - t < timeout:
        time.sleep(0.1)
    return S["loaded"]


def game_url():
    """Ссылка на игру: бот сам передаёт игре свой адрес (?api=...), v= сбрасывает старый кэш."""
    api = os.environ.get('RENDER_EXTERNAL_URL', '')
    if not api:
        return WEB_APP_URL
    sep = '&' if '?' in WEB_APP_URL else '?'
    return f"{WEB_APP_URL}{sep}api={quote(api, safe='')}&v=14"


@app.route('/')
def home():
    return "BRAINROT CASE Backend is running!"


@app.route('/ping')
def ping():
    # лёгкий адрес для cron-job: отвечает мгновенно и не трогает базу
    return "pong"


@app.route('/api/health')
def api_health():
    """Открой в браузере https://ТВОЙ-СЕРВИС.onrender.com/api/health — покажет, что работает, а что нет."""
    out = {"bot": "ok", "storage": "mongo" if DB is not None else "npoint", "loaded": S["loaded"], "closed": META["closed"], "mode": META["mode"], "text": META["text"],
           "players": len(USERS), "promos": len(PROMOS), "dirty": S["dirty"], "savedAgo": int(time.time() - S["last_save"]) if S["last_save"] else None, "banner": None}
    if time.time() - HEALTH_CACHE["t"] > 60:                  # подсчёт тяжёлый — не чаще раза в минуту
        with state_lock:
            HEALTH_CACHE["kb"] = round(len(json.dumps(USERS, ensure_ascii=False, default=str).encode("utf-8")) / 1024)    # размер всех игроков, КБ
        HEALTH_CACHE["t"] = time.time()
    out["dbKB"] = HEALTH_CACHE["kb"]
    try:
        out["banner"] = http.get(SHARE_IMAGE, timeout=8).status_code     # 200 = картинка на месте
    except Exception as e:
        out["banner"] = str(e)[:80]
    return jsonify(out)


# ---------- работа с записями игроков ----------
def name_of(user):
    return user.get("username") or user.get("first_name") or "Player"


def get_rec(user):
    """Запись игрока (создаётся, если её нет). Вызывать под state_lock."""
    rec = USERS.get(user["id"])
    if rec is None:
        t = now_ms()
        rec = USERS[user["id"]] = {"id": user["id"], "username": name_of(user), "score": 0, "first": t, "seen": t}
        mark()
    return rec


def compute_inc(rec, seen):
    """Что игрок ещё не забрал: счётчики растут только вверх, игра хранит «забрал до …» — повтор запроса безопасен."""
    seen = seen if isinstance(seen, dict) else {}
    def isn(k):
        try:
            return max(int(seen.get(k) or 0), int(rec.get(k) or 0))
        except Exception:
            return int(rec.get(k) or 0)
    g, t, s, n = rec.get("grantT", 0), rec.get("tkT", 0), rec.get("shareT", 0), rec.get("giftN", 0)
    rs, cs = rec.get("resetT", 0), rec.get("clearT", 0)
    return {"grantT": g, "tkT": t, "shareT": s, "giftN": n, "resetT": rs, "clearT": cs,
            "grant": round(g - float(seen.get("grantSeen") or 0), 2), "tk": t - isn("tkSeen"),
            "share": s > isn("shareSeen"), "reset": rs > isn("resetSeen"), "clear": cs > isn("clearSeen"),
            "gifts": [x for x in (rec.get("gifts") or []) if x.get("n", 0) > isn("giftSeen")]}


def my_promos(uid):
    return [{"code": k, "reward": v.get("reward", 0), "max": v.get("max", 0), "used": len(v.get("usedBy", []))}
            for k, v in PROMOS.items() if v.get("owner") == uid]


def find_code(code):
    """Промокод без учёта регистра."""
    if code in PROMOS:
        return code
    low = code.lower()
    return next((k for k in PROMOS if k.lower() == low), None)


def extras(user, rec, data):
    out = {"refCount": rec.get("refCount", 0), "myPromos": my_promos(user["id"]), "closed": META["closed"], "mode": META["mode"], "text": META["text"], "top": dict(TOP),
           "give": {"count": len(GIVE["entries"]), "max": GIVE["max"], "min": GIVE["min_stars"], "mine": user["id"] in GIVE["entries"], "winner": GIVE.get("winner")}}
    if data.get("feedV") != S["feedV"]:
        out["feed"] = FEED[-20:][::-1]
        out["feedV"] = S["feedV"]
    return out


def clean_snap(s):
    out = {}
    for k in SNAP_KEYS:
        v = (s or {}).get(k)
        if k == "inv":
            if isinstance(v, list) and len(v) <= 500:
                out[k] = v
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e15:
            out[k] = v
    return out


def redeem_code(user, code):
    """Обёртка: не больше 8 неверных кодов за 10 минут (защита от перебора)."""
    uid, t = user["id"], time.time()
    with state_lock:
        q = FAILS.setdefault(uid, deque())
        while q and t - q[0] > 600:
            q.popleft()
        if len(q) >= 8:
            return {"err": "Слишком много неверных попыток — подождите 10 минут"}
    res = _redeem_code(user, code)
    if res.get("err") == "Промокод не найден":
        with state_lock:
            FAILS.setdefault(uid, deque()).append(t)
    return res


def _redeem_code(user, code):
    """Промокод (из игры и из чата): мгновенно, в памяти. Возвращает {"reward": n} или {"err": текст}."""
    uid = user["id"]
    with state_lock:
        key = find_code(code)
        if key is None:
            return {"err": "Промокод не найден"}
        info = PROMOS[key]
        if info.get("owner") == uid:
            return {"err": "Нельзя использовать собственный код"}
        if uid in info.get("usedBy", []):
            return {"err": "Вы уже использовали этот промокод"}
        if info.get("max") and len(info.get("usedBy", [])) >= info["max"]:
            return {"err": "Промокод закончился"}
        rec = get_rec(user)
        rd, day = rec.get("redeemDay") or {}, int(time.time() // 86400)
        if rd.get("d") != day:
            rd = {"d": day, "n": 0}
        if rd["n"] >= 10 and uid != OWNER_ID:
            return {"err": "Лимит промокодов на сегодня исчерпан"}
        rd["n"] += 1
        rec["redeemDay"] = rd
        rec["grantT"] = round(rec.get("grantT", 0) + info["reward"], 2)
        add_log(rec, f"Промокод {key}", info["reward"], src="s")
        info.setdefault("usedBy", []).append(uid)
        owner = USERS.get(info["owner"]) if info.get("owner") else None
        if owner:                      # владельцу промокода — билет (и награда, если она задана)
            owner["grantT"] = round(owner.get("grantT", 0) + info.get("ownerReward", 0), 2)
            owner["tkT"] = owner.get("tkT", 0) + 1
            owner["refCount"] = owner.get("refCount", 0) + 1
            add_log(owner, f"Твой промокод {key} активировали", info.get("ownerReward", 0), src="s")
        mark()
        return {"reward": info["reward"]}


def touch_user(user):
    """Запоминаем любого, кто зашёл."""
    uid = user.get("id")
    if not uid or uid in known_ids or not S["loaded"]:
        return
    with state_lock:
        get_rec(user)
    known_ids.add(uid)


def register_referral(user, payload):
    """/start ref_<id>: засчитываем только совсем нового игрока и только один раз."""
    inviter_id = int(payload.split("_", 1)[1])
    uid = user["id"]
    if inviter_id == uid or not wait_loaded():
        return
    with state_lock:
        inviter = USERS.get(inviter_id)
        if uid in USERS or inviter is None:
            return
        rec = get_rec(user)
        rec["ref"] = inviter_id
        rec["refDone"] = False               # билет пригласившему — когда друг реально начнёт играть (см. maybe_credit_ref)
        mark()
    known_ids.add(uid)
    tg("sendMessage", chat_id=inviter_id,
       text=f"👋 По вашей ссылке пришёл @{name_of(user)}. Билет 🎟️ на реферальный кейс придёт, когда он начнёт играть.")


def maybe_credit_ref(rec):
    """Вызывать под state_lock. Засчитывает реферала, когда приглашённый начал играть. Возвращает (кому, текст) или None."""
    inv_id = rec.get("ref")
    if not inv_id or rec.get("refDone"):
        return None
    if rec.get("txN", 0) < REF_MIN_ACTIONS or now_ms() - rec.get("first", now_ms()) < REF_MIN_AGE_MS:
        return None
    inviter = USERS.get(inv_id)
    if inviter is None:
        rec["refDone"] = True
        return None
    day = int(time.time() // 86400)
    d = inviter.get("refDay") or {}
    if d.get("d") != day:
        d = {"d": day, "n": 0}
    if d["n"] >= REF_DAILY_MAX:
        return None
    d["n"] += 1
    inviter["refDay"] = d
    rec["refDone"] = True
    inviter["tkT"] = inviter.get("tkT", 0) + 1
    inviter["refCount"] = inviter.get("refCount", 0) + 1
    add_log(inviter, f"Реферал @{rec.get('username')} начал играть: билет", 0, src="s")
    mark()
    return inv_id, f"🎉 По вашей ссылке пришёл @{rec.get('username')} и начал играть! Вам начислен 🎟️ билет на реферальный кейс."


def grant_share(user, via_inline):
    """Отправка сообщения друзьям подтверждена: засчитываем, если бесплатный кейс сейчас не на перезарядке."""
    with state_lock:
        rec = get_rec(user)
        t = now_ms()
        if t >= rec.get("freeAt", 0) and t - rec.get("lastShare", 0) >= SHARE_COOLDOWN_MS:
            rec["lastShare"] = t
            if via_inline:               # через игру кредит выдаёт сама игра (в ответе), через inline — копим счётчик
                rec["shareT"] = rec.get("shareT", 0) + 1
            mark()
            return True
        return False


# ---------- проверка подписи Telegram ----------
def verify_init_data(init_data):
    """Возвращает данные пользователя или None."""
    try:
        pairs = dict(parse_qsl(init_data or "", keep_blank_values=True))
        got = pairs.pop("hash", None)
        check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if got and hmac.compare_digest(calc, got):
            if INITDATA_MAX_AGE and abs(time.time() - int(pairs.get("auth_date", 0))) > INITDATA_MAX_AGE:
                return None                      # слишком старый вход: пусть откроют игру заново
            return json.loads(pairs["user"])
    except Exception as e:
        print("initData error:", e)
    return None


def auth():
    """(данные запроса, пользователь, ошибка-ответ)."""
    data = request.get_json(silent=True) or {}
    user = verify_init_data(data.get("initData"))
    if not user:
        return data, None, (jsonify({"error": "unauthorized"}), 403)
    if not S["loaded"]:
        return data, user, (jsonify({"error": "loading"}), 503)
    brec = USERS.get(user["id"])
    if brec and brec.get("banned") and user["id"] != OWNER_ID:
        return data, user, (jsonify({"error": "banned", "banned": True, "reason": (brec["banned"] or {}).get("why", "")}), 403)
    if user["id"] != OWNER_ID and not rate_ok(user["id"], request.path):
        return data, user, (jsonify({"error": "rate"}), 429)
    if META["closed"] and user["id"] != OWNER_ID and request.path not in ("/api/sync", "/api/poll"):
        return data, user, (jsonify({"error": "closed", "closed": True, "mode": META["mode"], "text": META["text"]}), 503)
    return data, user, None


MAXITEM = max([float(v[0]) for v in CATALOG.values()] + [1000.0])
EV_TX = ("Кейс", "Апгрейд", "Ракета: забрал", "Мины: забрал")      # действия, после которых в инвентаре может появиться предмет


def ledger_check(rec, old_w, new_w, data):
    """Рост богатства должен объясняться журналом действий из этой же отправки. Возвращает причину или None."""
    gain = new_w - old_w
    txs = []
    for e in (data.get("tx") or [])[:60]:
        try:
            txs.append((str(e["x"]), float(e["d"])))
        except Exception:
            pass
    strict = RK_STRICT or int(data.get("cv") or 0) >= 2
    if strict:
        okm = max([m for t, m in rec.get("rkOk", []) if now_ms() - t < 180000] + [0.0])
        for x, d in txs:
            mm = re.match(r"Ракета: забрал.*×(\d+(?:\.\d+)?)", x)
            if mm and float(mm.group(1)) > okm + 0.011:
                return f"ракета: забор ×{mm.group(1)} не подтверждён сервером"
    if gain <= JUMP_SOFT:
        return None
    cap = sum(max(d, 0.0) for x, d in txs) + MAXITEM * sum(1 for x, d in txs if x.startswith(EV_TX)) + 5000
    if gain > cap:
        return f"рост {nf(gain)} не объяснён журналом (объяснено ≤ {nf(cap)})"
    return None


def strike(rec, old_w, new_w, why):
    """Подозрение: изменение отклонено (клиент берёт состояние сервера). Первое — предупреждение владельцу; второе за STRIKE_WIN сек — заморозка."""
    t = now_ms()
    rec["strk"] = [x for x in rec.get("strk", []) if t - x < STRIKE_WIN * 1000] + [t]
    uid = rec["id"]
    if len(rec["strk"]) >= 2:
        return start_freeze(rec, old_w, new_w, why)
    rec["sus"], rec["susT"] = rec.get("sus", 0) + 1, t
    add_log(rec, f"🛑 отклонено: {why}; богатство {old_w:.0f} → {new_w:.0f}", new_w - old_w, src="s")
    mark()
    who = f"@{rec.get('username')} ({uid})"
    return [(OWNER_ID, f"⚠ {who}: изменение отклонено — {why}.\nБыло {nf(old_w)}, прислал {nf(new_w)}. Это первое предупреждение; при повторе за час — заморозка.", False)]



def start_freeze(rec, old_w, new_w, why=''):
    """Явная подделка: снимок отклонён, через FREEZE_DELAY сек аккаунт замораживается (отмена — /unban ID). Вызывать под state_lock.
    Возвращает список (chat_id, текст, кнопка) для отправки или None, если заморозка уже идёт."""
    uid = rec["id"]
    if uid in FREEZE_PEND:
        return None
    t = threading.Timer(FREEZE_DELAY, freeze_user, args=(uid,))
    t.daemon = True
    FREEZE_PEND[uid] = t
    t.start()
    rec["sus"], rec["susT"] = rec.get("sus", 0) + 1, now_ms()
    add_log(rec, f"🛑 повторное подозрение ({why}): богатство {old_w:.0f} → {new_w:.0f}, заморозка через {FREEZE_DELAY} сек", new_w - old_w, src="s")
    mark()
    who = f"@{rec.get('username')} ({uid})"
    return [(OWNER_ID, f"🛑 {who}: было {nf(old_w)}, прислал {nf(new_w)} — отклонено.\nЗаморозка через {FREEZE_DELAY} сек. Отменить: /unban {uid}", False),
            (uid, f"⚠ В вашем аккаунте замечены недопустимые изменения баланса или предметов — они отклонены.\n"
                  f"Через {FREEZE_DELAY} сек аккаунт будет заморожен. Если это ошибка, напишите в поддержку.", True)]


def freeze_user(uid):
    with state_lock:
        if FREEZE_PEND.pop(uid, None) is None:
            return                                   # отменили
        rec = USERS.get(uid)
        if not rec or rec.get("banned") or uid == OWNER_ID:
            return
        rec["banned"] = {"t": now_ms(), "why": "подозрение в накрутке"}
        add_log(rec, "🧊 Заморожен: подозрение в накрутке", 0, src="s")
        FEED[:] = [f for f in FEED if f.get("id") != uid]
        if TOP.get("id") == uid:
            TOP.clear()
        mark()
        who = f"@{rec.get('username')} ({uid})"
    tg("sendMessage", chat_id=OWNER_ID, text=f"🧊 {who} заморожен (подозрение в накрутке). Разморозить: /unban {uid}")
    tg("sendMessage", chat_id=uid, text="🧊 Ваш аккаунт заморожен из-за подозрения в накрутке. Напишите в поддержку — разберёмся.",
       reply_markup={"inline_keyboard": [[{"text": "💬 Поддержка", "url": SUPPORT_URL}]]})


# ---------- API для игры (всё в памяти — отвечает за миллисекунды) ----------
@app.route('/api/sync', methods=['POST'])
def api_sync():
    data, user, err = auth()
    if err:
        return err
    snap = clean_snap(data.get("snap"))
    notify = None
    with state_lock:
        rec = get_rec(user)
        rec["username"], rec["seen"] = name_of(user), now_ms()
        snap, odd, hard = sanitize_snap(snap, rec)
        freeze_msgs = None
        out = {"ok": True}
        adopt = False
        if data.get("first"):            # первый вход с этого устройства: берём из базы, если у нас пусто или там свежее
            if rec.get("inv") is not None and (not data.get("hadLocal") or rec.get("ts", 0) > snap.get("ts", 0)):
                adopt = True
                out["adopt"] = True
                out["snap"] = {k: rec[k] for k in SNAP_KEYS if k in rec}
            elif rec.get("inv") is None and rec.get("score", 0) > snap.get("score", 0):
                out["adoptScore"] = rec["score"]      # запись из очень старой версии: был только баланс
                snap.pop("score", None)
        if not adopt and snap:
            if snap.get("resetSeen", 0) < rec.get("resetT", 0):    # админ сбросил баланс, а игра ещё не знает — не затираем сброс
                snap.pop("score", None)
            if snap.get("clearSeen", 0) < rec.get("clearT", 0):
                snap.pop("inv", None)
            if any(rec.get(k) != v for k, v in snap.items()):
                if "score" in snap or "inv" in snap:        # резкий рост богатства — только помечаем для владельца, ничего не откатываем
                    old_w, new_w = wealth(rec), wealth_after(rec, snap)
                    why = ledger_check(rec, old_w, new_w, data)
                    if not why and hard:
                        why = "предметы вне каталога / слишком дорогие"
                    if not why and new_w - old_w > JUMP_BLOCK and new_w > JUMP_RATIO * old_w + 1000:
                        why = "огромный скачок богатства"
                    if why and user["id"] != OWNER_ID and not rec.get("banned"):
                        freeze_msgs = strike(rec, old_w, new_w, why)
                        snap.pop("score", None)
                        snap.pop("inv", None)
                        adopt = True
                        out["adopt"] = True
                        out["snap"] = {k: rec[k] for k in SNAP_KEYS if k in rec}
                    elif (odd or (new_w > 10000 and new_w - old_w > max(3000, 4 * old_w))) and now_ms() - rec.get("susT", 0) > 600000:
                        rec["sus"], rec["susT"] = rec.get("sus", 0) + 1, now_ms()
                        add_log(rec, f"⚠ подозрительно: богатство {old_w:.0f} → {new_w:.0f}" + (" (есть предметы вне каталога/лимит)" if odd else ""), new_w - old_w, src="s")
                rec.update(snap)
                mark()
        have = {(r.get("t"), r.get("x")) for r in rec.get("log") or []}
        added = False
        for e in (data.get("tx") or [])[:60]:      # журнал действий из игры: в игру не возвращается, видит только владелец
            try:
                row = {"t": int(e["t"]), "x": str(e["x"])[:100], "d": round(float(e["d"]), 2), "b": round(float(e["b"]), 2), "s": "g"}
            except Exception:
                continue
            if (row["t"], row["x"]) in have:       # повторная отправка после сбоя связи — не дублируем
                continue
            have.add((row["t"], row["x"]))
            rec.setdefault("log", []).append(row)
            rec["txN"] = rec.get("txN", 0) + 1
            added = True
        if added:
            rec["log"].sort(key=lambda r: r.get("t", 0))
            del rec["log"][:-LOG_KEEP]
            mark()
        notify = maybe_credit_ref(rec)
        out["inc"] = compute_inc(rec, rec if adopt else snap)
        out.update(extras(user, rec, data))
    if notify:
        threading.Thread(target=tg, args=("sendMessage",), kwargs={"chat_id": notify[0], "text": notify[1]}, daemon=True).start()
    for cid, txt, btn in (freeze_msgs or []):
        kw = {"reply_markup": {"inline_keyboard": [[{"text": "💬 Поддержка", "url": SUPPORT_URL}]]}} if btn else {}
        threading.Thread(target=tg, args=("sendMessage",), kwargs=dict(chat_id=cid, text=txt, **kw), daemon=True).start()
    return jsonify(out)


# ---------- РАКЕТА НА СЕРВЕРЕ: когда лопнет, знает только сервер ----------
RK_K = 0.11                  # множитель = exp(RK_K * секунды), как в игре
RK_GRACE = 0.5               # допуск на задержку сети, сек
RK = {}                      # uid -> {"t0", "crash", "dead"}
RK_STRICT = os.environ.get('RK_STRICT', '0') == '1'     # 1 = требовать подтверждённый серверный забор и от старых версий игры


def rk_roll():
    u = random.random()
    return min(200.0, max(1.0, math.floor(95 / (1 - u ** 2.6)) / 100))


def rk_tcrash(c):
    return math.log(c) / RK_K if c > 1 else 0.0


@app.route('/api/rk/start', methods=['POST'])
def api_rk_start():
    data, user, err = auth()
    if err:
        return err
    with state_lock:
        RK[user["id"]] = {"t0": time.time(), "crash": rk_roll(), "dead": False}
        if len(RK) > 5000:
            old = time.time() - 600
            for k in [k for k, v in RK.items() if v["t0"] < old]:
                RK.pop(k, None)
    return jsonify({"ok": True})


@app.route('/api/rk/state', methods=['POST'])
def api_rk_state():
    data, user, err = auth()
    if err:
        return err
    with state_lock:
        tk = RK.get(user["id"])
        if not tk:
            return jsonify({"gone": True})
        if tk["dead"] or time.time() - tk["t0"] >= rk_tcrash(tk["crash"]):
            tk["dead"] = True
            RK.pop(user["id"], None)
            return jsonify({"crashed": True, "crashAt": tk["crash"]})
    return jsonify({"crashed": False})


@app.route('/api/rk/cash', methods=['POST'])
def api_rk_cash():
    data, user, err = auth()
    if err:
        return err
    try:
        m = float(data.get("m"))
    except Exception:
        return jsonify({"error": "bad"}), 400
    with state_lock:
        tk = RK.get(user["id"])
        if not tk:
            return jsonify({"gone": True})
        el = time.time() - tk["t0"]
        if tk["dead"] or el > rk_tcrash(tk["crash"]) + RK_GRACE or m > tk["crash"] + 1e-9:
            RK.pop(user["id"], None)
            return jsonify({"crashed": True, "crashAt": tk["crash"]})
        m = max(1.0, min(m, math.exp(RK_K * (el + RK_GRACE)), tk["crash"], 200.0))
        RK.pop(user["id"], None)
        rec = get_rec(user)
        rec.setdefault("rkOk", []).append([now_ms(), round(m, 3)])
        del rec["rkOk"][:-5]
    return jsonify({"ok": True, "m": round(m, 2)})



@app.route('/api/poll', methods=['POST'])
def api_poll():
    data, user, err = auth()
    if err:
        return err
    with state_lock:
        rec = get_rec(user)
        rec["seen"] = now_ms()
        out = {"inc": compute_inc(rec, data.get("seen"))}
        out.update(extras(user, rec, data))
        return jsonify(out)


@app.route('/api/promo', methods=['POST'])
def api_promo():
    data, user, err = auth()
    if err:
        return err
    res = redeem_code(user, str(data.get("code", "")).strip())
    if "err" in res:
        return jsonify(res)
    with state_lock:
        res["inc"] = compute_inc(USERS[user["id"]], data.get("seen"))
    return jsonify(res)


@app.route('/api/promo/new', methods=['POST'])
def api_promo_new():
    """Любой игрок создаёт промокод за свои монеты: монеты × активации спишутся, остаток вернётся при удалении."""
    data, user, err = auth()
    if err:
        return err
    code = str(data.get("code", "")).strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,16}", code):
        return jsonify({"err": "Код: 3–16 символов, латиница и цифры"})
    try:
        reward, mx = round(float(data.get("reward")), 2), int(data.get("max"))
    except Exception:
        return jsonify({"err": "Заполните монеты и число активаций"})
    if not (1 <= reward <= 10000) or not (1 <= mx <= 200):
        return jsonify({"err": "Монеты: 1–10 000, активации: 1–200"})
    cost = round(reward * mx, 2)
    if cost > 50000 and user["id"] != OWNER_ID:
        return jsonify({"err": "Общая сумма промокода не больше 50 000 BC"})
    with state_lock:
        rec = get_rec(user)
        if user["id"] != OWNER_ID:
            if rec.get("txN", 0) < 10 or now_ms() - rec.get("first", now_ms()) < 30 * 60 * 1000:
                return jsonify({"err": "Промокоды можно создавать после 30 минут игры"})
            if now_ms() - rec.get("promoNewT", 0) < 10 * 60 * 1000:
                return jsonify({"err": "Новый промокод — раз в 10 минут"})
        if len(my_promos(user["id"])) >= 5:
            return jsonify({"err": "Не больше 5 своих промокодов"})
        if find_code(code):
            return jsonify({"err": "Такой код уже занят"})
        have = rec.get("score", 0) + rec.get("grantT", 0) - rec.get("grantSeen", 0)
        if have < cost:
            return jsonify({"err": f"Не хватает монет: нужно {cost} BC"})
        rec["grantT"] = round(rec.get("grantT", 0) - cost, 2)
        PROMOS[code] = {"reward": reward, "max": mx, "owner": user["id"], "ownerReward": 0, "usedBy": [], "funded": True}
        rec["promoNewT"] = now_ms()
        mark()
        return jsonify({"ok": True, "inc": compute_inc(rec, data.get("seen")), "myPromos": my_promos(user["id"])})


@app.route('/api/promo/del', methods=['POST'])
def api_promo_del():
    data, user, err = auth()
    if err:
        return err
    with state_lock:
        key = find_code(str(data.get("code", "")).strip())
        info = PROMOS.get(key) if key else None
        if not info or info.get("owner") != user["id"]:
            return jsonify({"err": "Промокод не найден"})
        rec = get_rec(user)
        if info.get("funded"):          # возвращаем монеты за неиспользованные активации
            rec["grantT"] = round(rec.get("grantT", 0) + info.get("reward", 0) * max(0, info.get("max", 0) - len(info.get("usedBy", []))), 2)
        del PROMOS[key]
        mark()
        return jsonify({"ok": True, "inc": compute_inc(rec, data.get("seen")), "myPromos": my_promos(user["id"])})


@app.route('/api/profile', methods=['POST'])
def api_profile():
    """Профиль игрока из ленты LIVE: баланс, брейнроты, история дропов."""
    data, user, err = auth()
    if err:
        return err
    try:
        uid = int(data.get("id"))
    except Exception:
        return jsonify({"err": "Игрок не найден"})
    with state_lock:
        rec = USERS.get(uid)
        if rec is None or (uid != user["id"] and user["id"] != OWNER_ID and uid not in {f.get("id") for f in FEED} and TOP.get("id") != uid):
            return jsonify({"err": "Игрок не найден"})
        inv = rec.get("inv") or []
        return jsonify({"id": uid, "username": rec.get("username"),
                        "balance": round(rec.get("score", 0) + rec.get("grantT", 0) - rec.get("grantSeen", 0), 2),
                        "items": sum(g.get("count", 1) for g in inv),
                        "inv": sorted(inv, key=lambda g: -g.get("sellPrice", 0))[:40], "drops": (rec.get("drops") or [])[:20]})


@app.route('/api/drop', methods=['POST'])
def api_drop():
    """Игрок сообщает о выпавших брейнротах — лента LIVE общая для всех."""
    data, user, err = auth()
    if err:
        return err
    with state_lock:
        rec = get_rec(user)
        for d in (data.get("drops") or [])[:10]:
            try:
                nm = safe_text(d["n"], 40)
                info = item_info(nm)
                if not info:
                    continue                      # предмета нет в каталоге — в общую ленту не пускаем
                m = info.get("img") or (d.get("m") if isinstance(d.get("m"), str) and IMG_RE.match(d["m"]) else "")
                row = {"n": nm, "i": info["icon"], "p": info["sellPrice"], "c": safe_text(d.get("c", ""), 30), "s": safe_text(d.get("s", ""), 40), "m": m, "t": now_ms()}
            except Exception:
                continue
            if not rec.get("blocked"):                # заблокировавших бота в общей ленте и «лучшем дропе» не показываем
                FEED.append({"u": name_of(user), "id": user["id"], **row})
                if not TOP or now_ms() - TOP.get("t", 0) > 86400000 or row["p"] > TOP.get("p", 0):     # лучший дроп за сутки
                    TOP.clear()
                    TOP.update({"u": name_of(user), "id": user["id"], **row})
            rec["drops"] = ([row] + (rec.get("drops") or []))[:30]          # личная история дропов игрока
        del FEED[:-60]
        S["feedV"] += 1
        mark()
    return jsonify({"ok": True})


def owner_only():
    data, user, err = auth()
    if err:
        return data, None, err
    if user["id"] != OWNER_ID:
        return data, None, (jsonify({"error": "forbidden"}), 403)
    return data, user, None


def resolve(t):
    """Игрок по @username или по ID."""
    t = str(t or "").strip()
    if not t:
        return None
    if t.isdigit():
        return USERS.get(int(t))
    low = t.lstrip("@").lower()
    return next((u for u in USERS.values() if (u.get("username") or "").lower() == low), None)


@app.route('/api/admin', methods=['POST'])
def api_admin():
    """Панель владельца: выдать/сбросить/очистить/закрыть сервер/промокоды."""
    data, user, err = owner_only()
    if err:
        return err
    op = data.get("op")
    with state_lock:
        if op == "users":
            rows = []
            for u in USERS.values():
                inv = u.get("inv") or []
                rows.append({"id": u["id"], "username": u.get("username"), "seen": u.get("seen", 0), "sus": u.get("sus", 0), "ban": bool(u.get("banned")),
                             "balance": round(u.get("score", 0), 2), "pend": pend_of(u), "blk": bool(u.get("blocked")),
                             "items": sum(g.get("count", 1) for g in inv), "inv": inv[:6]})
            rows.sort(key=lambda r: r["seen"], reverse=True)
            return jsonify({"users": rows, "total": len(rows), "closed": META["closed"], "mode": META["mode"], "text": META["text"]})
        if op == "promo_list":
            return jsonify({"codes": copy.deepcopy(PROMOS), "closed": META["closed"], "mode": META["mode"], "text": META["text"]})
        if op == "close":
            META["closed"] = not META["closed"]
            META["mode"], META["text"] = "tech", ""
            mark()
            return jsonify({"log": "сервер закрыт для всех" if META["closed"] else "сервер открыт", "closed": META["closed"], "mode": META["mode"], "text": META["text"]})
        if op == "clearall":
            for r in USERS.values():
                r["clearT"], r["inv"] = r.get("clearT", 0) + 1, []
            mark()
            return jsonify({"log": f"брейнроты очищены у всех ({len(USERS)})"})
        if op == "resetall":
            for r in USERS.values():
                r["resetT"], r["score"] = r.get("resetT", 0) + 1, 0
            mark()
            return jsonify({"log": f"баланс сброшен у всех ({len(USERS)})"})
        if op in ("promo_create", "promo_delete", "promo_keep"):
            code = str(data.get("code", "")).strip()
            if op == "promo_create":
                try:
                    reward, mx = float(data.get("reward")), int(data.get("max") or 0)
                except Exception:
                    return jsonify({"err": "Заполните код и монеты"})
                if not re.fullmatch(r"[A-Za-z0-9]{3,16}", code) or reward <= 0:
                    return jsonify({"err": "Код: 3–16 символов (a-z, 0-9), монеты больше нуля"})
                PROMOS[code] = {"reward": reward, "max": max(0, mx), "usedBy": []}
                log = f"промо {code}: {reward} BC × {mx or '∞'}"
            elif op == "promo_delete":
                PROMOS.pop(find_code(code) or code, None)
                log = f"промо {code} удалён"
            else:
                keep = find_code(code) if code else (next(iter(PROMOS), None))
                if keep is None:
                    return jsonify({"err": "Такого промокода нет"})
                PROMOS.clear()
                PROMOS[keep] = {"reward": 0, "usedBy": []} if keep not in PROMOS else PROMOS[keep]
                log = f"остался только {keep}"
            mark()
            return jsonify({"log": log, "codes": copy.deepcopy(PROMOS)})
        if op == "draw":
            pool = [u for u in GIVE["entries"] if u in USERS and not USERS[u].get("banned")]
            if not pool:
                return jsonify({"err": "В розыгрыше пока нет участников"})
            wid = random.choice(pool)
            rec = USERS[wid]
            rec["giftN"] = rec.get("giftN", 0) + 1
            rec["gifts"] = ((rec.get("gifts") or []) + [{"n": rec["giftN"], "name": "Garama", "icon": "🎁", "img": GARAMA_IMG, "sellPrice": 52, "count": 1}])[-50:]
            add_log(rec, "Розыгрыш: выиграл Garama", 0, src="s")
            GIVE["winner"] = {"name": rec.get("username"), "id": wid, "t": now_ms(), "of": len(pool)}
            GIVE["entries"] = []
            mark()
            tg("sendMessage", chat_id=wid, text="🎉 Вы выиграли Garama в розыгрыше! Она уже в вашем инвентаре.")
            return jsonify({"log": f"победитель @{rec.get('username')} из {len(pool)} участников"})
        rec = resolve(data.get("target"))
        if rec is None:
            return jsonify({"err": "Игрок не найден (он должен хотя бы раз открыть игру)"})
        who = "@" + (rec.get("username") or str(rec["id"]))
        if op == "log":                  # журнал игрока — только владельцу (при жалобе)
            rows = sorted(rec.get("log") or [], key=lambda r: r.get("t", 0), reverse=True)[:LOG_KEEP]
            return jsonify({"rows": rows, "who": who, "balance": round(rec.get("score", 0) + rec.get("grantT", 0) - rec.get("grantSeen", 0), 2),
                            "log": f"журнал {who}: {len(rows)} записей"})
        if op == "grant":
            try:
                amount = float(data.get("amount"))
            except Exception:
                return jsonify({"err": "Укажите сумму"})
            rec["grantT"] = round(rec.get("grantT", 0) + amount, 2)
            log = f"{amount:+g} BC → {who}"
            add_log(rec, f"Админ выдал {amount:+g} BC", amount, src="s")
        elif op == "reset":
            rec["resetT"], rec["score"] = rec.get("resetT", 0) + 1, 0
            log = f"баланс сброшен → {who}"
            add_log(rec, "Админ сбросил баланс", 0, 0, src="s")
        elif op == "clear":
            rec["clearT"], rec["inv"] = rec.get("clearT", 0) + 1, []
            log = f"брейнроты очищены → {who}"
            add_log(rec, "Админ очистил брейнротов", 0, src="s")
        elif op == "give":
            try:
                qty, price = max(1, min(1000, int(data.get("qty") or 1))), float(data.get("price"))
            except Exception:
                return jsonify({"err": "Неверные данные предмета"})
            gname, gicon = safe_text(data.get("name", ""), 40), safe_text(data.get("icon") or "🎁", 8) or "🎁"
            if not gname:
                return jsonify({"err": "Укажите название предмета"})
            info = item_info(gname)
            if info:                              # предмет из каталога — цена и иконка берутся оттуда
                price, gicon = info["sellPrice"], info["icon"]
            else:
                EXTRA[gname] = {"sellPrice": price, "icon": gicon, "img": ""}
            rec["giftN"] = rec.get("giftN", 0) + 1
            rec["gifts"] = ((rec.get("gifts") or []) + [{"n": rec["giftN"], "name": gname, "icon": gicon,
                                                          "sellPrice": price, "count": qty}])[-50:]
            log = f"{qty}× {gname} → {who}"
            add_log(rec, f"Админ выдал {gname} ×{qty}", 0, src="s")
        else:
            return jsonify({"err": "Неизвестная команда"})
        mark()
        return jsonify({"log": log})


@app.route('/api/invoice', methods=['POST'])
def api_invoice():
    data, user, err = auth()
    if err:
        return err
    try:
        stars = int(data.get("stars", 0))
    except Exception:
        stars = 0
    if not 1 <= stars <= 10000:
        return jsonify({"error": "bad stars"}), 400
    coins = round(stars * STAR_RATE, 2)
    r = http.post(f"{TELEGRAM_API_URL}/createInvoiceLink", json={
        "title": "Пополнение баланса",
        "description": f"{stars} ⭐ = {coins} BC",
        "payload": f"topup_{stars}",
        "currency": "XTR",            # Telegram Stars
        "prices": [{"label": "BC", "amount": stars}],
    }, timeout=10).json()
    if not r.get("ok"):
        return jsonify({"error": r.get("description", "telegram error")}), 502
    return jsonify({"link": r["result"]})


@app.route('/api/check', methods=['POST'])
def api_check():
    data, user, err = auth()
    if err:
        return err
    name = f"{user.get('first_name', '')} {user.get('last_name', '')}".lower()
    sub = None   # None = проверить не удалось (бот не админ канала)
    cached = CHECK.get(user["id"])
    if cached and time.time() - cached[0] < 45:
        sub = cached[1]
    else:
        try:
            m = http.get(f"{TELEGRAM_API_URL}/getChatMember", params={"chat_id": NEWS_CHAT, "user_id": user["id"]}, timeout=6).json()
            if m.get("ok"):
                sub = m["result"]["status"] in ("creator", "administrator", "member", "restricted")
        except Exception as e:
            print("getChatMember error:", e)
        CHECK[user["id"]] = (time.time(), sub)
    touch_user(user)
    return jsonify({"nick": BOT_NICK in name, "sub": sub})


def share_result(uid):
    """Сообщение для друзей: картинка сверху, текст, кнопка входа с реф-ссылкой отправителя."""
    link = f"https://t.me/{BOT_USERNAME}?start=ref_{uid}"
    return {
        "type": "photo", "id": "share",
        "photo_url": SHARE_IMAGE, "thumbnail_url": SHARE_THUMB, "photo_width": 1280, "photo_height": 714,
        "title": "🎁 Бесплатный кейс", "description": "Отправь друзьям и забери кейс",
        "caption": SHARE_TEXT,
        "reply_markup": {"inline_keyboard": [[{"text": "🎁 Забрать бесплатный кейс", "url": link, "style": "success"}]]},
    }


def share_article(uid):
    """Запасной вариант без картинки (если картинка недоступна Telegram)."""
    return {"type": "article", "id": "share", "title": "🎁 Бесплатный кейс", "description": "Отправь друзьям и забери кейс",
            "input_message_content": {"message_text": SHARE_TEXT}, "reply_markup": share_result(uid)["reply_markup"]}


def prepare_message(uid, result):
    return http.post(f"{TELEGRAM_API_URL}/savePreparedInlineMessage", json={
        "user_id": uid, "result": result,
        "allow_user_chats": True, "allow_group_chats": True, "allow_bot_chats": False, "allow_channel_chats": False,
    }, timeout=10).json()


@app.route('/api/share', methods=['POST'])
def api_share():
    """Игра просит подготовить сообщение — потом Telegram показывает «Отправить сообщение» с выбором чата."""
    data, user, err = auth()
    if err:
        return err
    cached = PREP.get(user["id"])
    if cached and time.time() - cached[0] < 600:
        return jsonify({"id": cached[1], "photo": cached[2]})
    photo = True
    r = prepare_message(user["id"], share_result(user["id"]))
    if not r.get("ok"):                      # чаще всего — недоступна картинка: пробуем без неё
        print("savePreparedInlineMessage(photo) failed:", r)
        photo = False
        r = prepare_message(user["id"], share_article(user["id"]))
    if not r.get("ok"):
        print("savePreparedInlineMessage(article) failed:", r)
        return jsonify({"error": r.get("description", "telegram error")}), 502
    PREP[user["id"]] = (time.time(), r["result"]["id"], photo)
    return jsonify({"id": r["result"]["id"], "photo": photo})


@app.route('/api/shared', methods=['POST'])
def api_shared():
    """Telegram сообщил игре, что сообщение отправлено — разрешаем бесплатный кейс (не чаще раза в 12 часов)."""
    data, user, err = auth()
    if err:
        return err
    granted = grant_share(user, via_inline=False)
    with state_lock:
        return jsonify({"granted": granted, "shareT": get_rec(user).get("shareT", 0)})


# ---------- Telegram ----------
def welcome_payload(chat_id):
    if META["closed"] and chat_id != OWNER_ID:        # пока игра закрыта, /start показывает причину и новости
        return {"method": "sendMessage", "chat_id": chat_id, "text": closed_text(),
                "reply_markup": {"inline_keyboard": [[{"text": "📰 Новости", "url": NEWS_URL}]]}}
    keyboard = {
        "inline_keyboard": [
            [
                {
                    "text": "🎮 Играть в BRAINROT CASE",
                    "web_app": {"url": game_url()}
                }
            ],
            [
                {"text": "📰 Новости", "url": NEWS_URL},
                {"text": "💬 Поддержка", "url": SUPPORT_URL}
            ],
            [
                {"text": "🎁 Ввести бонус-код", "callback_data": "promo"}
            ]
        ]
    }
    return {"method": "sendMessage", "chat_id": chat_id, "text": WELCOME_TEXT, "reply_markup": keyboard}


WH_SECRET = hashlib.sha256(("wh:" + TOKEN).encode()).hexdigest()[:40]      # Telegram присылает его в заголовке — чужие запросы отбрасываются


@app.route(f'/{TOKEN}', methods=['POST'])
def webhook():
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WH_SECRET:
        return "forbidden", 403
    update = request.get_json(silent=True) or {}
    if "pre_checkout_query" in update:   # оплата звёздами: подтверждаем счёт прямо в ответе
        return jsonify({"method": "answerPreCheckoutQuery", "pre_checkout_query_id": update["pre_checkout_query"]["id"], "ok": True})
    msg = update.get("message") or {}
    text = (msg.get("text") or "").strip()
    if text and text.split(" ", 1)[0].split("@")[0] == "/start":
        threading.Thread(target=process_update, args=(update, True), daemon=True).start()
        return jsonify(welcome_payload(msg["chat"]["id"]))     # приветствие — прямо в ответе вебхука: самый быстрый путь
    threading.Thread(target=process_update, args=(update, False), daemon=True).start()
    return "OK", 200


def process_update(update, welcomed):
    try:
        if "message" in update:
            on_message(update["message"], welcomed)
            touch_user(update["message"].get("from", {}))
        elif "callback_query" in update:
            on_callback(update["callback_query"])
            touch_user(update["callback_query"].get("from", {}))
        elif "inline_query" in update:
            on_inline_query(update["inline_query"])
        elif "chosen_inline_result" in update:
            on_chosen(update["chosen_inline_result"])
        elif "my_chat_member" in update:
            m = update["my_chat_member"]
            st = (m.get("new_chat_member") or {}).get("status")
            if (m.get("chat") or {}).get("type") == "private" and S["loaded"]:
                if st == "kicked":
                    mark_blocked(m["chat"]["id"], True)
                elif st == "member":
                    mark_blocked(m["chat"]["id"], False)
    except Exception as e:
        print("handler error:", e)


def tg(method, **payload):
    try:
        r = http.post(f"{TELEGRAM_API_URL}/{method}", json=payload, timeout=10)
        try:
            return r.json()
        except Exception:
            return {}
    except Exception as e:
        print("telegram error:", e)
        return None


def ask_promo(chat_id):
    # force_reply: ответ пользователя приходит как reply на это сообщение — работает и после перезапуска сервера
    tg("sendMessage", chat_id=chat_id, text=PROMO_PROMPT,
       reply_markup={"force_reply": True, "input_field_placeholder": "Бонус-код"})


def try_redeem(chat_id, user, code):
    if not wait_loaded():
        return tg("sendMessage", chat_id=chat_id, text="⏳ Бот только проснулся — повторите код через несколько секунд.")
    res = redeem_code(user, code.strip())
    tg("sendMessage", chat_id=chat_id,
       text=f"✅ Бонус-код принят! +{res['reward']} BC. Монеты уже начисляются в игре." if "reward" in res else f"❌ {res['err']}.")


def promo_exists(text):
    with state_lock:
        return text in PROMOS or text.upper() in PROMOS


def on_payment(msg):
    pay = msg["successful_payment"]
    if pay.get("currency") != "XTR" or not wait_loaded():
        return
    user, stars, charge = msg["from"], int(pay["total_amount"]), pay.get("telegram_payment_charge_id")
    coins = round(stars * STAR_RATE, 2)
    with state_lock:
        rec = get_rec(user)
        paid = rec.setdefault("paid", [])
        if charge in paid:        # платёж уже зачислен
            return
        rec["grantT"] = round(rec.get("grantT", 0) + coins, 2)
        add_log(rec, f"Пополнение {stars} ⭐", coins, src="s")
        rec["paid"] = (paid + [charge])[-50:]
        rec["stars"] = rec.get("stars", 0) + stars                 # всего пополнено звёзд
        if rec["stars"] >= GIVE["min_stars"] and user["id"] not in GIVE["entries"] and len(GIVE["entries"]) < GIVE["max"]:
            GIVE["entries"].append(user["id"])                      # участвует в розыгрыше Garama
        mark()
    tg("sendMessage", chat_id=msg["chat"]["id"], text=f"✅ Пополнение: {stars} ⭐ → +{coins} BC. Монеты уже в игре!")


def on_message(msg, welcomed=False):
    if msg.get("successful_payment"):
        try:
            on_payment(msg)
        except Exception as e:
            print("payment error:", e)
        return
    chat_id = msg["chat"]["id"]
    user = msg.get("from", {})
    text = (msg.get("text") or "").strip()
    cmd, _, rest = text.partition(" ")
    cmd = cmd.split("@")[0]
    rest = rest.strip()
    if user.get("id") != OWNER_ID and (USERS.get(user.get("id")) or {}).get("banned"):
        if text:
            tg("sendMessage", chat_id=chat_id, text="🚫 Ваш аккаунт заблокирован.")
        return
    if META["closed"] and user.get("id") != OWNER_ID and cmd != "/start" and text:
        tg("sendMessage", chat_id=chat_id, text=closed_text())      # пока закрыто — на любое сообщение отвечаем причиной
        return
    if user.get("id") == OWNER_ID and STOP_PEND.get("mode") and text and (cmd == "/skip" or not text.startswith("/")):
        if time.time() - STOP_PEND.get("t", 0) < 600:
            stop_finish(chat_id, "" if cmd == "/skip" else text)
            return
        STOP_PEND.clear()
    if cmd == "/start":
        if not welcomed:
            payload = welcome_payload(chat_id)
            payload.pop("method")
            tg("sendMessage", **payload)
        if rest.startswith("ref_"):
            try:
                register_referral(user, rest)
            except Exception as e:
                print("referral error:", e)
    elif cmd == "/promo":
        try_redeem(chat_id, user, rest) if rest else ask_promo(chat_id)
    elif cmd in ("/ban", "/unban") and user.get("id") == OWNER_ID:
        ban_cmd(chat_id, rest, unban=(cmd == "/unban"))
    elif cmd == "/banlist" and user.get("id") == OWNER_ID:
        banlist_cmd(chat_id)
    elif user.get("id") == OWNER_ID and cmd in ("/help", "/health", "/sus", "/find", "/top", "/log", "/give", "/say", "/sayok", "/saycancel", "/stop", "/run"):
        if cmd == "/saycancel":
            SAY_PENDING["text"] = None
            tg("sendMessage", chat_id=chat_id, text="Рассылка отменена.")
        elif not S["loaded"]:
            tg("sendMessage", chat_id=chat_id, text="⏳ База ещё загружается, повторите через минуту.")
        else:
            {"/help": lambda: owner_help(chat_id), "/health": lambda: health_cmd(chat_id), "/sus": lambda: sus_cmd(chat_id),
             "/find": lambda: find_cmd(chat_id, rest), "/top": lambda: top_cmd(chat_id), "/log": lambda: log_cmd(chat_id, rest),
             "/give": lambda: give_cmd(chat_id, rest), "/stop": lambda: stop_cmd(chat_id), "/run": lambda: run_cmd(chat_id), "/say": lambda: say_cmd(chat_id, rest), "/sayok": lambda: sayok_cmd(chat_id)}[cmd]()
    elif cmd == "/backup" and user.get("id") == OWNER_ID:
        if S["loaded"]:
            threading.Thread(target=send_backup, args=(chat_id,), daemon=True).start()
        else:
            tg("sendMessage", chat_id=chat_id, text="⏳ База ещё загружается, повторите через минуту.")
    elif text and not text.startswith("/"):
        replied = PROMO_PROMPT in ((msg.get("reply_to_message") or {}).get("text") or "")
        if replied or (S["loaded"] and promo_exists(text)):     # код можно просто написать боту — без кнопок
            try_redeem(chat_id, user, text)


def on_inline_query(q):
    """Запасной путь: сообщение для друзей через выбор чата в самом Telegram."""
    tg("answerInlineQuery", inline_query_id=q["id"], results=[share_result(q["from"]["id"])], cache_time=0, is_personal=True)


def on_chosen(c):
    if c.get("result_id") != "share" or not wait_loaded():
        return
    user = c["from"]
    ok = grant_share(user, via_inline=True)
    tg("sendMessage", chat_id=user["id"],
       text="✅ Сообщение отправлено! Бесплатный кейс ждёт тебя в игре." if ok
       else "Ты уже получал кейс за отправку — следующий через 12 часов.")


def on_callback(q):
    if META["closed"] and (q.get("from") or {}).get("id") != OWNER_ID:
        tg("answerCallbackQuery", callback_query_id=q["id"], text="🔒 Бот закрыт на тех. работы", show_alert=True)
        try:
            tg("sendMessage", chat_id=q["message"]["chat"]["id"], text=closed_text())
        except Exception:
            pass
        return
    tg("answerCallbackQuery", callback_query_id=q["id"])
    if q.get("data") in ("giveok", "giveno"):
        if (q.get("from") or {}).get("id") == OWNER_ID:
            chat = q["message"]["chat"]["id"]
            tg("editMessageReplyMarkup", chat_id=chat, message_id=q["message"]["message_id"], reply_markup={"inline_keyboard": []})
            give_confirm(chat, q["data"] == "giveok")
        return
    if q.get("data") in ("stop_tech", "stop_update", "stop_no"):
        if (q.get("from") or {}).get("id") == OWNER_ID:
            chat = q["message"]["chat"]["id"]
            tg("editMessageReplyMarkup", chat_id=chat, message_id=q["message"]["message_id"], reply_markup={"inline_keyboard": []})
            stop_choose(chat, q["data"])
        return
    if q.get("data") == "promo":
        ask_promo(q["message"]["chat"]["id"])


def keep_alive():
    """Не даём бесплатному Render засыпать: раз в 10 минут стучимся в свой /ping (вместе с cron-job)."""
    url = os.environ.get('RENDER_EXTERNAL_URL')
    while url:
        time.sleep(600)
        try:
            http.get(f"{url}/ping", timeout=10)
        except Exception:
            pass


def start_background():
    threading.Thread(target=persist_loop, daemon=True).start()
    threading.Thread(target=keep_alive, daemon=True).start()
    threading.Thread(target=backup_loop, daemon=True).start()

    def on_term(*_):          # Render останавливает сервис при обновлении: успеваем сохранить всё из памяти
        if S["loaded"]:
            flush_now()
        os._exit(0)
    try:
        signal.signal(signal.SIGTERM, on_term)
    except Exception:
        pass


if __name__ == '__main__':
    start_background()
    render_url = os.environ.get('RENDER_EXTERNAL_URL')
    if render_url:
        http.post(f"{TELEGRAM_API_URL}/setWebhook", json={
            "url": f"{render_url}/{TOKEN}",
            "secret_token": WH_SECRET,
            "allowed_updates": ["message", "callback_query", "pre_checkout_query", "inline_query", "chosen_inline_result", "my_chat_member"],
        }, timeout=10)
        try:   # кнопка меню чата с ботом тоже открывает игру с адресом бота (?api=...)
            http.post(f"{TELEGRAM_API_URL}/setChatMenuButton", json={"menu_button": {"type": "web_app", "text": "Играть", "web_app": {"url": game_url()}}}, timeout=10)
        except Exception as e:
            print("menu button error:", e)

    port = int(os.environ.get('PORT', 8000))
    try:
        from waitress import serve        # быстрее встроенного сервера Flask (если установлен)
        serve(app, host='0.0.0.0', port=port, threads=16)
    except ImportError:
        app.run(host='0.0.0.0', port=port, threaded=True)
