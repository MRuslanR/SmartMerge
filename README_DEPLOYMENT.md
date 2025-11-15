# Развертывание SmartMerge

Это руководство по развертыванию приложения SmartMerge для обработки документов.

## Системные требования

- Docker и Docker Compose
- Минимум 4GB RAM
- 10GB свободного дискового пространства

## Быстрый запуск

1. **Клонируйте проект и перейдите в директорию:**
   ```bash
   cd /path/to/mult
   ```

2. **Создайте файл окружения:**
   ```bash
   cp .env.example .env
   ```

3. **Отредактируйте Dockerfile:**
   ```bash
   nano .env
   ```
   Добавьте ваш OPENROUTER_API_KEY в Dockerfile:
   ```
   OPENROUTER_API_KEY=your_actual_api_key_here
   ```

4. **Запустите приложение:**
   ```bash
   docker-compose up -d
   ```

5. **Откройте в браузере:**
   ```
   http://localhost:5002
   ```

## Альтернативный запуск

### Локальный запуск без Docker

1. **Установите Python зависимости:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Установите Tesseract OCR:**
   
   **Ubuntu/Debian:**
   ```bash
   sudo apt-get install tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng
   ```
   
   **macOS:**
   ```bash
   brew install tesseract tesseract-lang
   ```
   
   **Windows:**
   Скачайте и установите с https://github.com/UB-Mannheim/tesseract/wiki

3. **Создайте .env файл и добавьте API ключ**

4. **Запустите приложение:**
   ```bash
   python app.py
   ```

## Конфигурация

### Переменные окружения

- `OPENROUTER_API_KEY` - ключ для OpenRouter API (обязательно)
- `FLASK_ENV` - окружение Flask (production/development)
- `FLASK_DEBUG` - режим отладки (true/false)

### Порты

- Приложение запускается на порту **5002**
- Можно изменить в docker-compose.yml или app.py

## Масштабирование

Для production использования рекомендуется:

1. **Использовать reverse proxy (nginx):**
   ```nginx
   server {
       listen 80;
       server_name yourdomain.com;
       
       location / {
           proxy_pass http://localhost:5002;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
       }
   }
   ```

2. **Добавить SSL сертификат**

3. **Настроить мониторинг и логирование**

## Обслуживание

### Просмотр логов
```bash
docker-compose logs -f
```

### Остановка приложения
```bash
docker-compose down
```

### Обновление
```bash
docker-compose down
docker-compose build --no-cache
docker-compose up -d
```

### Очистка данных
```bash
# Удаление результатов обработки
rm -rf results/*
rm -rf uploads/*
```

## Устранение неполадок

### Приложение не запускается
- Проверьте, что Docker запущен
- Убедитесь, что порт 5002 свободен
- Проверьте логи: `docker-compose logs`

### Ошибки API
- Проверьте корректность OPENROUTER_API_KEY в .env
- Убедитесь в наличии средств на счете OpenRouter

### Ошибки OCR
- Tesseract должен быть установлен в контейнере
- Проверьте поддержку русского языка

## Безопасность

- Используйте сильные пароли и ключи API
- Не публикуйте .env файл в репозиторий
- Настройте файрвол для ограничения доступа
- Регулярно обновляйте зависимости