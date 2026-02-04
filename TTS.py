import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
import pyttsx3
import threading
import time
import re

import asyncio
import edge_tts
import os
import tempfile

# A small curated set of nice-sounding neural voices.[web:48]
NEURAL_VOICES = {
    "Jenny (US Female)": "en-US-JennyNeural",
    "Guy (US Male)": "en-US-GuyNeural",
    "Aria (US Female)": "en-US-AriaNeural",
    "Emma (UK Female)": "en-GB-EmmaNeural",
    "Ryan (UK Male)": "en-GB-RyanNeural",
}

async def _edge_tts_save_async(text, voice, filepath):
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(filepath)

def save_with_edge_tts(text, voice, filepath):
    """Blocking helper that saves neural TTS audio to filepath."""
    asyncio.run(_edge_tts_save_async(text, voice, filepath))


class TTSApp:
    def __init__(self, root):
        self.root = root
        self.root.title("🎙️ Text to Speech")
        self.root.geometry("700x500")
        self.root.minsize(500, 400)

        self.engine = pyttsx3.init()

        # playback state
        self.read_thread = None
        self.running = False
        self.paused = False
        self.stop_requested = False
        self.word_spans = []
        self.current_word_index = 0
        self.current_text = ""

        # engine choice for saving
        self.engine_choice = tk.StringVar(value="local")

        self.setup_ui()

    def setup_ui(self):
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky="nsew")

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(2, weight=1)

        ttk.Label(
            main_frame, text="🎙️ Text to Speech", font=("Arial", 16, "bold")
        ).grid(row=0, column=0, pady=10)

        ttk.Label(main_frame, text="Paste your text below:").grid(
            row=1, column=0, sticky="w"
        )

        self.text_box = scrolledtext.ScrolledText(
            main_frame, wrap=tk.WORD, height=15, font=("Arial", 10)
        )
        self.text_box.grid(row=2, column=0, sticky="nsew", pady=5)
        self.text_box.tag_configure(
            "current_word", background="#4444aa", foreground="white"
        )

        # settings frame
        settings_frame = ttk.Frame(main_frame)
        settings_frame.grid(row=3, column=0, sticky="ew", pady=10)

        ttk.Label(settings_frame, text="Speed:").pack(side=tk.LEFT, padx=5)
        self.speed_var = tk.IntVar(value=175)
        speed_spin = ttk.Spinbox(
            settings_frame, from_=100, to=300,
            textvariable=self.speed_var, width=8
        )
        speed_spin.pack(side=tk.LEFT)

        ttk.Label(settings_frame, text="Volume:").pack(side=tk.LEFT, padx=(20, 5))
        self.volume_var = tk.DoubleVar(value=0.9)
        volume_scale = tk.Scale(
            settings_frame, from_=0, to=1, resolution=0.1,
            orient=tk.HORIZONTAL, variable=self.volume_var,
            length=100, showvalue=0
        )
        volume_scale.pack(side=tk.LEFT)

        # Local voice selector (used for playback + local save)
        ttk.Label(settings_frame, text="Local voice:").pack(side=tk.LEFT, padx=(20, 5))
        self.voices = self.engine.getProperty("voices")
        voice_names = [f"{v.name[:20]}..." for v in self.voices]
        self.voice_var = tk.StringVar(
            value=voice_names[0] if voice_names else ""
        )
        voice_dropdown = ttk.Combobox(
            settings_frame, textvariable=self.voice_var,
            values=voice_names, width=20, state="readonly"
        )
        voice_dropdown.pack(side=tk.LEFT)

        # Engine & neural voice configuration (for saving)
        engine_frame = ttk.Frame(main_frame)
        engine_frame.grid(row=4, column=0, sticky="ew")

        ttk.Label(engine_frame, text="Engine for Save MP3:").pack(
            side=tk.LEFT, padx=(0, 5)
        )
        ttk.Radiobutton(
            engine_frame, text="Local", variable=self.engine_choice, value="local"
        ).pack(side=tk.LEFT)
        ttk.Radiobutton(
            engine_frame, text="Neural (better)", variable=self.engine_choice, value="neural"
        ).pack(side=tk.LEFT, padx=(5, 10))

        ttk.Label(engine_frame, text="Neural voice:").pack(side=tk.LEFT, padx=(20, 5))
        self.neural_voice_names = list(NEURAL_VOICES.keys())
        self.neural_voice_var = tk.StringVar(
            value=self.neural_voice_names[0]
        )
        neural_dropdown = ttk.Combobox(
            engine_frame, textvariable=self.neural_voice_var,
            values=self.neural_voice_names, width=22, state="readonly"
        )
        neural_dropdown.pack(side=tk.LEFT)

        # control buttons
        btn_frame = ttk.Frame(main_frame)
        btn_frame.grid(row=5, column=0, pady=10)

        ttk.Button(btn_frame, text="▶️ Play / Resume",
                   command=self.play).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="⏸ Pause",
                   command=self.pause).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="⏹ Stop",
                   command=self.stop).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="💾 Save MP3",
                   command=self.save_mp3).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="🗑️ Clear",
                   command=self.clear).pack(side=tk.LEFT, padx=5)

        self.status_var = tk.StringVar(value="Ready")
        self.status_label = ttk.Label(
            main_frame, textvariable=self.status_var,
            relief=tk.SUNKEN, anchor="w"
        )
        self.status_label.grid(row=6, column=0, sticky="ew", pady=(10, 0))

    # ---------- playback (local pyttsx3 with tracker) ----------

    def play(self):
        text = self.text_box.get("1.0", tk.END).strip()
        if not text:
            messagebox.showwarning("Empty", "Please enter some text first.")
            return

        if self.running and self.paused:
            self.paused = False
            self.status_var.set("Playing...")
            return

        if not self.running:
            self.current_text = text
            self.word_spans = self._compute_word_spans(text)
            self.current_word_index = 0
            self.stop_requested = False
            self.paused = False
            self.running = True
            self.status_var.set("Playing...")

            self.read_thread = threading.Thread(
                target=self._read_loop, daemon=True
            )
            self.read_thread.start()

    def pause(self):
        if self.running:
            self.paused = True
            self.status_var.set("Paused")

    def stop(self):
        if self.running:
            self.stop_requested = True
            self.paused = False
            self.running = False
            try:
                self.engine.stop()
            except Exception:
                pass
        self._clear_highlight()
        self.status_var.set("Stopped")

    def _compute_word_spans(self, text):
        spans = []
        for m in re.finditer(r"\S+", text):
            spans.append((m.start(), m.end()))
        return spans

    def _read_loop(self):
        self.engine.setProperty("rate", self.speed_var.get())
        self.engine.setProperty("volume", self.volume_var.get())
        voice_idx = self._get_voice_index()
        if voice_idx is not None:
            self.engine.setProperty("voice", self.voices[voice_idx].id)

        while self.running and self.current_word_index < len(self.word_spans):
            if self.stop_requested:
                break
            if self.paused:
                time.sleep(0.1)
                continue

            start_char, end_char = self.word_spans[self.current_word_index]
            word = self.current_text[start_char:end_char]

            self.root.after(0, self._highlight_and_scroll, start_char, end_char)

            self.engine.say(word)
            self.engine.runAndWait()

            self.current_word_index += 1

        self.running = False
        if not self.stop_requested:
            self.root.after(0, self._on_finished)

    def _highlight_and_scroll(self, start_char, end_char):
        self.text_box.tag_remove("current_word", "1.0", tk.END)
        start_idx = f"1.0+{start_char}c"
        end_idx = f"1.0+{end_char}c"
        self.text_box.tag_add("current_word", start_idx, end_idx)
        self.text_box.see(start_idx)

    def _clear_highlight(self):
        self.text_box.tag_remove("current_word", "1.0", tk.END)

    def _on_finished(self):
        self.status_var.set("Finished")
        self._clear_highlight()

    # ---------- save MP3 (local or neural) ----------

    def save_mp3(self):
        text = self.text_box.get("1.0", tk.END).strip()
        if not text:
            messagebox.showwarning("Empty", "Please enter some text first.")
            return

        filepath = filedialog.asksaveasfilename(
            defaultextension=".mp3",
            filetypes=[("MP3 files", "*.mp3"), ("All files", "*.*")],
            title="Save Audio"
        )
        if not filepath:
            return

        engine_mode = self.engine_choice.get()

        if engine_mode == "local":
            self.status_var.set("Saving (local voice)...")
            self.root.update()
            try:
                self.engine.setProperty("rate", self.speed_var.get())
                self.engine.setProperty("volume", self.volume_var.get())
                voice_idx = self._get_voice_index()
                if voice_idx is not None:
                    self.engine.setProperty("voice", self.voices[voice_idx].id)

                self.engine.save_to_file(text, filepath)
                self.engine.runAndWait()

                self.status_var.set(f"Saved: {filepath}")
                messagebox.showinfo("Success", f"Audio saved to:\n{filepath}")
            except Exception as e:
                self.status_var.set(f"Error: {e}")
                messagebox.showerror("Error", str(e))

        else:  # neural engine
            self.status_var.set("Saving (neural voice)...")
            self.root.update()
            try:
                label = self.neural_voice_var.get()
                voice = NEURAL_VOICES.get(label, "en-US-JennyNeural")
                save_with_edge_tts(text, voice, filepath)

                self.status_var.set(f"Saved (neural): {filepath}")
                messagebox.showinfo(
                    "Success",
                    f"Neural voice audio saved to:\n{filepath}\n\n"
                    f"Voice: {label}"
                )
            except Exception as e:
                self.status_var.set(f"Error: {e}")
                messagebox.showerror("Error", str(e))

    # ---------- helpers & clear ----------

    def _get_voice_index(self):
        try:
            name = self.voice_var.get().replace("...", "")
            for i, v in enumerate(self.voices):
                if v.name.startswith(name):
                    return i
        except Exception:
            pass
        return None

    def clear(self):
        self.stop()
        self.text_box.delete("1.0", tk.END)
        self.status_var.set("Ready")


if __name__ == "__main__":
    root = tk.Tk()
    app = TTSApp(root)
    root.mainloop()
