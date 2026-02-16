import telebot
from telebot import types
import random
import time
import json
import os
from threading import Timer

# Токен бота
TOKEN = '8019174987:AAFd_qG434htnd94mnCOZfd2ejD0hgTGUJk'
bot = telebot.TeleBot(TOKEN)

# Владелец и канал
OWNER_USERNAME = '@kyniks'
CHANNEL_USERNAME = '@werdoxz_wiinere'

# Файлы для хранения данных
DATA_FILE = 'bot_data.json'
USERNAME_CACHE_FILE = 'username_cache.json'
PROMO_FILE = 'promocodes.json'

# Максимальная ставка
MAX_BET = 1000000
# Таймаут игры в секундах (5 минут)
GAME_TIMEOUT = 300
# Пароль администратора
ADMIN_PASSWORD = '18472843'

# Данные пользователей: {user_id: {'balance': int, 'game': {...}, 'referrals': int, 'referrer': int, 'banned': bool}}
users = {}
# Кэш username -> user_id
username_cache = {}
# Таймеры для игр
game_timers = {}
# Таймеры обновления краш-игры
crash_update_timers = {}
# Множество ID администраторов (в памяти)
admin_users = set()
# Промокоды: {code: {'amount': int, 'uses_left': int, 'created_by': str}}
promocodes = {}

# Коэффициенты для башни (уровень -> множитель)
TOWER_MULTIPLIERS = {
    1: 1.3,
    2: 2.1,
    3: 3.7,
    4: 4.55,
    5: 5.4,
    6: 6.21,
    7: 8.3
}

# Коэффициент для очка
BLACKJACK_MULTIPLIER = 1.87

# Символы для слотов и их веса (для реалистичности, но можно просто равновероятно)
SLOTS_SYMBOLS = ['🍒', '🍋', '🍊', '🍇', '7️⃣', 'BAR']

# Таблица выплат для слотов (комбинация -> множитель)
SLOTS_PAYOUTS = {
    ('BAR', 'BAR', 'BAR'): 10,
    ('7️⃣', '7️⃣', '7️⃣'): 7,
    ('🍇', '🍇', '🍇'): 5,
    ('🍊', '🍊', '🍊'): 3,
    ('🍋', '🍋', '🍋'): 2,
    ('🍒', '🍒', '🍒'): 1.5
    # Два одинаковых - возврат ставки (обрабатывается отдельно)
}

# Загрузка данных из файлов
def load_data():
    global users, username_cache, promocodes
    # Загрузка пользователей
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            users = json.load(f)
            # Конвертируем ключи в строки для единообразия
            users = {str(k): v for k, v in users.items()}
            # Добавляем поле banned, если отсутствует
            for uid in users:
                if 'banned' not in users[uid]:
                    users[uid]['banned'] = False
    
    # Загрузка кэша username'ов
    if os.path.exists(USERNAME_CACHE_FILE):
        with open(USERNAME_CACHE_FILE, 'r', encoding='utf-8') as f:
            username_cache = json.load(f)
    
    # Загрузка промокодов
    if os.path.exists(PROMO_FILE):
        with open(PROMO_FILE, 'r', encoding='utf-8') as f:
            promocodes = json.load(f)

# Сохранение данных в файлы
def save_data():
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(users, f, ensure_ascii=False, indent=2)
    
    with open(USERNAME_CACHE_FILE, 'w', encoding='utf-8') as f:
        json.dump(username_cache, f, ensure_ascii=False, indent=2)
    
    with open(PROMO_FILE, 'w', encoding='utf-8') as f:
        json.dump(promocodes, f, ensure_ascii=False, indent=2)

# Инициализация пользователя
def get_user(user_id):
    user_id = str(user_id)
    if user_id not in users:
        users[user_id] = {'balance': 1000, 'game': None, 'referrals': 0, 'referrer': None, 'banned': False}
        save_data()
    return users[user_id]

# Проверка, не забанен ли пользователь
def is_banned(user_id):
    user = get_user(user_id)
    return user.get('banned', False)

# Проверка, является ли пользователь админом
def is_admin(user_id):
    return str(user_id) in admin_users

# Обновление кэша username'ов
def update_username_cache(user_id, username):
    if username:
        username_cache[username.lower()] = str(user_id)
        save_data()

# Установка таймера на игру
def set_game_timer(user_id):
    user_id = str(user_id)
    # Отменяем предыдущий таймер, если был
    if user_id in game_timers:
        game_timers[user_id].cancel()
        time.sleep(0.1)  # Даём время на остановку
    
    # Создаём новый таймер
    timer = Timer(GAME_TIMEOUT, game_timeout, [user_id])
    timer.daemon = True
    game_timers[user_id] = timer
    timer.start()

def game_timeout(user_id):
    """Функция вызывается при таймауте игры"""
    try:
        user_id = str(user_id)
        # Останавливаем обновления краша, если они есть
        if user_id in crash_update_timers:
            crash_update_timers[user_id].cancel()
            del crash_update_timers[user_id]
        
        if user_id in users and users[user_id]['game'] is not None:
            # Возвращаем ставку при таймауте
            game = users[user_id]['game']
            if 'bet' in game:
                users[user_id]['balance'] += game['bet']
            users[user_id]['game'] = None
            save_data()
            bot.send_message(int(user_id), 
                           "⏰ Время игры истекло. Ставка возвращена.\n"
                           "🔁 Используй меню чтобы начать заново.",
                           reply_markup=main_menu_keyboard())
    except Exception as e:
        print(f"Ошибка при таймауте игры: {e}")

# Клавиатура главного меню
def main_menu_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        types.KeyboardButton('🏰 Башня'),
        types.KeyboardButton('⚫️⚪️ Фишки'),
        types.KeyboardButton('🏀 Мячик'),
        types.KeyboardButton('🎲 X2/X3/X5'),
        types.KeyboardButton('🔫 Русская рулетка'),
        types.KeyboardButton('🃏 Очко (21)'),
        types.KeyboardButton('🚀 Краш'),
        types.KeyboardButton('🎰 Слоты'),          # новая игра
        types.KeyboardButton('🎲 Кости'),           # новая игра
        types.KeyboardButton('💰 Баланс'),
        types.KeyboardButton('👥 Рефералы'),
        types.KeyboardButton('🏆 Топ'),
        types.KeyboardButton('❓ Помощь')
    )
    return markup

# ====================== АДМИН-КОМАНДЫ ======================

