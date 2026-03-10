# 🎓 CollegeMatch

Приложение для знакомств внутри колледжа — аналог Tinder.

---

## 🚀 Запуск локально

```bash
# 1. Установи зависимости
pip install -r requirements.txt

# 2. Запусти сервер
uvicorn main:app --reload --host 0.0.0.0 --port 8000

# 3. Открой в браузере
http://localhost:8000
```

Папка `static/index.html` раздаётся автоматически по адресу `/`.

---

## ☁️ Деплой на Railway (бесплатно, ссылка для друзей)

### Шаг 1 — Установи Git и залей на GitHub
```bash
git init
git add .
git commit -m "init CollegeMatch"
# Создай репо на github.com, потом:
git remote add origin https://github.com/ВАШ_ЛОГИН/collegematch.git
git push -u origin main
```

### Шаг 2 — Задеплой на Railway
1. Зайди на **railway.app** → Sign Up (через GitHub)
2. Нажми **New Project → Deploy from GitHub repo**
3. Выбери репозиторий `collegematch`
4. Railway автоматически найдёт `Procfile` и запустит

### Шаг 3 — Получи ссылку
- В Railway нажми **Settings → Generate Domain**
- Получишь ссылку вида `https://collegematch-production.up.railway.app`
- Скидывай друзьям! ✅

---

## 📁 Структура проекта

```
collegematch/
├── main.py              # FastAPI бэкенд
├── requirements.txt     # Зависимости Python
├── Procfile             # Команда запуска для Railway
├── railway.json         # Конфиг Railway
├── static/
│   └── index.html       # Весь фронтенд (SPA)
├── uploads/             # Загружаемые фото (создаётся автоматически)
└── collegematch.db      # База данных SQLite (создаётся автоматически)
```

---

## 🗄️ База данных

| Таблица    | Описание                            |
|------------|-------------------------------------|
| `users`    | Аккаунты + профили пользователей    |
| `reactions`| Лайки и дизлайки                    |
| `matches`  | Взаимные лайки (мэтчи)              |
| `messages` | Сообщения в чате мэтчей             |

---

## ⚙️ API эндпоинты

| Метод | URL | Описание |
|-------|-----|----------|
| POST | `/auth/register` | Регистрация |
| POST | `/auth/login` | Вход |
| GET | `/me?token=` | Мой профиль |
| PATCH | `/me?token=` | Обновить профиль |
| POST | `/me/photo/{1-3}?token=` | Загрузить фото |
| GET | `/browse?token=` | Анкеты для свайпа |
| POST | `/react` | Лайк / дизлайк |
| GET | `/matches?token=` | Список мэтчей |
| GET | `/chat/{match_id}?token=` | История чата |
| POST | `/chat/send` | Отправить сообщение |
| WS | `/ws/{token}` | WebSocket (новые сообщения) |

---

## ⚠️ Важно для продакшена

- Замени SQLite на **PostgreSQL** при >100 пользователях
- Храни фото в **S3/Cloudflare R2** (Railway сбрасывает локальные файлы при редеплое)
- Добавь HTTPS (Railway делает это автоматически)
- Поставь лимиты на размер фото (сейчас до 10 МБ)
