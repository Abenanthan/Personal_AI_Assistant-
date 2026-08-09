"""
Personal Assistant — Desktop UI
A polished CustomTkinter chat window with:
  • Live Ollama online / offline status indicator
  • Model picker (auto-populated from installed models)
  • Chat bubbles with timestamps
  • "Thinking…" indicator while the LLM is running
  • Push-to-talk mic — speak in Tamil, Tanglish or English
  • Spoken replies, with a toggle to mute them
  • Audio reminders that fire even when the window is minimised
  • LLM calls, speech recognition and TTS all on background threads —
    the UI never freezes

Threading rule for this file: anything touching a widget must go through
self.after(...), because Tk is not thread-safe and the brain, the mic and the
reminder scheduler all run on their own threads.
"""

import threading
import time

import customtkinter as ctk

import app_launcher
import reminders
import tasks
import voice
from brain import Brain
from config import ASSISTANT_NAME, OLLAMA_MODEL, SPEAK_REPLIES
from ollama_utils import ensure_ollama_running, is_ollama_running, list_models
from translate_utils import ENGLISH, detect

# ── Theme ──────────────────────────────────────────────────────────────────────
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

BG_DARK     = "#0f0f17"
BG_PANEL    = "#16161f"
BG_HEADER   = "#12121c"
BG_INPUT    = "#1c1c28"
BUBBLE_USER = "#2563eb"
BUBBLE_BOT  = "#1e1e2e"
ACCENT      = "#3b82f6"
TEXT_MAIN   = "#e2e8f0"
TEXT_DIM    = "#64748b"
TEXT_TIME   = "#475569"
GREEN       = "#22c55e"
RED         = "#ef4444"
YELLOW      = "#f59e0b"


class ChatApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(ASSISTANT_NAME)
        self.geometry("540x720")
        self.minsize(400, 540)
        self.configure(fg_color=BG_DARK)

        self.brain = None
        self._thinking_widget = None
        self._listening = False
        voice.enabled = SPEAK_REPLIES
        reminders.on_fire = self._on_reminder_fired

        self._build_header()
        self._build_chat_area()
        self._build_input_bar()

        # Disable input until Ollama is confirmed up
        self._set_input_state("disabled")
        self._add_bubble("Starting up — checking Ollama…", is_user=False, dim=True)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._startup, daemon=True).start()
        self._poll_status()

    # ── Layout builders ────────────────────────────────────────────────────────

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color=BG_HEADER, corner_radius=0, height=56)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        # App name + avatar dot
        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", padx=16, pady=0, fill="y")

        avatar = ctk.CTkLabel(
            left, text="✦", width=32, height=32,
            fg_color=ACCENT, corner_radius=8,
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="white",
        )
        avatar.pack(side="left", padx=(0, 10))

        name_block = ctk.CTkFrame(left, fg_color="transparent")
        name_block.pack(side="left")
        ctk.CTkLabel(
            name_block, text=ASSISTANT_NAME,
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=TEXT_MAIN,
        ).pack(anchor="w")
        ctk.CTkLabel(
            name_block, text="AI Assistant",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_DIM,
        ).pack(anchor="w")

        # Status indicator (right side)
        right = ctk.CTkFrame(header, fg_color="transparent")
        right.pack(side="right", padx=16, fill="y")

        self.status_dot = ctk.CTkLabel(
            right, text="●", text_color=YELLOW,
            font=ctk.CTkFont(size=13),
        )
        self.status_dot.pack(side="left", padx=(0, 4))
        self.status_label = ctk.CTkLabel(
            right, text="Checking",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_DIM,
        )
        self.status_label.pack(side="left")

        # Mute toggle. Voice is the point of the app, so it reads as an on/off
        # speaker rather than hiding in a settings menu.
        self.speaker_button = ctk.CTkButton(
            right,
            text="🔊" if voice.enabled else "🔇",
            width=32, height=32,
            fg_color="transparent",
            hover_color="#1e1e30",
            font=ctk.CTkFont(size=15),
            corner_radius=8,
            command=self._toggle_speaker,
        )
        self.speaker_button.pack(side="left", padx=(10, 0))

    def _build_chat_area(self):
        # Separator line
        sep = ctk.CTkFrame(self, fg_color="#1e1e30", height=1, corner_radius=0)
        sep.pack(fill="x")

        # Model picker bar
        picker_bar = ctk.CTkFrame(self, fg_color=BG_PANEL, corner_radius=0, height=42)
        picker_bar.pack(fill="x")
        picker_bar.pack_propagate(False)

        ctk.CTkLabel(
            picker_bar, text="Model",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_DIM,
        ).pack(side="left", padx=(14, 6), pady=8)

        self.model_var = ctk.StringVar(value=OLLAMA_MODEL)
        self.model_picker = ctk.CTkOptionMenu(
            picker_bar,
            variable=self.model_var,
            values=[OLLAMA_MODEL],
            command=self._on_model_change,
            width=190, height=28,
            fg_color="#1a1a2e",
            button_color="#252540",
            button_hover_color="#2d2d55",
            dropdown_fg_color="#1a1a2e",
            text_color=TEXT_MAIN,
            font=ctk.CTkFont(size=12),
        )
        self.model_picker.pack(side="left", padx=(0, 6), pady=7)

        self.refresh_btn = ctk.CTkButton(
            picker_bar, text="↻", width=28, height=28,
            fg_color="#1a1a2e", hover_color="#252540",
            text_color=TEXT_DIM,
            font=ctk.CTkFont(size=14),
            corner_radius=6,
            command=self._refresh_model_list,
        )
        self.refresh_btn.pack(side="left", pady=7)

        # Separator
        ctk.CTkFrame(self, fg_color="#1e1e30", height=1, corner_radius=0).pack(fill="x")

        # Scrollable chat area
        self.chat_frame = ctk.CTkScrollableFrame(
            self, fg_color=BG_DARK,
            scrollbar_button_color="#2a2a3e",
            scrollbar_button_hover_color=ACCENT,
        )
        self.chat_frame.pack(fill="both", expand=True, padx=0, pady=0)
        self.chat_frame.columnconfigure(0, weight=1)

    def _build_input_bar(self):
        # Separator
        ctk.CTkFrame(self, fg_color="#1e1e30", height=1, corner_radius=0).pack(fill="x")

        bar = ctk.CTkFrame(self, fg_color=BG_INPUT, corner_radius=0, height=64)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=12, pady=10)

        self.entry = ctk.CTkEntry(
            inner,
            placeholder_text="Message the assistant…",
            placeholder_text_color=TEXT_DIM,
            fg_color="#1a1a2e",
            border_color="#252540",
            border_width=1,
            text_color=TEXT_MAIN,
            font=ctk.CTkFont(size=13),
            height=40,
            corner_radius=10,
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self.send_message())

        self.send_button = ctk.CTkButton(
            inner,
            text="Send",
            width=70, height=40,
            fg_color=ACCENT,
            hover_color="#1d4ed8",
            text_color="white",
            font=ctk.CTkFont(size=13, weight="bold"),
            corner_radius=10,
            command=self.send_message,
        )
        self.send_button.pack(side="right")

        self.mic_button = ctk.CTkButton(
            inner,
            text="🎙",
            width=44, height=40,
            fg_color="#252540",
            hover_color="#2d2d55",
            text_color=TEXT_MAIN,
            font=ctk.CTkFont(size=16),
            corner_radius=10,
            command=self.start_listening,
        )
        self.mic_button.pack(side="right", padx=(0, 8))

    # ── Ollama status ──────────────────────────────────────────────────────────

    def _poll_status(self):
        online = is_ollama_running()
        if online:
            self.status_dot.configure(text_color=GREEN)
            self.status_label.configure(text="Online")
        else:
            self.status_dot.configure(text_color=RED)
            self.status_label.configure(text="Offline")
        self.after(5000, self._poll_status)

    # ── Model picker ───────────────────────────────────────────────────────────

    def _refresh_model_list(self):
        models = list_models()
        if not models:
            models = [OLLAMA_MODEL]
        self.model_picker.configure(values=models)
        current = self.model_var.get()
        if current not in models:
            self.model_var.set(models[0])
            if self.brain:
                self.brain.set_model(models[0])

    def _on_model_change(self, selected: str):
        if self.brain:
            self.brain.set_model(selected)
            self._add_bubble(
                f"Switched to {selected}. Conversation history cleared.",
                is_user=False, dim=True,
            )

    # ── Startup ────────────────────────────────────────────────────────────────

    def _startup(self):
        ready = ensure_ollama_running()
        if ready:
            model = self.model_var.get()
            self.brain = Brain(model=model)
            self.after(0, self._on_ready)
        else:
            self.after(0, self._on_ollama_missing)

    def _on_ready(self):
        self._clear_chat()
        greeting = f"Hey! I'm {ASSISTANT_NAME}. What can I help you with?"
        self._add_bubble(greeting, is_user=False)
        self._set_input_state("normal")
        self._refresh_model_list()
        self.entry.focus()

        # Re-arm anything that was still pending when the app last closed, and
        # fire whatever was missed in the meantime.
        reminders.start()

        # Both of these are slow on first use — the Whisper weights take a few
        # seconds to load and Get-StartApps takes a second or two. Doing them
        # now means the first mic press and the first "open X" feel instant.
        voice.preload_recognizer()
        app_launcher.warm_cache()

        voice.speak(greeting, ENGLISH)

        if not voice.microphone_available():
            self._add_bubble(
                "I can't see a microphone, so the mic button won't do anything. "
                "Typing works exactly the same.",
                is_user=False, dim=True,
            )

    def _on_ollama_missing(self):
        self._clear_chat()
        self._add_bubble(
            "⚠️  Can't reach Ollama.\n\n"
            "1. Install it from https://ollama.com\n"
            "2. Run:  ollama pull llama3.1\n"
            "3. Restart this app.",
            is_user=False,
        )

    # ── Messaging ──────────────────────────────────────────────────────────────

    def _set_input_state(self, state: str):
        self.entry.configure(state=state)
        self.send_button.configure(state=state)

    def send_message(self):
        text = self.entry.get().strip()
        if not text or self.brain is None:
            return
        self.entry.delete(0, "end")
        self._submit(text)

    def _submit(self, text: str):
        """Shared by typing and speaking — everything downstream is identical."""
        self._add_bubble(text, is_user=True)

        # A new request cancels whatever is still being said, so the assistant
        # doesn't keep talking over you after you've moved on.
        voice.stop()

        # Fast-path: obvious commands don't need the LLM at all. quick_match
        # returns text already in the user's language.
        quick = tasks.quick_match(text)
        if quick:
            self._add_bubble(quick, is_user=False)
            voice.speak(quick, detect(text))
            return

        self._set_input_state("disabled")
        self._show_thinking()
        threading.Thread(target=self._get_reply, args=(text,), daemon=True).start()

    def _get_reply(self, user_text: str):
        try:
            reply_text, actions, language = self.brain.reply(user_text)
        except Exception as e:
            reply_text, actions, language = f"⚠️  Error talking to model: {e}", [], ENGLISH

        for action in actions:
            status = tasks.run(action)
            reply_text += f"\n\n({status})"

        self.after(0, self._hide_thinking)
        self.after(0, self._add_bubble, reply_text, False)
        self.after(0, lambda: self._set_input_state("normal"))
        self.after(0, lambda: self.entry.focus())
        # Spoken off the worker thread — voice.speak only queues, it doesn't block.
        voice.speak(reply_text, language)

    def _on_reminder_fired(self, message: str, language: str):
        # reminders.py has already chimed and spoken this; we only display it.
        self.after(0, self._add_bubble, message, False)

    # ── Voice ──────────────────────────────────────────────────────────────────

    def _toggle_speaker(self):
        voice.enabled = not voice.enabled
        self.speaker_button.configure(text="🔊" if voice.enabled else "🔇")
        if not voice.enabled:
            voice.stop()

    def start_listening(self):
        if self._listening or self.brain is None:
            return
        self._listening = True
        # Don't record the assistant's own voice back into the mic.
        voice.stop()
        self.mic_button.configure(text="●", fg_color=RED)
        self._set_input_state("disabled")
        self.entry.configure(placeholder_text="Listening… speak now")
        threading.Thread(target=self._listen_worker, daemon=True).start()

    def _listen_worker(self):
        audio = voice.listen()
        if audio:
            self.after(0, lambda: self.entry.configure(placeholder_text="Transcribing…"))
            text, _detected = voice.transcribe(audio)
        else:
            text = ""
        self.after(0, self._on_heard, text)

    def _on_heard(self, text: str):
        self._listening = False
        self.mic_button.configure(text="🎙", fg_color="#252540")
        self.entry.configure(placeholder_text="Message the assistant…")
        self._set_input_state("normal")

        if not text.strip():
            self._add_bubble(
                "I didn't catch that — try again a bit closer to the mic.",
                is_user=False, dim=True,
            )
            return
        self._submit(text.strip())

    def _on_close(self):
        voice.stop()
        reminders.shutdown()
        self.destroy()

    # ── Thinking indicator ─────────────────────────────────────────────────────

    def _show_thinking(self):
        self._remove_thinking()
        frame = ctk.CTkFrame(
            self.chat_frame, fg_color="transparent", corner_radius=0,
        )
        frame.pack(fill="x", padx=14, pady=(2, 6), anchor="w")

        self._thinking_dot_labels = []
        dots_row = ctk.CTkFrame(frame, fg_color=BUBBLE_BOT, corner_radius=14)
        dots_row.pack(anchor="w")

        for _ in range(3):
            lbl = ctk.CTkLabel(
                dots_row, text="●",
                font=ctk.CTkFont(size=11),
                text_color=TEXT_DIM,
                padx=5, pady=8,
            )
            lbl.pack(side="left")
            self._thinking_dot_labels.append(lbl)

        self._thinking_widget = frame
        self._animate_thinking(0)
        self.chat_frame._parent_canvas.yview_moveto(1.0)

    def _animate_thinking(self, step: int):
        if self._thinking_widget is None:
            return
        try:
            for i, lbl in enumerate(self._thinking_dot_labels):
                lbl.configure(text_color=ACCENT if i == step % 3 else TEXT_DIM)
            self.after(400, self._animate_thinking, step + 1)
        except Exception:
            pass

    def _hide_thinking(self):
        self._remove_thinking()

    def _remove_thinking(self):
        if self._thinking_widget:
            try:
                self._thinking_widget.destroy()
            except Exception:
                pass
            self._thinking_widget = None

    # ── Chat bubbles ───────────────────────────────────────────────────────────

    def _clear_chat(self):
        for w in self.chat_frame.winfo_children():
            w.destroy()

    def _add_bubble(self, text: str, is_user: bool, dim: bool = False):
        is_user_bool = bool(is_user)   # guard against tkinter passing tk.Event
        anchor = "e" if is_user_bool else "w"
        bg     = BUBBLE_USER if is_user_bool else BUBBLE_BOT
        fg     = "white" if is_user_bool else (TEXT_DIM if dim else TEXT_MAIN)
        pad_x  = (80, 14) if is_user_bool else (14, 80)

        outer = ctk.CTkFrame(self.chat_frame, fg_color="transparent")
        outer.pack(fill="x", padx=0, pady=(2, 0))

        bubble = ctk.CTkLabel(
            outer,
            text=text,
            fg_color=bg,
            corner_radius=16,
            justify="left",
            wraplength=340,
            padx=14,
            pady=10,
            text_color=fg,
            font=ctk.CTkFont(family="Segoe UI", size=13),
        )
        bubble.pack(anchor=anchor, padx=pad_x)

        # Timestamp
        ts = time.strftime("%H:%M")
        ctk.CTkLabel(
            outer,
            text=ts,
            font=ctk.CTkFont(size=10),
            text_color=TEXT_TIME,
        ).pack(anchor=anchor, padx=(18 if not is_user_bool else 0, 0 if not is_user_bool else 18), pady=(1, 6))

        self.chat_frame._parent_canvas.yview_moveto(1.0)


if __name__ == "__main__":
    app = ChatApp()
    app.mainloop()