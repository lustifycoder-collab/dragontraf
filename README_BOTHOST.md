# Настройка Dragon Traffic v7 на Bothost.ru

Проект оптимизирован для работы на платформе **Bothost.ru** с использованием Docker и Reverse Proxy.

## 🚀 Инструкция по деплою

1. **Загрузка:** Залейте все файлы проекта в репозиторий или загрузите архив в панель Bothost.
2. **Настройки в панели Bothost:**
   - **Язык:** Python
   - **Версия:** 3.10 или выше.
   - **Порт:** Укажите любой порт (например, `8000`). Система автоматически передаст его в приложение.
   - **Домен:** Включите опцию «Использовать домен».
3. **Переменные окружения (Environment Variables):**
   - Убедитесь, что `API_ID` и `API_HASH` настроены в `config.py` или передаются через `.env`.
4. **Запуск:**
   - Точка входа: `python main.py` (уже настроено в Dockerfile).

## 🛠 Что было изменено для Bothost:

- **[config.py](file:///c%3A/Users/User/Desktop/dragono/config.py):** Теперь использует `os.getenv("PORT")` для автоматического получения порта от платформы.
- **[web_server.py](file:///c%3A/Users/User/Desktop/dragono/web_server.py):** Добавлена поддержка `ProxyFix` для корректной работы за Reverse Proxy (чтобы правильно определялись IP-адреса и работал HTTPS).
- **[Dockerfile](file:///c%3A/Users/User/Desktop/dragono/Dockerfile):** Создан файл для автоматической сборки контейнера.

## 🔗 Полезные ссылки
- [Документация Bothost по доменам и портам](https://bothost.ru/docs/domains-and-ports)
