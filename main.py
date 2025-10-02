import cv2
import numpy as np
import os
import customtkinter as ctk
from tkinter import filedialog, messagebox
import sys  # Для обработки ошибок

def process_video(input_video, output_video, removed_video, min_size, max_size, threshold, visualize_removed):
    try:
        cap = cv2.VideoCapture(input_video)
        if not cap.isOpened():
            return "Error opening video file."

        ret, background = cap.read()
        if not ret:
            return "Error reading first frame."

        background_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)

        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')

        cleaned_out = cv2.VideoWriter(output_video, fourcc, fps, (frame_width, frame_height))
        removed_out = cv2.VideoWriter(removed_video, fourcc, fps, (frame_width, frame_height))

        cleaned_out.write(background)

        if visualize_removed:
            vis_dir = 'removed_frames_vis'
            os.makedirs(vis_dir, exist_ok=True)
            vis_frame_count = 0

        kernel = np.ones((5, 5), np.uint8)

        frame_num = 1
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            frame_num += 1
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
                removed_out.write(frame)
                if visualize_removed:
                    cv2.imwrite(os.path.join(vis_dir, f'frame_{vis_frame_count:05d}.jpg'), vis_frame)
                    vis_frame_count += 1
            else:
                cleaned_out.write(frame)

        cap.release()
        cleaned_out.release()
        removed_out.release()

        msg = f"Cleaned video saved to: {output_video}\nRemoved fragments saved to: {removed_video}"
        if visualize_removed:
            msg += f"\nVisualized removed frames saved to: {vis_dir}"
        return msg
    except Exception as e:
        return f"Processing error: {str(e)}"

class VideoCleanerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Set dark theme
        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("dark-blue")

        self.title("Video Cleaner")
        self.geometry("600x400")

        # Фикс для кнопки закрытия
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        # Main layout
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(7, weight=1)

        # Input video
        ctk.CTkLabel(self, text="Input Video:").grid(row=0, column=0, padx=10, pady=5, sticky="e")
        self.input_var = ctk.StringVar(value="")
        self.input_entry = ctk.CTkEntry(self, textvariable=self.input_var, width=300)
        self.input_entry.grid(row=0, column=1, padx=10, pady=5)
        ctk.CTkButton(self, text="Browse", command=self.browse_input).grid(row=0, column=2, padx=10, pady=5)

        # Output video
        ctk.CTkLabel(self, text="Output Cleaned Video:").grid(row=1, column=0, padx=10, pady=5, sticky="e")
        self.output_var = ctk.StringVar(value="cleaned.mp4")
        self.output_entry = ctk.CTkEntry(self, textvariable=self.output_var, width=300)
        self.output_entry.grid(row=1, column=1, padx=10, pady=5)
        ctk.CTkButton(self, text="Browse", command=self.browse_output).grid(row=1, column=2, padx=10, pady=5)

        # Removed video
        ctk.CTkLabel(self, text="Removed Fragments Video:").grid(row=2, column=0, padx=10, pady=5, sticky="e")
        self.removed_var = ctk.StringVar(value="removed.mp4")
        self.removed_entry = ctk.CTkEntry(self, textvariable=self.removed_var, width=300)
        self.removed_entry.grid(row=2, column=1, padx=10, pady=5)
        ctk.CTkButton(self, text="Browse", command=self.browse_removed).grid(row=2, column=2, padx=10, pady=5)

        # Parameters
        ctk.CTkLabel(self, text="Min Object Size:").grid(row=3, column=0, padx=10, pady=5, sticky="e")
        self.min_size_var = ctk.StringVar(value="1000")
        ctk.CTkEntry(self, textvariable=self.min_size_var, width=100).grid(row=3, column=1, padx=10, pady=5, sticky="w")

        ctk.CTkLabel(self, text="Max Object Size:").grid(row=4, column=0, padx=10, pady=5, sticky="e")
        self.max_size_var = ctk.StringVar(value="1000000")
        ctk.CTkEntry(self, textvariable=self.max_size_var, width=100).grid(row=4, column=1, padx=10, pady=5, sticky="w")

        ctk.CTkLabel(self, text="Threshold:").grid(row=5, column=0, padx=10, pady=5, sticky="e")
        self.threshold_var = ctk.StringVar(value="30")
        ctk.CTkEntry(self, textvariable=self.threshold_var, width=100).grid(row=5, column=1, padx=10, pady=5, sticky="w")

        # Visualize checkbox
        self.visualize_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(self, text="Visualize Removed Frames", variable=self.visualize_var).grid(row=6, column=1, padx=10, pady=5)

        # Process button
        ctk.CTkButton(self, text="Process Video", command=self.process).grid(row=7, column=1, padx=10, pady=10)

    def on_closing(self):
        """Обработчик закрытия окна"""
        self.quit()
        self.destroy()

    def browse_input(self):
        try:
            file = filedialog.askopenfilename(filetypes=[("Video files", "*.mp4 *.avi *.mov")])
            if file:
                self.input_var.set(file)
        except Exception as e:
            messagebox.showerror("Error", f"File dialog error: {str(e)}\nTry running from Windows Python.")

    def browse_output(self):
        try:
            file = filedialog.asksaveasfilename(defaultextension=".mp4", filetypes=[("MP4 files", "*.mp4")])
            if file:
                self.output_var.set(file)
        except Exception as e:
            messagebox.showerror("Error", f"File dialog error: {str(e)}")

    def browse_removed(self):
        try:
            file = filedialog.asksaveasfilename(defaultextension=".mp4", filetypes=[("MP4 files", "*.mp4")])
            if file:
                self.removed_var.set(file)
        except Exception as e:
            messagebox.showerror("Error", f"File dialog error: {str(e)}")

    def process(self):
        input_video = self.input_var.get()
        output_video = self.output_var.get()
        removed_video = self.removed_var.get()
        try:
            min_size = int(self.min_size_var.get())
            max_size = int(self.max_size_var.get())
            threshold = int(self.threshold_var.get())
        except ValueError:
            messagebox.showerror("Error", "Invalid parameter values.")
            return
        visualize_removed = self.visualize_var.get()

        if not input_video:
            messagebox.showerror("Error", "Please select an input video.")
            return

        result = process_video(input_video, output_video, removed_video, min_size, max_size, threshold, visualize_removed)
        if result.startswith("Error") or "error" in result.lower():
            messagebox.showerror("Error", result)
        else:
            messagebox.showinfo("Success", result)
            if messagebox.askyesno("Preview", "Do you want to preview the cleaned video?"):
                try:
                    if os.name == 'nt':  # Windows
                        os.startfile(output_video)
                    else:  # macOS/Linux
                        os.system(f'open "{output_video}"')  # Или 'xdg-open' для Linux
                except Exception as e:
                    messagebox.showerror("Preview Error", f"Cannot open video: {str(e)}")

if __name__ == "__main__":
    try:
        app = VideoCleanerApp()
        app.mainloop()
    except Exception as e:
        print(f"GUI error: {e}")
        print("Run from Windows Python for GUI support.")
        sys.exit(1)