@bot.message_handler(commands=['admin'])
def admin_login(message):
    user_id = str(message.from_user.id)
    args = message.text.split()
    
    if len(args) != 2:
        bot.send_message(message.chat.id, "❌ Использование: /admin пароль")
        return
    
    if args[1] == ADMIN_PASSWORD:
        admin_users.add(user_id)
        bot.send_message(message.chat.id, 
                        "🔑✅ Вы вошли в режим администратора!\n\n"
                        "📋 Доступные команды:\n"
                        "➕ /addbalance @username сумма — начислить валюту\n"
                        "🚫 /ban @username — забанить игрока\n"
                        "✅ /unban @username — разбанить\n"
                        "🎟 /createpromo сумма [лимит] — создать промокод\n"
                        "📊 /adminstats — статистика бота\n"
                        "🚪 /admin_exit — выйти из админ-режима")
    else:
        bot.send_message(message.chat.id, "🔑❌ Неверный пароль!")

@bot.message_handler(commands=['admin_exit'])
def admin_exit(message):
    user_id = str(message.from_user.id)
    if user_id in admin_users:
        admin_users.remove(user_id)
        bot.send_message(message.chat.id, "👋 Вы вышли из режима администратора.")
    else:
        bot.send_message(message.chat.id, "❌ Вы не в режиме администратора.")

@bot.message_handler(commands=['addbalance'])
def add_balance(message):
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 3:
            bot.send_message(message.chat.id, "❌ Использование: /addbalance @username сумма")
            return
        
        target_username = parts[1].replace('@', '').lower()
        amount = int(parts[2])
        
        if amount <= 0:
            bot.send_message(message.chat.id, "❌ Сумма должна быть положительной.")
            return
        
        target_user = username_cache.get(target_username)
        if not target_user:
            bot.send_message(message.chat.id, "❌ Пользователь не найден.")
            return
        
        users[target_user]['balance'] += amount
        save_data()
        
        bot.send_message(message.chat.id, f"➕✅ Пользователю @{target_username} начислено {amount} кредитов.")
        try:
            bot.send_message(int(target_user), f"💰 Вам начислено {amount} кредитов администратором.")
        except:
            pass
    except ValueError:
        bot.send_message(message.chat.id, "❌ Сумма должна быть числом.")
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['ban'])
def ban_user(message):
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 2:
            bot.send_message(message.chat.id, "❌ Использование: /ban @username")
            return
        
        target_username = parts[1].replace('@', '').lower()
        target_user = username_cache.get(target_username)
        
        if not target_user:
            bot.send_message(message.chat.id, "❌ Пользователь не найден.")
            return
        
        if target_user == user_id:
            bot.send_message(message.chat.id, "❌ Нельзя забанить самого себя.")
            return
        
        users[target_user]['banned'] = True
        save_data()
        
        bot.send_message(message.chat.id, f"🔨✅ Пользователь @{target_username} забанен.")
        try:
            bot.send_message(int(target_user), "⛔ Вы были забанены администратором.")
        except:
            pass
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['unban'])
def unban_user(message):
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 2:
            bot.send_message(message.chat.id, "❌ Использование: /unban @username")
            return
        
        target_username = parts[1].replace('@', '').lower()
        target_user = username_cache.get(target_username)
        
        if not target_user:
            bot.send_message(message.chat.id, "❌ Пользователь не найден.")
            return
        
        users[target_user]['banned'] = False
        save_data()
        
        bot.send_message(message.chat.id, f"✅ Пользователь @{target_username} разбанен.")
        try:
            bot.send_message(int(target_user), "✅ Вы были разбанены администратором.")
        except:
            pass
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['createpromo'])
def create_promo(message):
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) < 2 or len(parts) > 3:
            bot.send_message(message.chat.id, "❌ Использование: /createpromo сумма [лимит использований]")
            return
        
        amount = int(parts[1])
        if amount <= 0:
            bot.send_message(message.chat.id, "❌ Сумма должна быть положительной.")
            return
        
        limit = int(parts[2]) if len(parts) == 3 else 1
        if limit <= 0:
            bot.send_message(message.chat.id, "❌ Лимит должен быть положительным.")
            return
        
        # Генерируем уникальный код
        import string
        code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
        while code in promocodes:
            code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
        
        promocodes[code] = {
            'amount': amount,
            'uses_left': limit,
            'created_by': user_id
        }
        save_data()
        
        bot.send_message(message.chat.id, 
                        f"🎟✅ Промокод создан!\n"
                        f"🔑 Код: `{code}`\n"
                        f"💰 Сумма: {amount} кредитов\n"
                        f"📦 Лимит использований: {limit}",
                        parse_mode='Markdown')
    except ValueError:
        bot.send_message(message.chat.id, "❌ Сумма и лимит должны быть числами.")
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['promo'])
def use_promo(message):
    user_id = str(message.from_user.id)
    user = get_user(user_id)
    
    if is_banned(user_id):
        bot.send_message(message.chat.id, "⛔ Вы забанены и не можете использовать промокоды.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 2:
            bot.send_message(message.chat.id, "❌ Использование: /promo код")
            return
        
        code = parts[1].upper()
        if code not in promocodes:
            bot.send_message(message.chat.id, "❌ Промокод не найден.")
            return
        
        promo = promocodes[code]
        if promo['uses_left'] <= 0:
            bot.send_message(message.chat.id, "❌ Промокод уже использован.")
            del promocodes[code]
            save_data()
            return
        
        # Начисляем валюту
        user['balance'] += promo['amount']
        promo['uses_left'] -= 1
        
        if promo['uses_left'] == 0:
            del promocodes[code]
        
        save_data()
        
        bot.send_message(message.chat.id, 
                        f"🎁✅ Промокод активирован! Вы получили {promo['amount']} кредитов.\n"
                        f"💰 Новый баланс: {user['balance']}")
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['adminstats'])
def admin_stats(message):
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    total_users = len(users)
    total_balance = sum(u['balance'] for u in users.values())
    active_games = sum(1 for u in users.values() if u['game'] is not None)
    banned_count = sum(1 for u in users.values() if u.get('banned', False))
    total_promos = len(promocodes)
    
    stats = (
        f"📊 **Статистика бота**\n\n"
        f"👥 Всего пользователей: {total_users}\n"
        f"💰 Общий баланс: {total_balance} кредитов\n"
        f"🎮 Активных игр: {active_games}\n"
        f"⛔ Забанено: {banned_count}\n"
        f"🎟 Активных промокодов: {total_promos}"
    )
    bot.send_message(message.chat.id, stats, parse_mode='Markdown')

# ====================== ОСНОВНЫЕ КОМАНДЫ ======================

