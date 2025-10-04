# Используем официальный образ Python 3.11
FROM python:3.11-slim

# Устанавливаем рабочую директорию
WORKDIR /app

# Устанавливаем FFmpeg
RUN apt-get update && apt-get install -y ffmpeg && apt-get clean

# Копируем requirements.txt и устанавливаем зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копируем все файлы проекта
COPY . .

# Создаём необходимые директории
RUN mkdir -p uploads processed visualizations

# Открываем порт 9002
EXPOSE 9002

# Запускаем приложение с uvicorn
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "9002"]