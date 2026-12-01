"""Interface Windows de Montage Vidéo Automatique."""
import os
from pathlib import Path
from queue import Empty, Queue
import tempfile
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from editor import Segment, analyze, dependencies, export, probe, render, timestamp


class App:
    def __init__(self, root):
        self.root = root
        root.title("Montage Vidéo Automatique")
        root.geometry("1000x660")
        root.minsize(760, 550)
        self.source = None
        self.clips = {}
        self.events = Queue()
        self.buttons = []
        self.previews = tempfile.TemporaryDirectory(prefix="montage-video-apercus-")

        panel = ttk.Frame(root, padding=16)
        panel.pack(fill="both", expand=True)
        self.button(panel, "Ouvrir une vidéo OBS", self.open_video).pack(anchor="w")
        self.filename = tk.StringVar(value="Choisis un fichier MKV, MP4 ou MOV.")
        ttk.Label(panel, textvariable=self.filename).pack(anchor="w", pady=6)

        tracks = ttk.Frame(panel)
        tracks.pack(fill="x", pady=4)
        ttk.Label(tracks, text="Voix à transcrire").pack(side="left")
        self.mic = ttk.Combobox(tracks, state="readonly", width=23)
        self.mic.pack(side="left", padx=8)
        ttk.Label(tracks, text="Audio de l’export").pack(side="left")
        self.mix = ttk.Combobox(tracks, state="readonly", width=23)
        self.mix.pack(side="left", padx=8)
        self.add_mic = tk.BooleanVar()
        ttk.Checkbutton(tracks, text="Ajouter la voix au mix", variable=self.add_mic).pack(side="left")

        scope = ttk.Frame(panel)
        scope.pack(fill="x", pady=8)
        self.start = self.entry(scope, "À partir de (s)", "0")
        self.length = self.entry(scope, "Durée du test (s, 0 = tout)", "60")
        self.button(scope, "Analyser", self.start_analysis).pack(side="left", padx=8)

        table = ttk.Frame(panel)
        table.pack(fill="both", expand=True)
        self.rows = ttk.Treeview(table, columns=("keep", "start", "end", "score", "text"),
                                 show="headings", selectmode="extended")
        for key, label, width in (
            ("keep", "Garder", 65), ("start", "Début", 105), ("end", "Fin", 105),
            ("score", "Score", 55), ("text", "Transcription ou motif", 480)
        ):
            self.rows.heading(key, text=label)
            self.rows.column(key, width=width, minwidth=width if key != "text" else 140, stretch=key == "text")
        self.rows.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(table, orient="vertical", command=self.rows.yview)
        scrollbar.pack(side="right", fill="y")
        self.rows.configure(yscrollcommand=scrollbar.set)
        self.rows.bind("<<TreeviewSelect>>", self.show_range)

        edit = ttk.Frame(panel)
        edit.pack(fill="x", pady=8)
        self.button(edit, "Garder / retirer", self.toggle).pack(side="left", padx=(0, 8))
        self.clip_start = self.entry(edit, "Début (s)", "")
        self.clip_end = self.entry(edit, "Fin (s)", "")
        self.button(edit, "Appliquer", self.edit_clip).pack(side="left", padx=3)
        self.button(edit, "Ajouter", lambda: self.edit_clip(add=True)).pack(side="left", padx=3)
        self.button(edit, "Voir l’extrait", self.preview).pack(side="left", padx=3)

        bar = ttk.Frame(panel)
        bar.pack(fill="x")
        self.youtube = tk.BooleanVar(value=True)
        self.shorts = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="YouTube 1080p", variable=self.youtube).pack(side="left")
        ttk.Checkbutton(bar, text="Shorts sous-titrés", variable=self.shorts).pack(side="left", padx=8)
        self.button(bar, "Exporter les segments validés", self.start_export).pack(side="right")

        self.status = tk.StringVar(value="Prêt. Commence par un extrait de 60 secondes.")
        ttk.Label(panel, textvariable=self.status, wraplength=720).pack(anchor="w", pady=(10, 0))
        root.after(100, self.poll)
        self.background(dependencies, lambda _: self.status.set("Dépendances disponibles. Ouvre une vidéo OBS."))

    def button(self, parent, label, action):
        button = ttk.Button(parent, text=label, command=action)
        self.buttons.append(button)
        return button

    def entry(self, parent, label, initial):
        ttk.Label(parent, text=label).pack(side="left", padx=(0, 4))
        value = tk.StringVar(value=initial)
        ttk.Entry(parent, width=8, textvariable=value).pack(side="left", padx=(0, 8))
        return value

    def background(self, task, callback):
        for button in self.buttons:
            button.state(["disabled"])

        def work():
            try:
                self.events.put(("done", (callback, task())))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        Thread(target=work, daemon=True).start()

    def report(self, text):
        self.events.put(("status", text))

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "status":
                    self.status.set(value)
                    continue
                for button in self.buttons:
                    button.state(["!disabled"])
                if kind == "done":
                    callback, result = value
                    callback(result)
                else:
                    self.status.set("Opération interrompue.")
                    messagebox.showerror("Montage Vidéo Automatique", value)
        except Empty:
            pass
        self.root.after(100, self.poll)

    def open_video(self):
        path = filedialog.askopenfilename(filetypes=[("Vidéos OBS", "*.mkv *.mp4 *.mov *.ts"), ("Tous les fichiers", "*")])
        if not path:
            return

        def loaded(info):
            self.source = Path(path).resolve()
            self.duration, tracks = info
            self.filename.set(f"{self.source.name}  ·  {timestamp(self.duration)}  ·  {len(tracks)} piste(s) audio")
            for control in (self.mic, self.mix):
                control["values"] = tracks
                control.current(0)
            for index, name in enumerate(tracks):
                if any(word in name.casefold() for word in ("mic", "voix", "voice")):
                    self.mic.current(index)
                    break
            self.add_mic.set(False)
            self.clips.clear()
            self.rows.delete(*self.rows.get_children())
            self.transcript = []
            self.status.set("Choisis la piste micro si elle est séparée. Valide les extraits après analyse.")

        self.background(lambda: probe(path), loaded)

    def start_analysis(self):
        if not self.source:
            return
        try:
            start, length = float(self.start.get().replace(",", ".")), float(self.length.get().replace(",", "."))
            if not (0 <= start < self.duration and 0 <= length < float("inf")):
                raise ValueError
        except ValueError:
            messagebox.showerror("Analyse", "Indique un début dans la vidéo et une durée positive ou nulle.")
            return
        end = min(start + length, self.duration) if length else self.duration
        source, mic = self.source, self.mic.current()

        def reviewed(result):
            self.transcript, silences, picks = result
            self.clips.clear()
            self.rows.delete(*self.rows.get_children())
            for segment, score, reason in picks:
                row = self.rows.insert("", "end")
                self.clips[row] = (segment, False, score, reason)
                self.update_row(row)
            self.status.set(f"{len(picks)} proposition(s), {len(silences)} silence(s). "
                            "Sélectionne les lignes à garder ou ajoute un passage manuellement.")

        self.background(lambda: analyze(source, mic, start, end, self.report), reviewed)

    def update_row(self, row):
        clip, keep, score, reason = self.clips[row]
        self.rows.item(row, values=("Oui" if keep else "—", timestamp(clip.start),
                                    timestamp(clip.end), f"{score:.1f}", clip.text or reason))

    def show_range(self, _event):
        rows = self.rows.selection()
        if rows and rows[0] in self.clips:
            clip = self.clips[rows[0]][0]
            self.clip_start.set(f"{clip.start:.3f}")
            self.clip_end.set(f"{clip.end:.3f}")

    def toggle(self):
        for row in self.rows.selection():
            clip, keep, score, reason = self.clips[row]
            self.clips[row] = (clip, not keep, score, reason)
            self.update_row(row)

    def edit_clip(self, add=False):
        rows = self.rows.selection()
        if not self.source or (not add and len(rows) != 1):
            return
        try:
            start = float(self.clip_start.get().replace(",", "."))
            end = float(self.clip_end.get().replace(",", "."))
            if not 0 <= start < end <= self.duration:
                raise ValueError
        except ValueError:
            messagebox.showerror("Segment", "Indique deux temps valides en secondes dans la vidéo.")
            return
        row = self.rows.insert("", "end") if add else rows[0]
        self.clips[row] = (Segment(start, end), True, 0, "Sélection manuelle")
        self.update_row(row)

    def audio(self):
        mix, mic = self.mix.current(), self.mic.current()
        if self.add_mic.get() and mix != mic:
            return [(mix, -9), (mic, 0)]
        return [(mix, 0)]

    def preview(self):
        rows = self.rows.selection()
        if not self.source or len(rows) != 1:
            messagebox.showinfo("Aperçu", "Sélectionne une proposition à prévisualiser.")
            return
        source, audio = self.source, self.audio()
        clip = self.clips[rows[0]][0]
        folder = Path(self.previews.name)

        def create():
            with tempfile.NamedTemporaryFile(dir=folder, suffix=".mp4", delete=False) as file:
                target = Path(file.name)
            self.report("Préparation de l’aperçu…")
            render(source, clip, audio, target, folder, "libx264", preview=True)
            return target

        def play(target):
            try:
                os.startfile(str(target))
                self.status.set("Aperçu ouvert dans le lecteur Windows.")
            except OSError as exc:
                messagebox.showerror("Aperçu", str(exc))

        self.background(create, play)

    def start_export(self):
        clips = sorted((clip for clip, keep, _, _ in self.clips.values() if keep), key=lambda s: s.start)
        youtube, shorts = self.youtube.get(), self.shorts.get()
        if not clips or not (youtube or shorts):
            messagebox.showinfo("Export", "Valide au moins un segment et coche un format.")
            return
        if any(a.end > b.start for a, b in zip(clips, clips[1:])):
            messagebox.showerror("Export", "Ajuste les segments validés qui se chevauchent.")
            return
        if shorts and any(s.end - s.start > 60 for s in clips):
            messagebox.showerror("Shorts", "Raccourcis les segments à 60 secondes ou décoche Shorts.")
            return
        destination = filedialog.askdirectory(title="Choisir le dossier des exports")
        if not destination:
            return
        source, audio, transcript = self.source, self.audio(), self.transcript

        def finished(folder):
            self.status.set(f"Export terminé. {folder}")
            messagebox.showinfo("Export terminé", str(folder))

        self.background(lambda: export(source, clips, audio, transcript,
                                       destination, youtube, shorts, self.report), finished)


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