# Команда /start
@bot.message_handler(commands=['start'])
def start_message(message):
    user_id = str(message.from_user.id)
    
    if is_banned(user_id):
        bot.send_message(message.chat.id, "⛔ Вы забанены и не можете использовать бота.")
        return
    
    args = message.text.split()
    
    # Обновляем кэш username
    if message.from_user.username:
        update_username_cache(message.from_user.id, message.from_user.username)
    
    # Реферальная система
    if len(args) > 1 and args[1].isdigit():
        referrer_id = args[1]
        if referrer_id != user_id:  # Нельзя пригласить самого себя
            user = get_user(user_id)
            if user['referrer'] is None:
                user['referrer'] = referrer_id
                # Начисляем бонус пригласившему
                if referrer_id in users:
                    users[referrer_id]['balance'] += 3000
                    users[referrer_id]['referrals'] += 1
                    try:
                        bot.send_message(int(referrer_id), 
                                       f"🎉 По твоей реферальной ссылке зарегистрировался новый пользователь! +3000 кредитов! 🎁")
                    except:
                        pass
                save_data()
    
    get_user(user_id)
    bot.send_message(
        int(user_id),
        f"👋 Добро пожаловать в игрового бота!\n\n"
        f"👑 Владелец: {OWNER_USERNAME}\n"
        f"📢 Канал: {CHANNEL_USERNAME}\n\n"
        f"💰 Твой текущий баланс: {users[user_id]['balance']} кредитов.\n"
        f"🎮 Выбери игру в меню ниже.",
        reply_markup=main_menu_keyboard()
    )

# Команда /balance
@bot.message_handler(commands=['balance'])
def balance_command(message):
    user_id = str(message.from_user.id)
    
    if is_banned(user_id):
        bot.send_message(message.chat.id, "⛔ Вы забанены.")
        return
    
    user = get_user(user_id)
    bot.send_message(int(user_id), f"💰 Твой баланс: {user['balance']} кредитов.")

