import sys
from PyQt6.QtWidgets import QApplication, QWidget, QPushButton, QLabel, QFileDialog, QVBoxLayout, QProgressBar, QMessageBox
from PyQt6.QtCore import QThread, pyqtSignal
import cv2
from ultralytics import YOLO
from moviepy import VideoFileClip, concatenate_videoclips
import os
import logging

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('processing.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class VideoProcessor(QThread):
    progress_updated = pyqtSignal(int)
    finished = pyqtSignal(str)

    def __init__(self, input_video):
        super().__init__()
        self.input_video = input_video

    def run(self):
        # Параметры
        MIN_INTERVAL_DURATION = 0.1  # Минимальная длительность интервала (в секундах)
        EXPAND_INTERVAL = 0.6  # Расширение интервалов с человеком на c секунд в обе стороны

        # Инициализация YOLO модели
        try:
            model = YOLO("yolov8n.pt")  # Легкая модель YOLOv8 nano
            logger.info("YOLO модель загружена успешно")
        except Exception as e:
            logger.error("Ошибка загрузки YOLO модели: %s", str(e))
            self.finished.emit("Ошибка загрузки модели YOLO")
            return

        # Открываем видео
        cap = cv2.VideoCapture(self.input_video)
        if not cap.isOpened():
            logger.error("Не удалось открыть видео %s", self.input_video)
            self.finished.emit("Не удалось открыть видео")
            return

        # Получаем параметры видео
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        video_duration = frame_count / fps
        logger.info("Видео открыто: %s, %d кадров, %.2f FPS, %dx%d, длительность %.2f сек", 
                    self.input_video, frame_count, fps, width, height, video_duration)

        # Списки для хранения интервалов (в секундах)
        no_person_intervals = []
        person_intervals = []
        current_interval_start = 0
        has_person = False
        frame_number = 0

        # Анализируем кадры
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                logger.info("Достигнут конец видео")
                break

            # Детекция людей с помощью YOLO
            results = model(frame, classes=[0], conf=0.5)  # Класс 0 - человек, confidence threshold 0.5
            person_detected = len(results[0].boxes) > 0

            # Текущее время в секундах
            current_time = frame_number / fps

            # Обновление прогресса
            progress = int((frame_number / frame_count) * 100)
            self.progress_updated.emit(progress)

            if person_detected != has_person:
                interval_duration = current_time - current_interval_start
                if interval_duration >= MIN_INTERVAL_DURATION:
                    if has_person:
                        # Завершаем интервал с человеком
                        expanded_start = max(0, current_interval_start - EXPAND_INTERVAL)
                        expanded_end = min(video_duration, current_time + EXPAND_INTERVAL)
                        person_intervals.append((expanded_start, expanded_end))
                        logger.info("Завершён интервал с человеком (расширенный): %.2f - %.2f сек", 
                                    expanded_start, expanded_end)
                    else:
                        # Завершаем интервал без человека
                        no_person_intervals.append((current_interval_start, current_time))
                        logger.info("Завершён интервал без человека: %.2f - %.2f сек", 
                            current_interval_start, current_time)
                    current_interval_start = current_time
                    has_person = person_detected
                else:
                    logger.debug("Пропущен интервал (слишком короткий, %.2f сек): %.2f - %.2f", 
                                 interval_duration, current_interval_start, current_time)

            frame_number += 1

        # Завершаем последний интервал
        interval_duration = frame_number / fps - current_interval_start
        if interval_duration >= MIN_INTERVAL_DURATION:
            if has_person:
                expanded_start = max(0, current_interval_start - EXPAND_INTERVAL)
                expanded_end = min(video_duration, frame_number / fps + EXPAND_INTERVAL)
                person_intervals.append((expanded_start, expanded_end))
                logger.info("Завершён последний интервал с человеком (расширенный): %.2f - %.2f сек", 
                            expanded_start, expanded_end)
            else:
                no_person_intervals.append((current_interval_start, frame_number / fps))
                logger.info("Завершён последний интервал без человека: %.2f - %.2f сек", 
                            current_interval_start, frame_number / fps)
        else:
            logger.debug("Пропущен последний интервал (слишком короткий, %.2f сек): %.2f - %.2f", 
                         interval_duration, current_interval_start, frame_number / fps)

        cap.release()
        logger.info("Анализ видео завершён. Интервалы без человека: %d, с человеком: %d", 
                    len(no_person_intervals), len(person_intervals))

        # Объединяем пересекающиеся интервалы с человеком
        if person_intervals:
            person_intervals.sort()  # Сортируем по началу
            merged_person_intervals = []
            current_start, current_end = person_intervals[0]
            for start, end in person_intervals[1:]:
                if start <= current_end:
                    current_end = max(current_end, end)  # Объединяем
                else:
                    merged_person_intervals.append((current_start, current_end))
                    current_start, current_end = start, end
            merged_person_intervals.append((current_start, current_end))
            person_intervals = merged_person_intervals
            logger.info("Объединённые интервалы с человеком: %s", person_intervals)

        # Создаем интервалы без человека на основе объединённых интервалов с человеком
        if person_intervals:
            no_person_intervals = []
            last_end = 0
            for start, end in person_intervals:
                if start > last_end:
                    no_person_intervals.append((last_end, start))
                last_end = end
            if last_end < video_duration:
                no_person_intervals.append((last_end, video_duration))
            logger.info("Пересчитанные интервалы без человека: %s", no_person_intervals)

        # Загружаем видео для обработки
        try:
            video = VideoFileClip(self.input_video)
        except Exception as e:
            logger.error("Ошибка загрузки видео в moviepy: %s", str(e))
            self.finished.emit("Ошибка загрузки видео в moviepy")
            return

        # Создаем видео без человека
        output_video = "output.mp4"
        cut_video = "wyrezanoe.mp4"
        if no_person_intervals:
            logger.info("Создание %s (видео без человека)", output_video)
            try:
                no_person_clips = [video.subclipped(start, end) for start, end in no_person_intervals]
                final_no_person = concatenate_videoclips(no_person_clips, method="compose")
                final_no_person.write_videofile(output_video, codec="libx264", audio_codec="aac", logger='bar')
                final_no_person.close()
                logger.info("Создан файл: %s", output_video)
            except Exception as e:
                logger.error("Ошибка при создании %s: %s", output_video, str(e))
                self.finished.emit("Ошибка при создании видео без человека")

        # Создаем видео с человеком
        if person_intervals:
            logger.info("Создание %s (видео с человеком)", cut_video)
            try:
                person_clips = [video.subclipped(start, end) for start, end in person_intervals]
                final_person = concatenate_videoclips(person_clips, method="compose")
                final_person.write_videofile(cut_video, codec="libx264", audio_codec="aac", logger='bar')
                final_person.close()
                logger.info("Создан файл: %s", cut_video)
            except Exception as e:
                logger.error("Ошибка при создании %s: %s", cut_video, str(e))
                self.finished.emit("Ошибка при создании видео с человеком")

        # Закрываем исходное видео
        video.close()
        logger.info("Обработка завершена успешно")
        self.finished.emit("Обработка завершена успешно. Файлы сохранены: output.mp4 и wyrezanoe.mp4")

class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Обработка видео")
        self.layout = QVBoxLayout()

        self.file_label = QLabel("Выберите видео файл")
        self.layout.addWidget(self.file_label)

        self.select_button = QPushButton("Выбрать видео")
        self.select_button.clicked.connect(self.select_file)
        self.layout.addWidget(self.select_button)

        self.process_button = QPushButton("Обрезать человека")
        self.process_button.clicked.connect(self.start_processing)
        self.process_button.setEnabled(False)
        self.layout.addWidget(self.process_button)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.layout.addWidget(self.progress_bar)

        self.setLayout(self.layout)

        self.input_video = None
        self.processor = None

    def select_file(self):
        file_name, _ = QFileDialog.getOpenFileName(self, "Выбрать видео", "", "Video Files (*.mp4 *.avi *.mov)")
        if file_name:
            self.input_video = file_name
            self.file_label.setText(f"Выбран файл: {os.path.basename(file_name)}")
            self.process_button.setEnabled(True)

    def start_processing(self):
        if self.input_video:
            self.progress_bar.setValue(0)
            self.processor = VideoProcessor(self.input_video)
            self.processor.progress_updated.connect(self.update_progress)
            self.processor.finished.connect(self.processing_finished)
            self.processor.start()

    def update_progress(self, value):
        self.progress_bar.setValue(value)

    def processing_finished(self, message):
        QMessageBox.information(self, "Завершено", message)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())