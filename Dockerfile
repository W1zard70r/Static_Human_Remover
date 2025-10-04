# Используем базовый образ Ubuntu 22.04 с Python 3.10
FROM ubuntu:22.04

# Устанавливаем часовой пояс и обновляем пакеты
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y tzdata && \
    ln -fs /usr/share/zoneinfo/Europe/Kiev /etc/localtime && \
    dpkg-reconfigure -f noninteractive tzdata && \
    # Устанавливаем Python, GUI, видео и дополнительные зависимости
    apt-get install -y \
        python3 \
        python3-pip \
        python3-venv \
        libgl1-mesa-glx \
        libglib2.0-0 \
        libsm6 \
        libxext6 \
        libxrender-dev \
        libxkbcommon-x11-0 \
        libxkbcommon0 \
        libxcb-xinerama0 \
        libxcb-icccm4 \
        libxcb-image0 \
        libxcb-keysyms1 \
        libxcb-randr0 \
        libxcb-render-util0 \
        libxcb-render0 \
        libxcb-shape0 \
        libxcb-shm0 \
        libxcb-sync1 \
        libxcb-xfixes0 \
        libxcb-xkb1 \
        libxcb-cursor0 \
        vlc \
        vlc-plugin-base \
        eog \
        dbus-x11 \
        libcanberra-gtk-module \
        libcanberra-gtk3-module \
        xdg-utils \
        desktop-file-utils \
        at-spi2-core \
        dconf-cli \
        gnome-icon-theme \
        pulseaudio \
        libpulse0 \
        libxcb1 \
        libqt5gui5 \
        qt5-qmake \
        && apt-get clean && rm -rf /var/lib/apt/lists/*

# Устанавливаем рабочую директорию
WORKDIR /app

# Создаём не-root пользователя с UID 1000 (как на хосте)
RUN useradd -m -u 1000 w1zard && \
    chown -R w1zard:w1zard /app

# Переключаемся на не-root пользователя
USER w1zard

# Копируем только необходимые файлы
COPY .gitignore /app/
COPY main.py /app/
COPY requirements.txt /app/

# Создаём виртуальную среду и устанавливаем зависимости
RUN python3 -m venv venv && \
    . /app/venv/bin/activate && \
    pip install --no-cache-dir --timeout 600 -r requirements.txt

# Устанавливаем переменные окружения для GUI
ENV DISPLAY=:1
ENV QT_X11_NO_MITSHM=1
ENV XDG_RUNTIME_DIR=/tmp
ENV DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
ENV PULSE_SERVER=unix:/run/user/1000/pulse/native
ENV PULSE_RUNTIME_PATH=/run/user/1000/pulse

# Команда для запуска приложения
CMD ["/app/venv/bin/python", "main.py"]