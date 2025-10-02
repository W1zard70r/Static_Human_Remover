import cv2
import numpy as np
import os
import sys
import subprocess
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
                              QLabel, QLineEdit, QPushButton, QCheckBox, QFileDialog, QMessageBox, QProgressBar, QListWidget, QListWidgetItem)
from PySide6.QtCore import Qt, QThread, Signal, QObject
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl

class VideoProcessor(QObject):
    progress_updated = Signal(float)  # Сигнал для обновления прогресса
    finished = Signal(str)  # Сигнал для завершения обработки
    error = Signal(str)  # Сигнал для обработки ошибок

    def __init__(self):
        super().__init__()

    def process(self, input_video, output_video, removed_video, min_size, max_size, threshold, visualize_removed):
        try:
            # Убеждаемся, что пути выходных файлов имеют расширение .mp4
            if not output_video.endswith('.mp4'):
                output_video += '.mp4'
            if not removed_video.endswith('.mp4'):
                removed_video += '.mp4'

            # Создаём директории для выходных файлов, если их нет
            output_dir = os.path.dirname(output_video) or '.'
            removed_dir = os.path.dirname(removed_video) or '.'
            for dir_path in [output_dir, removed_dir]:
                os.makedirs(dir_path, exist_ok=True)

            # Предварительная очистка папки removed_frames_vis, если включена визуализация
            if visualize_removed:
                vis_dir = 'removed_frames_vis'
                if os.path.exists(vis_dir):
                    for file in os.listdir(vis_dir):
                        file_path = os.path.join(vis_dir, file)
                        if os.path.isfile(file_path):
                            os.remove(file_path)

            # Открываем входное видео
            cap = cv2.VideoCapture(input_video)
            if not cap.isOpened():
                self.error.emit("Error opening video file.")  # Ошибка открытия видео
                return

            # Читаем первый кадр для фона
            ret, background = cap.read()
            if not ret:
                self.error.emit("Error reading first frame.")  # Ошибка чтения первого кадра
                return

            # Преобразуем фон в градации серого
            background_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)

            # Получаем параметры видео
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fourcc = cv2.VideoWriter_fourcc(*'mp4v')  # Устанавливаем кодек (mp4v)
            # Если mp4v не работает, используем XVID как запасной вариант
            if not cv2.VideoWriter.isOpened(cv2.VideoWriter(output_video, fourcc, fps, (frame_width, frame_height))):
                fourcc = cv2.VideoWriter_fourcc(*'XVID')

            # Инициализируем временные файлы без звука
            temp_cleaned = output_video.replace('.mp4', '_temp.mp4')
            temp_removed = removed_video.replace('.mp4', '_temp.mp4')
            cleaned_out = cv2.VideoWriter(temp_cleaned, fourcc, fps, (frame_width, frame_height))
            removed_out = cv2.VideoWriter(temp_removed, fourcc, fps, (frame_width, frame_height))

            if not cleaned_out.isOpened() or not removed_out.isOpened():
                self.error.emit("Error initializing video writer. Check codec or permissions.")
                return

            # Записываем первый кадр как фон
            cleaned_out.write(background)
            print(f"Writing to {temp_cleaned} and {temp_removed}")  # Отладочный вывод путей

            # Если включена визуализация удалённых фреймов
            if visualize_removed:
                vis_dir = 'removed_frames_vis'
                os.makedirs(vis_dir, exist_ok=True)
                vis_frame_count = 0

            # Создаём ядро для морфологических операций
            kernel = np.ones((5, 5), np.uint8)

            frame_num = 1
            while cap.isOpened():
                ret, frame = cap.read()
                if not ret:
                    break

                # Обновляем прогресс обработки
                progress = frame_num / total_frames * 100
                self.progress_updated.emit(progress)
                frame_num += 1
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                diff = cv2.absdiff(background_gray, gray)
                _, thresh = cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)
                thresh = cv2.dilate(thresh, kernel, iterations=2)
                thresh = cv2.erode(thresh, kernel, iterations=1)

                # Находим контуры объектов
                contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

                has_person = False
                vis_frame = frame.copy()

                # Проверяем каждый контур
                for cnt in contours:
                    area = cv2.contourArea(cnt)
                    if min_size < area < max_size:
                        has_person = True
                        if visualize_removed:
                            x, y, w, h = cv2.boundingRect(cnt)
                            cv2.rectangle(vis_frame, (x, y), (x + w, y + h), (0, 0, 255), 2)

                # Распределяем кадры по соответствующим видеофайлам
                if has_person:
                    removed_out.write(frame)
                    if visualize_removed:
                        cv2.imwrite(os.path.join(vis_dir, f'frame_{vis_frame_count:05d}.jpg'), vis_frame)
                        vis_frame_count += 1
                else:
                    cleaned_out.write(frame)

            # Освобождаем ресурсы
            cap.release()
            cleaned_out.release()
            removed_out.release()

            # Добавляем аудио с помощью ffmpeg
            if os.path.exists(temp_cleaned) and os.path.exists(input_video):
                subprocess.run(['ffmpeg', '-i', temp_cleaned, '-i', input_video, '-c:v', 'copy', '-c:a', 'aac', '-map', '0:v:0', '-map', '1:a:0', '-y', output_video], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                os.remove(temp_cleaned)  # Удаляем временный файл
            if os.path.exists(temp_removed) and os.path.exists(input_video):
                subprocess.run(['ffmpeg', '-i', temp_removed, '-i', input_video, '-c:v', 'copy', '-c:a', 'aac', '-map', '0:v:0', '-map', '1:a:0', '-y', removed_video], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                os.remove(temp_removed)  # Удаляем временный файл

            # Формируем сообщение об успешном завершении
            msg = f"Cleaned video saved to: {output_video}\nRemoved fragments saved to: {removed_video}"
            if visualize_removed:
                msg += f"\nVisualized removed frames saved to: {vis_dir}"
            self.finished.emit(msg)
        except Exception as e:
            self.error.emit(f"Processing error: {str(e)}")

class VideoCleanerApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video Cleaner")  # Устанавливаем заголовок окна
        self.setStyleSheet("background-color: #2b2b2b; color: #ffffff;")  # Устанавливаем тёмную тему
        self.setGeometry(100, 100, 600, 450)  # Устанавливаем размер и позицию окна

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        self.layout = QVBoxLayout(central_widget)  # Главный вертикальный макет

        # Поле для ввода входного видео
        input_layout = QHBoxLayout()
        input_layout.addWidget(QLabel("Input Video:"))  # Метка для поля
        self.input_line = QLineEdit()  # Поле ввода пути
        self.input_line.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555;")
        input_layout.addWidget(self.input_line)
        input_button = QPushButton("Browse")  # Кнопка выбора файла
        input_button.setStyleSheet("background-color: #4a90e2; color: #ffffff; border: none;")
        input_button.clicked.connect(self.browse_input)
        input_layout.addWidget(input_button)
        self.layout.addLayout(input_layout)

        # Поле для очищенного видео
        output_layout = QHBoxLayout()
        output_layout.addWidget(QLabel("Output Cleaned Video:"))
        self.output_line = QLineEdit("testoutput/out1.mp4")
        self.output_line.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555;")
        output_layout.addWidget(self.output_line)
        output_button = QPushButton("Browse")
        output_button.setStyleSheet("background-color: #4a90e2; color: #ffffff; border: none;")
        output_button.clicked.connect(self.browse_output)
        output_layout.addWidget(output_button)
        self.layout.addLayout(output_layout)

        # Поле для видео с удалёнными фрагментами
        removed_layout = QHBoxLayout()
        removed_layout.addWidget(QLabel("Removed Fragments Video:"))
        self.removed_line = QLineEdit("testoutput/rem.mp4")
        self.removed_line.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555;")
        removed_layout.addWidget(self.removed_line)
        removed_button = QPushButton("Browse")
        removed_button.setStyleSheet("background-color: #4a90e2; color: #ffffff; border: none;")
        removed_button.clicked.connect(self.browse_removed)
        removed_layout.addWidget(removed_button)
        self.layout.addLayout(removed_layout)

        # Блок параметров
        params_layout = QVBoxLayout()
        min_layout = QHBoxLayout()
        min_layout.addWidget(QLabel("Min Object Size:"))  # Минимальный размер объекта
        self.min_size = QLineEdit("1000")
        self.min_size.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555; width: 100px;")
        min_layout.addWidget(self.min_size)
        params_layout.addLayout(min_layout)

        max_layout = QHBoxLayout()
        max_layout.addWidget(QLabel("Max Object Size:"))  # Максимальный размер объекта
        self.max_size = QLineEdit("1000000")
        self.max_size.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555; width: 100px;")
        max_layout.addWidget(self.max_size)
        params_layout.addLayout(max_layout)

        thresh_layout = QHBoxLayout()
        thresh_layout.addWidget(QLabel("Threshold:"))  # Порог чувствительности
        self.threshold = QLineEdit("30")
        self.threshold.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555; width: 100px;")
        thresh_layout.addWidget(self.threshold)
        params_layout.addLayout(thresh_layout)
        self.layout.addLayout(params_layout)

        # Чекбокс для визуализации удалённых фреймов
        self.visualize_check = QCheckBox("Visualize Removed Frames")
        self.visualize_check.setStyleSheet("color: #ffffff;")
        self.layout.addWidget(self.visualize_check)

        # Полоса прогресса
        self.progress_bar = QProgressBar()
        self.progress_bar.setStyleSheet("QProgressBar { background-color: #3a3a3a; border: 1px solid #555555; color: #ffffff; } QProgressBar::chunk { background-color: #4a90e2; width: 10px; }")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.layout.addWidget(self.progress_bar)

        # Кнопка запуска обработки
        self.process_button = QPushButton("Process Video")
        self.process_button.setStyleSheet("background-color: #4a90e2; color: #ffffff; border: none; padding: 5px;")
        self.process_button.clicked.connect(self.start_processing)
        self.layout.addWidget(self.process_button)

        # Кнопки предпросмотра
        preview_layout = QHBoxLayout()
        self.preview_cleaned_button = QPushButton("Preview Cleaned Video")
        self.preview_cleaned_button.setStyleSheet("background-color: #4a90e2; color: #ffffff; border: none; padding: 5px;")
        self.preview_cleaned_button.clicked.connect(self.preview_cleaned)
        self.preview_cleaned_button.setEnabled(False)
        preview_layout.addWidget(self.preview_cleaned_button)

        self.preview_removed_button = QPushButton("Preview Removed Fragments")
        self.preview_removed_button.setStyleSheet("background-color: #4a90e2; color: #ffffff; border: none; padding: 5px;")
        self.preview_removed_button.clicked.connect(self.preview_removed)
        self.preview_removed_button.setEnabled(False)
        preview_layout.addWidget(self.preview_removed_button)

        self.layout.addLayout(preview_layout)

        # Список для отображения изображений из removed_frames_vis
        self.image_list = QListWidget()
        self.image_list.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555;")
        self.image_list.itemDoubleClicked.connect(self.open_image)
        self.layout.addWidget(self.image_list)

        self.layout.addStretch()

        self.worker_thread = None  # Переменная для хранения потока
        self.worker = None  # Переменная для хранения объекта обработки

    def browse_input(self):
        # Открываем диалог для выбора входного видео
        file, _ = QFileDialog.getOpenFileName(self, "Select Input Video", "", "Video files (*.mp4 *.avi *.mov)")
        if file:
            self.input_line.setText(file)

    def browse_output(self):
        # Открываем диалог для сохранения очищенного видео
        file, _ = QFileDialog.getSaveFileName(self, "Save Cleaned Video", "testoutput/out1.mp4", "MP4 files (*.mp4)")
        if file:
            self.output_line.setText(file)

    def browse_removed(self):
        # Открываем диалог для сохранения видео с удалёнными фрагментами
        file, _ = QFileDialog.getSaveFileName(self, "Save Removed Video", "testoutput/rem.mp4", "MP4 files (*.mp4)")
        if file:
            self.removed_line.setText(file)

    def start_processing(self):
        # Проверяем, запущен ли уже процесс
        if self.worker_thread and self.worker_thread.isRunning():
            QMessageBox.warning(self, "Warning", "Processing is already running. Please wait or stop the current process.")
            return

        input_video = self.input_line.text()
        output_video = self.output_line.text()
        removed_video = self.removed_line.text()
        try:
            min_size = int(self.min_size.text())
            max_size = int(self.max_size.text())
            threshold = int(self.threshold.text())
        except ValueError:
            QMessageBox.critical(self, "Error", "Invalid parameter values.")  # Ошибка при неверных значениях
            return
        visualize_removed = self.visualize_check.isChecked()

        if not input_video:
            QMessageBox.critical(self, "Error", "Please select an input video.")  # Ошибка при отсутствии входного файла
            return

        # Завершаем предыдущий поток, если он существует
        if self.worker_thread:
            self.worker_thread.quit()
            self.worker_thread.wait()

        self.process_button.setEnabled(False)
        self.progress_bar.setValue(0)
        self.preview_cleaned_button.setEnabled(False)
        self.preview_removed_button.setEnabled(False)
        self.image_list.clear()  # Очищаем список изображений перед новой обработкой

        self.worker = VideoProcessor()
        self.worker_thread = QThread()
        self.worker.moveToThread(self.worker_thread)
        self.worker.progress_updated.connect(self.update_progress)
        self.worker.finished.connect(self.processing_finished)
        self.worker.error.connect(self.processing_error)

        self.worker_thread.started.connect(lambda: self.worker.process(input_video, output_video, removed_video, min_size, max_size, threshold, visualize_removed))
        self.worker_thread.start()

    def update_progress(self, value):
        # Обновляем полосу прогресса
        self.progress_bar.setValue(int(value))
        QApplication.processEvents()  # Обеспечиваем обновление интерфейса

    def processing_finished(self, msg):
        # Включаем кнопку после завершения
        self.process_button.setEnabled(True)
        QMessageBox.information(self, "Success", msg)  # Сообщение об успехе
        self.preview_cleaned_button.setEnabled(True)
        self.preview_removed_button.setEnabled(True)
        if self.visualize_check.isChecked():
            self.update_image_list()  # Обновляем список изображений
        if self.worker_thread:
            self.worker_thread.quit()
            self.worker_thread.wait()

    def processing_error(self, error_msg):
        # Включаем кнопку при ошибке
        self.process_button.setEnabled(True)
        QMessageBox.critical(self, "Error", error_msg)  # Сообщение об ошибке
        if self.worker_thread:
            self.worker_thread.quit()
            self.worker_thread.wait()

    def preview_cleaned(self):
        # Предпросмотр очищенного видео
        output_video = self.output_line.text()
        if output_video.startswith('/mnt/'):
            output_video = output_video.replace('/mnt/c', 'C:\\').replace('/', '\\')
        if os.path.exists(output_video):
            QDesktopServices.openUrl(QUrl.fromLocalFile(output_video))
        else:
            QMessageBox.critical(self, "Preview Error", f"File {output_video} not found.")

    def preview_removed(self):
        # Предпросмотр видео с удалёнными фрагментами
        removed_video = self.removed_line.text()
        if removed_video.startswith('/mnt/'):
            removed_video = removed_video.replace('/mnt/c', 'C:\\').replace('/', '\\')
        if os.path.exists(removed_video):
            QDesktopServices.openUrl(QUrl.fromLocalFile(removed_video))
        else:
            QMessageBox.critical(self, "Preview Error", f"File {removed_video} not found.")

    def update_image_list(self):
        # Обновляем список изображений из папки removed_frames_vis
        self.image_list.clear()
        vis_dir = 'removed_frames_vis'
        if os.path.exists(vis_dir):
            image_files = [f for f in os.listdir(vis_dir) if f.endswith('.jpg')]
            for image_file in sorted(image_files):
                item = QListWidgetItem(image_file)
                self.image_list.addItem(item)

    def open_image(self, item):
        # Открываем изображение по двойному клику
        vis_dir = 'removed_frames_vis'
        if os.path.exists(vis_dir):
            image_path = os.path.join(vis_dir, item.text())
            if os.path.exists(image_path):
                if image_path.startswith('/mnt/'):
                    image_path = image_path.replace('/mnt/c', 'C:\\').replace('/', '\\')
                QDesktopServices.openUrl(QUrl.fromLocalFile(image_path))
            else:
                QMessageBox.critical(self, "Error", f"Image {image_path} not found.")

    def closeEvent(self, event):
        # Обработчик закрытия окна
        if self.worker_thread and self.worker_thread.isRunning():
            if QMessageBox.question(self, "Warning", "Processing is still running. Are you sure you want to close?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                if self.worker_thread:
                    self.worker_thread.quit()
                    self.worker_thread.wait()
                event.accept()
            else:
                event.ignore()
        else:
            if self.worker_thread:
                self.worker_thread.quit()
                self.worker_thread.wait()
            event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = VideoCleanerApp()
    window.show()
    sys.exit(app.exec())