# Команда /give (передача валюты)
@bot.message_handler(commands=['give'])
def give_money(message):
    user_id = str(message.from_user.id)
    
    if is_banned(user_id):
        bot.send_message(message.chat.id, "⛔ Вы забанены.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 3:
            bot.send_message(int(user_id), "❌ Использование: /give @username сумма")
            return
        
        target_username = parts[1].replace('@', '').lower()
        amount = int(parts[2])
        
        if amount <= 0:
            bot.send_message(int(user_id), "❌ Сумма должна быть положительной.")
            return
        
        if amount > MAX_BET:
            bot.send_message(int(user_id), f"❌ Максимальная сумма перевода: {MAX_BET}")
            return
        
        # Поиск пользователя по username в кэше
        target_user = username_cache.get(target_username)
        
        if not target_user:
            bot.send_message(int(user_id), "❌ Пользователь не найден или не начинал диалог с ботом.")
            return
        
        if target_user == user_id:
            bot.send_message(int(user_id), "❌ Нельзя перевести средства самому себе.")
            return
        
        user = get_user(user_id)
        if user['balance'] < amount:
            bot.send_message(int(user_id), f"❌ Недостаточно средств. Твой баланс: {user['balance']}")
            return
        
        # Переводим средства
        user['balance'] -= amount
        users[target_user]['balance'] += amount
        save_data()
        
        # Отправляем уведомления
        sender_name = f"@{message.from_user.username}" if message.from_user.username else f"ID {message.from_user.id}"
        bot.send_message(int(user_id), f"✅ Ты перевёл {amount} кредитов пользователю @{target_username} 💸")
        
        try:
            bot.send_message(int(target_user), 
                           f"💰 Тебе перевели {amount} кредитов от {sender_name}\n"
                           f"💰 Текущий баланс: {users[target_user]['balance']}")
        except:
            pass
        
    except ValueError:
        bot.send_message(int(user_id), "❌ Сумма должна быть числом.")
    except Exception as e:
        bot.send_message(int(user_id), f"❌ Ошибка: {e}")

# Команда /top
@bot.message_handler(commands=['top'])
def top_command(message):
    if is_banned(str(message.from_user.id)):
        bot.send_message(message.chat.id, "⛔ Вы забанены.")
        return
    show_top(message.chat.id)

# Команда /cancel для отмены текущей игры
@bot.message_handler(commands=['cancel'])
def cancel_game(message):
    user_id = str(message.from_user.id)
    
    if is_banned(user_id):
        bot.send_message(message.chat.id, "⛔ Вы забанены.")
        return
    
    user = get_user(user_id)
    
    # Останавливаем обновления краша, если они есть
    if user_id in crash_update_timers:
        crash_update_timers[user_id].cancel()
        del crash_update_timers[user_id]
    
    # Отменяем таймер игры
    if user_id in game_timers:
        game_timers[user_id].cancel()
        del game_timers[user_id]
    
    if user['game'] is not None:
        # Возвращаем ставку при отмене, если игра ещё не началась
        if user['game'].get('stage') == 'waiting_bet' and 'bet' in user['game']:
            user['balance'] += user['game']['bet']
        
        user['game'] = None
        save_data()
        bot.send_message(int(user_id), 
                        "🛑 Текущая игра отменена. Ставка возвращена (если была).", 
                        reply_markup=main_menu_keyboard())
    else:
        bot.send_message(int(user_id), "У тебя нет активной игры.")

def show_top(chat_id):
    # Сортируем пользователей по балансу (конвертируем ID в строки для безопасности)
    sorted_users = sorted(
        [(str(k), v) for k, v in users.items()], 
        key=lambda x: x[1]['balance'], 
        reverse=True
    )[:10]
    
    if not sorted_users:
        bot.send_message(chat_id, "Пока нет пользователей в топе.")
        return
    
    text = "🏆 ТОП 10 ПО БАЛАНСУ:\n\n"
    for i, (uid, data) in enumerate(sorted_users, 1):
        try:
            user = bot.get_chat(int(uid))
            name = user.first_name
            if user.username:
                name = f"@{user.username}"
                # Обновляем кэш
                update_username_cache(int(uid), user.username)
        except:
            name = f"ID {uid}"
        
        text += f"{i}. 👤 {name} — 💰 {data['balance']} кредитов\n"
    
    bot.send_message(chat_id, text)

# Функция для генерации случайной карты (значение 2-11 с учётом частот)
def get_card():
    # 2-9: по 1, 10: 4 варианта (10, J, Q, K), 11: 1 (туз)
    values = list(range(2, 10)) + [10]*4 + [11]
    return random.choice(values)

# Функция для подсчёта суммы с учётом туза (упрощённо: туз всегда 11, если перебор, то проигрыш)
def calc_hand(hand):
    return sum(hand)

def hand_to_str(hand):
    cards = []
    for card in hand:
        if card == 11:
            cards.append('Т')
        elif card == 10:
            cards.append('10')
        else:
            cards.append(str(card))
    return ' + '.join(cards)

# ====================== КРАШ ======================
def update_crash(user_id):
    """Обновляет множитель в краш-игре, проверяет взрыв"""
    user_id = str(user_id)
    user = users.get(user_id)
    if not user or user.get('game') is None or user['game'].get('type') != 'crash':
        if user_id in crash_update_timers:
            del crash_update_timers[user_id]
        return
    game = user['game']
    current = game['current_mult']
    crash_point = game['crash_point']
    message_id = game['message_id']
    bet = game['bet']

    # Проверка взрыва
    if current >= crash_point:
        try:
            bot.edit_message_text(
                f"💥 Ракета взорвалась на множителе {current:.2f}x! Ты проиграл {bet} кредитов.\n💰 Баланс: {user['balance']}",
                int(user_id),
                message_id
            )
        except Exception as e:
            print(f"Ошибка при редактировании сообщения о краше: {e}")
        # Очистка
        if user_id in crash_update_timers:
            crash_update_timers[user_id].cancel()
            del crash_update_timers[user_id]
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        user['game'] = None
        save_data()
        return

    # Увеличиваем множитель (2% за шаг)
    new_mult = current * 1.02
    new_mult = round(new_mult, 2)
    game['current_mult'] = new_mult
    save_data()

    # Обновляем сообщение
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🚀 Забрать", callback_data="crash_take"))
    try:
        bot.edit_message_text(
            f"🚀 Краш игра!\n\n💰 Ставка: {bet}\n📈 Текущий множитель: {new_mult:.2f}x\n\nЗабери выигрыш до взрыва!",
            int(user_id),
            message_id,
            reply_markup=markup
        )
    except Exception as e:
        print(f"Ошибка обновления краш: {e}")
        # Если не удалось обновить (сообщение удалено), возвращаем ставку и завершаем
        if user_id in crash_update_timers:
            crash_update_timers[user_id].cancel()
            del crash_update_timers[user_id]
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        user['balance'] += bet
        user['game'] = None
        save_data()
        return

    # Сбрасываем таймаут игры
    set_game_timer(user_id)

    # Запускаем следующий апдейт через 0.3 сек
    timer = Timer(0.3, update_crash, [user_id])
    timer.daemon = True
    crash_update_timers[user_id] = timer
    timer.start()

# ====================== СЛОТЫ ======================
def slots_spin(user_id, game):
    """Генерирует случайную комбинацию и определяет выигрыш"""
    bet = game['bet']
    # Генерируем три случайных символа
    symbols = [random.choice(SLOTS_SYMBOLS) for _ in range(3)]
    combo = tuple(symbols)
    
    # Определяем выигрыш
    if combo in SLOTS_PAYOUTS:
        mult = SLOTS_PAYOUTS[combo]
        win = int(bet * mult)
        result_text = f"🎰 {symbols[0]} | {symbols[1]} | {symbols[2]} 🎰\n\n"
        result_text += f"🎉 Выигрышная комбинация! x{mult}\n💰 Выигрыш: {win} кредитов."
    elif symbols[0] == symbols[1] or symbols[1] == symbols[2] or symbols[0] == symbols[2]:
        # Два одинаковых - возврат ставки
        win = bet
        result_text = f"🎰 {symbols[0]} | {symbols[1]} | {symbols[2]} 🎰\n\n"
        result_text += f"🤝 Два одинаковых! Ставка возвращена.\n💰 Возврат: {bet} кредитов."
    else:
        win = 0
        result_text = f"🎰 {symbols[0]} | {symbols[1]} | {symbols[2]} 🎰\n\n"
        result_text += f"❌ Неудачная комбинация. Ты проиграл {bet} кредитов."
    
    # Обновляем баланс
    if win > 0:
        user = users[user_id]
        user['balance'] += win
        result_text += f"\n💰 Новый баланс: {user['balance']}"
    else:
        result_text += f"\n💰 Баланс: {users[user_id]['balance']}"
    
    return result_text, win

# ====================== КОСТИ ======================
def roll_dice():
    """Возвращает сумму двух кубиков"""
    return random.randint(1, 6) + random.randint(1, 6)

def dice_result(bet, bet_type, chosen_number=None):
    """Определяет результат игры в кости"""
    total = roll_dice()
    win = 0
    if bet_type == 'number':
        if total == chosen_number:
            win = bet * 6
            result = f"🎲 Выпало {total}! Ты угадал число! x6"
        else:
            result = f"🎲 Выпало {total}. Ты не угадал."
    elif bet_type == 'even_odd':
        if chosen_number == 'even' and total % 2 == 0:
            win = bet * 2
            result = f"🎲 Выпало {total} (чётное)! Ты выиграл! x2"
        elif chosen_number == 'odd' and total % 2 == 1:
            win = bet * 2
            result = f"🎲 Выпало {total} (нечётное)! Ты выиграл! x2"
        else:
            result = f"🎲 Выпало {total}. Ты проиграл."
    elif bet_type == 'range':
        if chosen_number == 'over7' and total > 7:
            win = bet * 2
            result = f"🎲 Выпало {total} (больше 7)! Ты выиграл! x2"
        elif chosen_number == 'under7' and total < 7:
            win = bet * 2
            result = f"🎲 Выпало {total} (меньше 7)! Ты выиграл! x2"
        else:
            result = f"🎲 Выпало {total}. Ты проиграл."
    return result, win, total

# ====================== ОБРАБОТКА ТЕКСТА ======================
@bot.message_handler(content_types=['text'])
def handle_text(message):
    user_id = str(message.from_user.id)
    
    if is_banned(user_id):
        bot.send_message(message.chat.id, "⛔ Вы забанены и не можете использовать бота.")
        return
    
    user = get_user(user_id)
    text = message.text
    
    # Обновляем кэш username
    if message.from_user.username:
        update_username_cache(message.from_user.id, message.from_user.username)

    if text == '💰 Баланс':
        bot.send_message(int(user_id), f"💰 Твой баланс: {user['balance']} кредитов.")
    
    elif text == '👥 Рефералы':
        bot_info = bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
        text = f"👥 Твоя реферальная ссылка:\n{ref_link}\n\n"
        text += f"📊 Приглашено друзей: {user['referrals']}\n"
        text += "🎁 За каждого друга ты получаешь +3000 кредитов!"
        bot.send_message(int(user_id), text)
    
    elif text == '🏆 Топ':
        show_top(int(user_id))
    
    elif text == '❓ Помощь':
        help_text = (
            "🕹 **Доступные игры:**\n\n"
            "🏰 **Башня:** выбираешь количество мин (1-4) и открываешь ячейки. "
            "За каждую безопасную ячейку множитель растёт. Можно остановиться и забрать выигрыш.\n\n"
            "⚫️⚪️ **Фишки:** угадай цвет. Шанс 50%, коэффициент x2.\n\n"
            "🏀 **Мячик:** кинь мяч. Попадание — x2.2, промах — проигрыш.\n\n"
            "🎲 **X2/X3/X5:** выбери множитель и испытай удачу!\n"
            "   • x2 — шанс 50%\n"
            "   • x3 — шанс 30%\n"
            "   • x5 — шанс 20%\n\n"
            "🔫 **Русская рулетка:** рискни! Шанс выжить 5/6, множитель x2.135\n\n"
            "🃏 **Очко (21):** игра против бота. Кто ближе к 21, не перебирая. Выигрыш x1.87.\n\n"
            "🚀 **Краш:** ракета взлетает, множитель растёт. Успей забрать выигрыш до взрыва! Макс. x10000.\n\n"
            "🎰 **Слоты:** классический однорукий бандит. Комбинации дают множители до x10.\n\n"
            "🎲 **Кости:** выбери тип ставки (число, чёт/нечет, больше/меньше 7) и испытай удачу.\n\n"
            "💰 **Баланс** — проверить счёт\n"
            "👥 **Рефералы** — получить ссылку для приглашения друзей\n"
            "🏆 **Топ** — лучшие игроки\n\n"
            "💸 **Перевод валюты:** /give @username сумма\n"
            "🚫 **Отмена игры:** /cancel\n"
            "🎟 **Активировать промокод:** /promo код\n\n"
            f"👑 Владелец: {OWNER_USERNAME}\n📢 Канал: {CHANNEL_USERNAME}"
        )
        bot.send_message(int(user_id), help_text, parse_mode='Markdown')
    
    elif text in ['🏰 Башня', '⚫️⚪️ Фишки', '🏀 Мячик', '🎲 X2/X3/X5', '🔫 Русская рулетка', '🃏 Очко (21)', '🚀 Краш', '🎰 Слоты', '🎲 Кости']:
        if user['game'] is not None:
            bot.send_message(int(user_id), "❌ Сначала заверши текущую игру. Используй /cancel для отмены.")
            return
        if user['balance'] <= 0:
            bot.send_message(int(user_id), "❌ У тебя нет средств для игры. Пополни баланс или пригласи друзей.")
            return
        
        # Словарь для соответствия текста кнопки и типа игры
        game_types = {
            '🏰 Башня': 'tower',
            '⚫️⚪️ Фишки': 'color',
            '🏀 Мячик': 'ball',
            '🎲 X2/X3/X5': 'random_x',
            '🔫 Русская рулетка': 'russian_roulette',
            '🃏 Очко (21)': 'blackjack',
            '🚀 Краш': 'crash',
            '🎰 Слоты': 'slots',
            '🎲 Кости': 'dice'
        }
        
        bot.send_message(int(user_id), 
                        "💰 Введите сумму ставки (целое число).\n"
                        f"🔝 Максимальная ставка: {MAX_BET}\n"
                        "🚫 Для отмены введи /cancel:")
        user['game'] = {'type': game_types[text], 'stage': 'waiting_bet'}
        save_data()
        # Устанавливаем таймер на ожидание ставки
        set_game_timer(user_id)
    
    else:
        # Проверяем, не ожидаем ли мы ставку
        if user.get('game') and user['game'].get('stage') == 'waiting_bet':
            try:
                bet = int(text)
                if bet <= 0:
                    bot.send_message(int(user_id), "❌ Ставка должна быть положительной.")
                    return
                if bet > user['balance']:
                    bot.send_message(int(user_id), f"❌ Недостаточно средств. Твой баланс: {user['balance']}.")
                    return
                if bet > MAX_BET:
                    bot.send_message(int(user_id), f"❌ Максимальная ставка: {MAX_BET}")
                    return
                
                user['balance'] -= bet
                user['game']['bet'] = bet
                game_type = user['game']['type']
                
                # Обновляем таймер
                set_game_timer(user_id)
                
                if game_type == 'tower':
                    markup = types.InlineKeyboardMarkup(row_width=2)
                    for i in range(1, 5):
                        markup.add(types.InlineKeyboardButton(f"{i} 💣 мина(ы)", callback_data=f"tower_mines_{i}"))
                    bot.send_message(int(user_id), f"✅ Ставка принята: {bet} кредитов.\n💣 Выбери количество мин:", reply_markup=markup)
                    user['game']['stage'] = 'choosing_mines'
                
                elif game_type == 'color':
                    markup = types.InlineKeyboardMarkup(row_width=2)
                    markup.add(
                        types.InlineKeyboardButton("⚫️ Чёрное", callback_data="color_black"),
                        types.InlineKeyboardButton("⚪️ Белое", callback_data="color_white")
                    )
                    bot.send_message(int(user_id), f"✅ Ставка: {bet} кредитов.\n🎨 Выбери цвет:", reply_markup=markup)
                    user['game']['stage'] = 'playing'
                
                elif game_type == 'ball':
                    markup = types.InlineKeyboardMarkup()
                    markup.add(types.InlineKeyboardButton("🏀 Кинуть мяч", callback_data="ball_throw"))
                    bot.send_message(int(user_id), f"✅ Ставка: {bet} кредитов.\n🏀 Нажми, чтобы кинуть мяч:", reply_markup=markup)
                    user['game']['stage'] = 'playing'
                
                elif game_type == 'random_x':
                    markup = types.InlineKeyboardMarkup(row_width=3)
                    markup.add(
                        types.InlineKeyboardButton("x2 (50%)", callback_data="random_x2"),
                        types.InlineKeyboardButton("x3 (30%)", callback_data="random_x3"),
                        types.InlineKeyboardButton("x5 (20%)", callback_data="random_x5")
                    )
                    bot.send_message(int(user_id), f"✅ Ставка: {bet} кредитов.\n🎲 Выбери множитель:", reply_markup=markup)
                    user['game']['stage'] = 'playing'
                
                elif game_type == 'russian_roulette':
                    markup = types.InlineKeyboardMarkup()
                    markup.add(types.InlineKeyboardButton("🔫 Крутить барабан и стрелять", callback_data="roulette_shoot"))
                    bot.send_message(int(user_id), f"✅ Ставка: {bet} кредитов.\n🔫 Готов рискнуть?", reply_markup=markup)
                    user['game']['stage'] = 'playing'
                
                elif game_type == 'blackjack':
                    player_hand = [get_card(), get_card()]
                    dealer_hand = [get_card(), get_card()]
                    user['game']['player_hand'] = player_hand
                    user['game']['dealer_hand'] = dealer_hand
                    user['game']['stage'] = 'playing_21'
                    save_data()
                    
                    player_sum = calc_hand(player_hand)
                    dealer_visible = dealer_hand[0]
                    markup = types.InlineKeyboardMarkup(row_width=2)
                    markup.add(
                        types.InlineKeyboardButton("🎴 Ещё", callback_data="21_hit"),
                        types.InlineKeyboardButton("🛑 Хватит", callback_data="21_stand")
                    )
                    msg = (f"🃏 **Очко (21)**\n\n"
                           f"💰 Ставка: {bet} кредитов\n"
                           f"👤 Твои карты: {hand_to_str(player_hand)} = **{player_sum}**\n"
                           f"🤵 Карта дилера: {dealer_visible}\n\n"
                           f"Выбери действие:")
                    bot.send_message(int(user_id), msg, reply_markup=markup, parse_mode='Markdown')
                    
                elif game_type == 'crash':
                    crash_point = min(10000, int(1 / random.random()))
                    if crash_point < 1:
                        crash_point = 1
                    user['game']['crash_point'] = crash_point
                    user['game']['current_mult'] = 1.0
                    markup = types.InlineKeyboardMarkup()
                    markup.add(types.InlineKeyboardButton("🚀 Забрать", callback_data="crash_take"))
                    msg = bot.send_message(int(user_id),
                        f"🚀 Краш игра!\n\n💰 Ставка: {bet}\n📈 Текущий множитель: 1.00x\n\nЗабери выигрыш до взрыва!",
                        reply_markup=markup)
                    user['game']['message_id'] = msg.message_id
                    user['game']['stage'] = 'playing_crash'
                    save_data()
                    timer = Timer(0.3, update_crash, [user_id])
                    timer.daemon = True
                    crash_update_timers[user_id] = timer
                    timer.start()
                
                elif game_type == 'slots':
                    markup = types.InlineKeyboardMarkup()
                    markup.add(types.InlineKeyboardButton("🎰 Крутить", callback_data="slots_spin"))
                    bot.send_message(int(user_id), f"✅ Ставка: {bet} кредитов.\n🎰 Нажми, чтобы крутить барабаны:", reply_markup=markup)
                    user['game']['stage'] = 'playing_slots'
                
                elif game_type == 'dice':
                    markup = types.InlineKeyboardMarkup(row_width=2)
                    markup.add(
                        types.InlineKeyboardButton("🔢 Число (x6)", callback_data="dice_type_number"),
                        types.InlineKeyboardButton("🔲 Чёт/Нечет (x2)", callback_data="dice_type_even_odd"),
                        types.InlineKeyboardButton("📈 Больше 7 (x2)", callback_data="dice_type_over7"),
                        types.InlineKeyboardButton("📉 Меньше 7 (x2)", callback_data="dice_type_under7")
                    )
                    bot.send_message(int(user_id), f"✅ Ставка: {bet} кредитов.\n🎲 Выбери тип ставки:", reply_markup=markup)
                    user['game']['stage'] = 'choosing_dice_type'
                
                save_data()
                
            except ValueError:
                bot.send_message(int(user_id), "❌ Введи число.")
        else:
            bot.send_message(int(user_id), "Я тебя не понимаю. Используй меню.")

# ====================== ОБРАБОТКА КНОПОК ======================
@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    user_id = str(call.from_user.id)
    
    if is_banned(user_id):
        bot.answer_callback_query(call.id, "⛔ Вы забанены!")
        return
    
    user = get_user(user_id)
    
    # Обновляем кэш username
    if call.from_user.username:
        update_username_cache(call.from_user.id, call.from_user.username)

    if not user.get('game'):
        bot.answer_callback_query(call.id, "❓ Игра не активна. Начни новую.")
        try:
            bot.edit_message_reply_markup(call.from_user.id, call.message.message_id, reply_markup=None)
        except:
            pass
        return

    game = user['game']
    data = call.data
    
    # Обновляем таймер при любом действии
    set_game_timer(user_id)

    # ===== БАШНЯ =====
    if data.startswith('tower_mines_'):
        if game['type'] != 'tower' or game['stage'] != 'choosing_mines':
            bot.answer_callback_query(call.id, "❌ Ошибка состояния игры.")
            return
        mines = int(data.split('_')[2])
        if mines < 1 or mines > 4:
            bot.answer_callback_query(call.id, "❌ Некорректное количество мин.")
            return
        cells = list(range(1, 8))
        random.shuffle(cells)
        mine_positions = set(cells[:mines])
        safe_positions = set(cells[mines:])
        game['mines'] = list(mine_positions)
        game['safe'] = list(safe_positions)
        game['opened'] = []
        game['steps'] = 0
        game['stage'] = 'playing_tower'
        save_data()
        show_tower_field(call.from_user.id, game)
        bot.answer_callback_query(call.id)

    elif data.startswith('tower_cell_'):
        if game['type'] != 'tower' or game['stage'] != 'playing_tower':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        cell = int(data.split('_')[2])
        if cell in game['opened']:
            bot.answer_callback_query(call.id, "📦 Ячейка уже открыта.")
            return
        if cell in game['mines']:
            bot.edit_message_text(
                f"💥 Ты открыл мину! Ты проиграл {game['bet']} кредитов.\n💰 Баланс: {user['balance']}",
                call.from_user.id,
                call.message.message_id
            )
            if user_id in game_timers:
                game_timers[user_id].cancel()
                del game_timers[user_id]
            user['game'] = None
            save_data()
            bot.answer_callback_query(call.id, "💥 Ты проиграл!")
        else:
            game['opened'].append(cell)
            game['steps'] += 1
            current_mult = TOWER_MULTIPLIERS[game['steps']]
            current_win = int(game['bet'] * current_mult)

            if len(game['opened']) == len(game['safe']):
                user['balance'] += current_win
                bot.edit_message_text(
                    f"🎉 Ты открыл все безопасные ячейки!\n💰 Твой выигрыш: {current_win} кредитов (x{current_mult})\n💰 Новый баланс: {user['balance']}",
                    call.from_user.id,
                    call.message.message_id
                )
                if user_id in game_timers:
                    game_timers[user_id].cancel()
                    del game_timers[user_id]
                user['game'] = None
                save_data()
                bot.answer_callback_query(call.id, "🎉 Ты выиграл!")
            else:
                markup = types.InlineKeyboardMarkup(row_width=2)
                markup.add(
                    types.InlineKeyboardButton("✅ Забрать", callback_data="tower_take"),
                    types.InlineKeyboardButton("🔄 Продолжить", callback_data="tower_continue")
                )
                bot.edit_message_text(
                    f"✅ Ячейка {cell} безопасна!\n📦 Ты открыл {game['steps']} ячеек.\n"
                    f"📈 Текущий множитель: x{current_mult}\n"
                    f"💰 Если остановишься, получишь {current_win} кредитов.",
                    call.from_user.id,
                    call.message.message_id,
                    reply_markup=markup
                )
                save_data()
                bot.answer_callback_query(call.id)

    elif data == 'tower_take':
        if game['type'] != 'tower' or game['stage'] != 'playing_tower':
            bot.answer_callback_query(call.id, "❌ Ошибка.")
            return
        steps = game['steps']
        if steps == 0:
            bot.answer_callback_query(call.id, "📦 Ты ещё не открыл ни одной ячейки.")
            return
        current_mult = TOWER_MULTIPLIERS[steps]
        win = int(game['bet'] * current_mult)
        user['balance'] += win
        bot.edit_message_text(
            f"✅ Ты забрал выигрыш: {win} кредитов (x{current_mult})\n💰 Новый баланс: {user['balance']}",
            call.from_user.id,
            call.message.message_id
        )
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id)

    elif data == 'tower_continue':
        if game['type'] != 'tower' or game['stage'] != 'playing_tower':
            bot.answer_callback_query(call.id, "❌ Ошибка.")
            return
        bot.delete_message(call.from_user.id, call.message.message_id)
        show_tower_field(call.from_user.id, game)
        bot.answer_callback_query(call.id)

    # ===== ЦВЕТ =====
    elif data.startswith('color_'):
        if game['type'] != 'color' or game['stage'] != 'playing':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        bet = game['bet']
        choice = data.split('_')[1]
        result = random.choice(['black', 'white'])
        
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        
        if choice == result:
            win = bet * 2
            user['balance'] += win
            bot.edit_message_text(
                f"🎉 Выпало {'⚫️ чёрное' if result == 'black' else '⚪️ белое'}! Ты угадал!\n"
                f"💰 Ты выиграл {win} кредитов!\n💰 Новый баланс: {user['balance']}",
                call.from_user.id,
                call.message.message_id
            )
        else:
            bot.edit_message_text(
                f"❌ Выпало {'⚫️ чёрное' if result == 'black' else '⚪️ белое'}. Ты проиграл {bet} кредитов.\n"
                f"💰 Баланс: {user['balance']}",
                call.from_user.id,
                call.message.message_id
            )
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id)

    # ===== МЯЧИК =====
    elif data == 'ball_throw':
        if game['type'] != 'ball' or game['stage'] != 'playing':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        bet = game['bet']
        
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        
        if random.random() < 0.5:
            win = int(bet * 2.2)
            user['balance'] += win
            bot.edit_message_text(
                f"🏀 Мяч попал! Ты выиграл {win} кредитов (x2.2)!\n💰 Новый баланс: {user['balance']}",
                call.from_user.id,
                call.message.message_id
            )
        else:
            bot.edit_message_text(
                f"❌ Мяч не попал. Ты проиграл {bet} кредитов.\n💰 Баланс: {user['balance']}",
                call.from_user.id,
                call.message.message_id
            )
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id)

    # ===== X2/X3/X5 =====
    elif data.startswith('random_x'):
        if game['type'] != 'random_x' or game['stage'] != 'playing':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        
        bet = game['bet']
        chosen = data.split('_')[1]  # x2, x3, x5
        
        chances = {
            'x2': (2, 50),
            'x3': (3, 30),
            'x5': (5, 20)
        }
        
        win_mult, chance = chances[chosen]
        
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        
        if random.randint(1, 100) <= chance:
            win = bet * win_mult
            user['balance'] += win
            result_text = f"🎉 Удача! x{win_mult} сработало!\n💰 Ты выиграл {win} кредитов!"
        else:
            result_text = f"❌ Не повезло. Ты проиграл {bet} кредитов."
        
        bot.edit_message_text(
            f"{result_text}\n💰 Новый баланс: {user['balance']}",
            call.from_user.id,
            call.message.message_id
        )
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id)

    # ===== РУССКАЯ РУЛЕТКА =====
    elif data == 'roulette_shoot':
        if game['type'] != 'russian_roulette' or game['stage'] != 'playing':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        
        bet = game['bet']
        
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        
        if random.randint(1, 6) == 1:
            bot.edit_message_text(
                f"💥 Бах! Тебе не повезло...\nТы проиграл {bet} кредитов.\n💰 Баланс: {user['balance']}",
                call.from_user.id,
                call.message.message_id
            )
        else:
            win = int(bet * 2.135)
            user['balance'] += win
            bot.edit_message_text(
                f"😌 Щелчок... Ты выжил!\n💰 Ты выиграл {win} кредитов (x2.135)!\n💰 Новый баланс: {user['balance']}",
                call.from_user.id,
                call.message.message_id
            )
        
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id)

    # ===== ОЧКО (21) =====
    elif data in ['21_hit', '21_stand']:
        if game['type'] != 'blackjack' or game['stage'] != 'playing_21':
            bot.answer_callback_query(call.id, "❌ Ошибка состояния игры.")
            return
        
        bet = game['bet']
        player_hand = game['player_hand']
        dealer_hand = game['dealer_hand']
        
        if data == '21_hit':
            new_card = get_card()
            player_hand.append(new_card)
            player_sum = calc_hand(player_hand)
            dealer_visible = dealer_hand[0]
            
            if player_sum > 21:
                if user_id in game_timers:
                    game_timers[user_id].cancel()
                    del game_timers[user_id]
                user['game'] = None
                save_data()
                bot.edit_message_text(
                    f"❌ Перебор! Ты набрал {player_sum}. Ты проиграл {bet} кредитов.\n💰 Баланс: {user['balance']}",
                    call.from_user.id,
                    call.message.message_id
                )
                bot.answer_callback_query(call.id, "💥 Перебор!")
                return
            else:
                game['player_hand'] = player_hand
                save_data()
                markup = types.InlineKeyboardMarkup(row_width=2)
                markup.add(
                    types.InlineKeyboardButton("🎴 Ещё", callback_data="21_hit"),
                    types.InlineKeyboardButton("🛑 Хватит", callback_data="21_stand")
                )
                msg = (f"🃏 **Очко (21)**\n\n"
                       f"💰 Ставка: {bet} кредитов\n"
                       f"👤 Твои карты: {hand_to_str(player_hand)} = **{player_sum}**\n"
                       f"🤵 Карта дилера: {dealer_visible}\n\n"
                       f"Выбери действие:")
                bot.edit_message_text(msg, call.from_user.id, call.message.message_id,
                                     reply_markup=markup, parse_mode='Markdown')
                bot.answer_callback_query(call.id)
                return
        
        elif data == '21_stand':
            dealer_sum = calc_hand(dealer_hand)
            while dealer_sum < 17:
                dealer_hand.append(get_card())
                dealer_sum = calc_hand(dealer_hand)
            
            player_sum = calc_hand(player_hand)
            
            if dealer_sum > 21:
                win = int(bet * BLACKJACK_MULTIPLIER)
                user['balance'] += win
                result_text = (f"🎉 Дилер перебрал! Ты выиграл {win} кредитов (x{BLACKJACK_MULTIPLIER})!\n"
                               f"💰 Новый баланс: {user['balance']}")
            elif player_sum > dealer_sum:
                win = int(bet * BLACKJACK_MULTIPLIER)
                user['balance'] += win
                result_text = (f"🎉 Ты набрал больше дилера! Ты выиграл {win} кредитов (x{BLACKJACK_MULTIPLIER})!\n"
                               f"💰 Новый баланс: {user['balance']}")
            elif player_sum < dealer_sum:
                result_text = f"❌ Дилер набрал больше. Ты проиграл {bet} кредитов.\n💰 Баланс: {user['balance']}"
            else:
                user['balance'] += bet
                result_text = f"🤝 Ничья! Ставка возвращена.\n💰 Баланс: {user['balance']}"
            
            dealer_cards_str = hand_to_str(dealer_hand)
            msg = (f"🃏 **Очко (21)**\n\n"
                   f"👤 Твои карты: {hand_to_str(player_hand)} = **{player_sum}**\n"
                   f"🤵 Карты дилера: {dealer_cards_str} = **{dealer_sum}**\n\n"
                   f"{result_text}")
            bot.edit_message_text(msg, call.from_user.id, call.message.message_id, parse_mode='Markdown')
            
            if user_id in game_timers:
                game_timers[user_id].cancel()
                del game_timers[user_id]
            user['game'] = None
            save_data()
            bot.answer_callback_query(call.id)

    # ===== КРАШ =====
    elif data == 'crash_take':
        if game['type'] != 'crash' or game.get('stage') != 'playing_crash':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        bet = game['bet']
        current_mult = game['current_mult']
        win = int(bet * current_mult)
        user['balance'] += win
        if user_id in crash_update_timers:
            crash_update_timers[user_id].cancel()
            del crash_update_timers[user_id]
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        try:
            bot.edit_message_text(
                f"🚀 Ты забрал выигрыш на множителе {current_mult:.2f}x!\n💰 Ты выиграл {win} кредитов!\n💰 Новый баланс: {user['balance']}",
                call.from_user.id,
                call.message.message_id
            )
        except Exception as e:
            bot.send_message(call.from_user.id, f"✅ Ты выиграл {win} кредитов! Новый баланс: {user['balance']}")
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id, f"🎉 Ты выиграл {win}!")

    # ===== СЛОТЫ =====
    elif data == 'slots_spin':
        if game['type'] != 'slots' or game.get('stage') != 'playing_slots':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        bet = game['bet']
        result_text, win = slots_spin(user_id, game)
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        bot.edit_message_text(result_text, call.from_user.id, call.message.message_id)
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id)

    # ===== КОСТИ =====
    elif data.startswith('dice_type_'):
        if game['type'] != 'dice' or game.get('stage') != 'choosing_dice_type':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        bet = game['bet']
        # Определяем тип ставки
        if data == 'dice_type_number':
            # Показать клавиатуру с числами 2-12
            markup = types.InlineKeyboardMarkup(row_width=4)
            buttons = []
            for num in range(2, 13):
                buttons.append(types.InlineKeyboardButton(str(num), callback_data=f"dice_number_{num}"))
            markup.add(*buttons)
            bot.edit_message_text("🎲 Выбери число от 2 до 12:", call.from_user.id, call.message.message_id, reply_markup=markup)
            user['game']['dice_bet_type'] = 'number'
            user['game']['stage'] = 'choosing_dice_number'
            save_data()
            bot.answer_callback_query(call.id)
        else:
            # Для остальных типов сразу бросаем кости
            if data == 'dice_type_even_odd':
                # Спросим чёт/нечет
                markup = types.InlineKeyboardMarkup(row_width=2)
                markup.add(
                    types.InlineKeyboardButton("Чётное", callback_data="dice_even"),
                    types.InlineKeyboardButton("Нечётное", callback_data="dice_odd")
                )
                bot.edit_message_text("🎲 Выбери чёт или нечет:", call.from_user.id, call.message.message_id, reply_markup=markup)
                user['game']['dice_bet_type'] = 'even_odd'
                user['game']['stage'] = 'choosing_even_odd'
                save_data()
                bot.answer_callback_query(call.id)
            elif data == 'dice_type_over7':
                # Сразу бросаем для "больше 7"
                result_text, win, total = dice_result(bet, 'range', 'over7')
                user['balance'] += win
                if user_id in game_timers:
                    game_timers[user_id].cancel()
                    del game_timers[user_id]
                bot.edit_message_text(f"{result_text}\n💰 Новый баланс: {user['balance']}", call.from_user.id, call.message.message_id)
                user['game'] = None
                save_data()
                bot.answer_callback_query(call.id)
            elif data == 'dice_type_under7':
                result_text, win, total = dice_result(bet, 'range', 'under7')
                user['balance'] += win
                if user_id in game_timers:
                    game_timers[user_id].cancel()
                    del game_timers[user_id]
                bot.edit_message_text(f"{result_text}\n💰 Новый баланс: {user['balance']}", call.from_user.id, call.message.message_id)
                user['game'] = None
                save_data()
                bot.answer_callback_query(call.id)

    elif data.startswith('dice_number_'):
        if game['type'] != 'dice' or game.get('stage') != 'choosing_dice_number':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        bet = game['bet']
        chosen_number = int(data.split('_')[2])
        result_text, win, total = dice_result(bet, 'number', chosen_number)
        user['balance'] += win
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        bot.edit_message_text(f"{result_text}\n💰 Новый баланс: {user['balance']}", call.from_user.id, call.message.message_id)
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id)

    elif data in ['dice_even', 'dice_odd']:
        if game['type'] != 'dice' or game.get('stage') != 'choosing_even_odd':
            bot.answer_callback_query(call.id, "❌ Игра неактивна.")
            return
        bet = game['bet']
        choice = 'even' if data == 'dice_even' else 'odd'
        result_text, win, total = dice_result(bet, 'even_odd', choice)
        user['balance'] += win
        if user_id in game_timers:
            game_timers[user_id].cancel()
            del game_timers[user_id]
        bot.edit_message_text(f"{result_text}\n💰 Новый баланс: {user['balance']}", call.from_user.id, call.message.message_id)
        user['game'] = None
        save_data()
        bot.answer_callback_query(call.id)

def show_tower_field(user_id, game):
    """Отображает поле башни с неоткрытыми ячейками"""
    markup = types.InlineKeyboardMarkup(row_width=4)
    buttons = []
    for cell in range(1, 8):
        if cell not in game['opened']:
            buttons.append(types.InlineKeyboardButton(f"📦 {cell}", callback_data=f"tower_cell_{cell}"))
    if buttons:
        markup.add(*buttons)
    bot.send_message(user_id, "📦 Выбери ячейку, чтобы открыть:", reply_markup=markup)

# Загрузка данных при старте
load_data()

# Запуск бота
if __name__ == '__main__':
    print("🚀 Бот запущен...")
    print(f"👥 Загружено пользователей: {len(users)}")
    print(f"📇 Загружено username'ов: {len(username_cache)}")
    print(f"🎟 Загружено промокодов: {len(promocodes)}")
    bot.infinity_polling()