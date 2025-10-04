from fastapi import FastAPI, File, UploadFile, Form
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.exceptions import HTTPException
import os
import shutil
from pathlib import Path
import uuid
import cv2
import numpy as np
import subprocess

app = FastAPI()

UPLOAD_DIR = Path("uploads")
PROCESSED_DIR = Path("processed")
VIS_DIR = Path("visualizations")
UPLOAD_DIR.mkdir(exist_ok=True)
PROCESSED_DIR.mkdir(exist_ok=True)
VIS_DIR.mkdir(exist_ok=True)

def process_video(input_path, output_path, removed_path, min_size, max_size, threshold, visualize_removed):
    print(f"{input_path=}, {output_path=}, {removed_path=}, {min_size=}, {max_size=}, {threshold=}, {visualize_removed=}")
    cap = cv2.VideoCapture(input_path)
    if not cap.isOpened():
        raise HTTPException(status_code=400, detail="Ошибка открытия видеофайла.")

    ret, background = cap.read()
    if not ret:
        raise HTTPException(status_code=400, detail="Ошибка чтения первого кадра.")

    background_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)

    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    cleaned_out = cv2.VideoWriter(output_path, fourcc, fps, (frame_width, frame_height))
    removed_out = cv2.VideoWriter(removed_path, fourcc, fps, (frame_width, frame_height))

    if not cleaned_out.isOpened() or not removed_out.isOpened():
        print("Ошибка инициализации записи видео. Пробуем XVID...")
        fourcc = cv2.VideoWriter_fourcc(*'XVID')
        cleaned_out = cv2.VideoWriter(output_path, fourcc, fps, (frame_width, frame_height))
        removed_out = cv2.VideoWriter(removed_path, fourcc, fps, (frame_width, frame_height))
        if not cleaned_out.isOpened() or not removed_out.isOpened():
            raise HTTPException(status_code=400, detail="Ошибка инициализации записи видео с XVID.")

    cleaned_out.write(background)
    print(f"Запись в {output_path} и {removed_path}")

    if visualize_removed:
        if os.path.exists(VIS_DIR):
            for file in os.listdir(VIS_DIR):
                file_path = os.path.join(VIS_DIR, file)
                if os.path.isfile(file_path):
                    os.remove(file_path)

    kernel = np.ones((5, 5), np.uint8)
    vis_frame_count = 0
    total_frames = 0
    removed_frames = 0

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        total_frames += 1
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        diff = cv2.absdiff(background_gray, gray)
        _, thresh = cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)
        thresh = cv2.dilate(thresh, kernel, iterations=2)
        thresh = cv2.erode(thresh, kernel, iterations=1)

        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        has_person = False
        vis_frame = frame.copy()

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if min_size < area < max_size:
                has_person = True
                if visualize_removed:
                    x, y, w, h = cv2.boundingRect(cnt)
                    cv2.rectangle(vis_frame, (x, y), (x + w, y + h), (0, 0, 255), 2)

        if has_person:
            print(f"Кадр {total_frames}: Обнаружены объекты, сохранение в удалённое видео")
            removed_out.write(frame)
            removed_frames += 1
            if visualize_removed:
                cv2.imwrite(os.path.join(VIS_DIR, f'frame_{vis_frame_count:05d}.jpg'), vis_frame)
                vis_frame_count += 1
        else:
            print(f"Кадр {total_frames}: Объекты не обнаружены, сохранение в очищенное видео")
            cleaned_out.write(frame)

    cap.release()
    cleaned_out.release()
    removed_out.release()

    print(f"Обработано {total_frames} кадров, {removed_frames} с обнаруженными объектами")

    temp_cleaned = output_path + ".temp.mp4"
    temp_removed = removed_path + ".temp.mp4"
    subprocess.run(['ffmpeg', '-i', output_path, '-c:v', 'libx264', '-c:a', 'aac', temp_cleaned, '-y'])
    if removed_frames > 0:
        subprocess.run(['ffmpeg', '-i', removed_path, '-c:v', 'libx264', '-c:a', 'aac', temp_removed, '-y'])
    else:
        print(f"Нет удалённых кадров, пропуск ffmpeg для {removed_path}")
    os.replace(temp_cleaned, output_path)
    if removed_frames > 0:
        os.replace(temp_removed, removed_path)
    else:
        if os.path.exists(removed_path):
            os.remove(removed_path)

    return output_path, removed_path if removed_frames > 0 else None

@app.get("/", response_class=HTMLResponse)
async def main_page():
    with open("index.html", "r") as f:
        return f.read()

@app.post("/upload-video/")
async def upload_video(
    file: UploadFile = File(...),
    min_size: int = Form(500),
    max_size: int = Form(50000),
    threshold: int = Form(25),
    visualize_removed: bool = Form(False)
):
    file_id = str(uuid.uuid4())
    input_path = UPLOAD_DIR / f"{file_id}_{file.filename}"
    output_path = PROCESSED_DIR / f"processed_{file_id}_{file.filename}"
    removed_path = PROCESSED_DIR / f"removed_{file_id}_{file.filename}"

    with input_path.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    cleaned_path, removed_path = process_video(
        str(input_path),
        str(output_path),
        str(removed_path),
        min_size,
        max_size,
        threshold,
        visualize_removed
    )

    vis_files = []
    if visualize_removed:
        vis_files = [f for f in os.listdir(VIS_DIR) if f.endswith('.jpg')]

    response = {"cleaned_filename": f"processed_{file_id}_{file.filename}"}
    if removed_path:
        response["removed_filename"] = f"removed_{file_id}_{file.filename}"
    response["visualizations"] = vis_files
    return response

@app.get("/processed/{filename}")
async def get_processed_video(filename: str):
    file_path = PROCESSED_DIR / filename
    if file_path.exists():
        return FileResponse(file_path)
    return {"error": "File not found"}

@app.get("/visualizations/{filename}")
async def get_visualization(filename: str):
    file_path = VIS_DIR / filename
    if file_path.exists():
        return FileResponse(file_path)
    return {"error": "File not found"}

@app.get("/list-visualizations/")
async def list_visualizations():
    vis_files = [f for f in os.listdir(VIS_DIR) if f.endswith('.jpg')]
    return {"visualizations": vis_files}