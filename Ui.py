"""
Personal Assistant — Desktop UI

A CustomTkinter chat window with:
  • Push-to-talk mic — speak in Tamil, Tanglish or English
  • Spoken replies, with a mute toggle
  • A live badge showing which brain answered (Gemini or the local model)
  • Settings panel — brain, API key, voices with preview, personality
  • Profile panel — everything it knows about you, fully editable
  • Audio reminders that fire even when the window is minimised

Threading rule for this file: anything touching a widget must go through
self.after(...), because Tk is not thread-safe and the brain, the mic and the
reminder scheduler all run on their own threads.
"""

import threading
import time

import customtkinter as ctk

import app_launcher
import llm
import panels
import reminders
import settings
import tasks
import voice
from brain import Brain
from config import ASSISTANT_NAME
from ollama_utils import ensure_ollama_running, is_ollama_running
from theme import (
    ACCENT, BG_DARK, BG_HEADER, BG_INPUT, BG_PANEL, BORDER, BUBBLE_BOT,
    BUBBLE_USER, GREEN, HOVER, RED, TEXT_DIM, TEXT_MAIN, TEXT_TIME, YELLOW,
)
from translate_utils import ENGLISH, detect

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

SEPARATOR = "#1e1e30"


class ChatApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(ASSISTANT_NAME)
        self.geometry("560x760")
        self.minsize(430, 560)
        self.configure(fg_color=BG_DARK)

        self.brain = None
        self._thinking_widget = None
        self._listening = False
        self._settings_window = None
        self._profile_window = None

        voice.enabled = settings.get("speak_replies")
        reminders.on_fire = self._on_reminder_fired

        self._build_header()
        self._build_toolbar()
        self._build_chat_area()
        self._build_input_bar()

        self._set_input_state("disabled")
        self._add_bubble("Starting up…", is_user=False, dim=True)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._startup, daemon=True).start()
        self._poll_status()

    # ── Layout builders ────────────────────────────────────────────────────────

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color=BG_HEADER, corner_radius=0, height=56)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", padx=16, pady=0, fill="y")

        ctk.CTkLabel(
            left, text="✦", width=32, height=32,
            fg_color=ACCENT, corner_radius=8,
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="white",
        ).pack(side="left", padx=(0, 10))

        name_block = ctk.CTkFrame(left, fg_color="transparent")
        name_block.pack(side="left")
        ctk.CTkLabel(
            name_block, text=ASSISTANT_NAME,
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=TEXT_MAIN,
        ).pack(anchor="w")
        self.subtitle = ctk.CTkLabel(
            name_block, text="AI Assistant",
            font=ctk.CTkFont(size=11), text_color=TEXT_DIM,
        )
        self.subtitle.pack(anchor="w")

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.pack(side="right", padx=16, fill="y")

        self.status_dot = ctk.CTkLabel(
            right, text="●", text_color=YELLOW, font=ctk.CTkFont(size=13),
        )
        self.status_dot.pack(side="left", padx=(0, 4))
        self.status_label = ctk.CTkLabel(
            right, text="Checking", font=ctk.CTkFont(size=12), text_color=TEXT_DIM,
        )
        self.status_label.pack(side="left")

        self.speaker_button = ctk.CTkButton(
            right, text="🔊" if voice.enabled else "🔇",
            width=32, height=32,
            fg_color="transparent", hover_color=SEPARATOR,
            font=ctk.CTkFont(size=15), corner_radius=8,
            command=self._toggle_speaker,
        )
        self.speaker_button.pack(side="left", padx=(10, 0))

    def _build_toolbar(self):
        ctk.CTkFrame(self, fg_color=SEPARATOR, height=1, corner_radius=0).pack(fill="x")

        bar = ctk.CTkFrame(self, fg_color=BG_PANEL, corner_radius=0, height=42)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        # Which brain actually answered. Worth surfacing: when Gemini falls back
        # to the local model, Tamil quality drops noticeably, and without this
        # the user would just think the assistant got worse for no reason.
        self.backend_badge = ctk.CTkLabel(
            bar, text="", font=ctk.CTkFont(size=11), text_color=TEXT_DIM,
        )
        self.backend_badge.pack(side="left", padx=(14, 0), pady=8)

        for text, command in (
            ("Profile", self.open_profile),
            ("⚙ Settings", self.open_settings),
        ):
            ctk.CTkButton(
                bar, text=text, width=78, height=28,
                fg_color="transparent", hover_color=HOVER,
                text_color=TEXT_MAIN, font=ctk.CTkFont(size=12),
                corner_radius=6, border_width=1, border_color=BORDER,
                command=command,
            ).pack(side="right", padx=(6, 14 if text.startswith("⚙") else 0), pady=7)

    def _build_chat_area(self):
        ctk.CTkFrame(self, fg_color=SEPARATOR, height=1, corner_radius=0).pack(fill="x")

        self.chat_frame = ctk.CTkScrollableFrame(
            self, fg_color=BG_DARK,
            scrollbar_button_color="#2a2a3e",
            scrollbar_button_hover_color=ACCENT,
        )
        self.chat_frame.pack(fill="both", expand=True, padx=0, pady=0)
        self.chat_frame.columnconfigure(0, weight=1)

    def _build_input_bar(self):
        ctk.CTkFrame(self, fg_color=SEPARATOR, height=1, corner_radius=0).pack(fill="x")

        bar = ctk.CTkFrame(self, fg_color=BG_INPUT, corner_radius=0, height=64)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=12, pady=10)

        self.entry = ctk.CTkEntry(
            inner,
            placeholder_text="Message the assistant…",
            placeholder_text_color=TEXT_DIM,
            fg_color="#1a1a2e", border_color=BORDER, border_width=1,
            text_color=TEXT_MAIN, font=ctk.CTkFont(size=13),
            height=40, corner_radius=10,
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self.send_message())

        self.send_button = ctk.CTkButton(
            inner, text="Send", width=70, height=40,
            fg_color=ACCENT, hover_color="#1d4ed8", text_color="white",
            font=ctk.CTkFont(size=13, weight="bold"), corner_radius=10,
            command=self.send_message,
        )
        self.send_button.pack(side="right")

        self.mic_button = ctk.CTkButton(
            inner, text="🎙", width=44, height=40,
            fg_color="#252540", hover_color=HOVER, text_color=TEXT_MAIN,
            font=ctk.CTkFont(size=16), corner_radius=10,
            command=self.start_listening,
        )
        self.mic_button.pack(side="right", padx=(0, 8))

    # ── Panels ─────────────────────────────────────────────────────────────────

    def open_settings(self):
        if self._settings_window is not None and self._settings_window.winfo_exists():
            self._settings_window.focus()
            return
        self._settings_window = panels.SettingsWindow(self, on_change=self._on_settings_changed)

    def open_profile(self):
        if self._profile_window is not None and self._profile_window.winfo_exists():
            self._profile_window.focus()
            return
        self._profile_window = panels.ProfileWindow(self, on_change=self._refresh_backend_badge)

    def _on_settings_changed(self):
        # The persona and profile are read fresh on every turn, so nothing needs
        # rebuilding — but the model may have changed, which invalidates history.
        if self.brain and settings.get("ollama_model") != getattr(self, "_active_model", None):
            self._active_model = settings.get("ollama_model")
        self._refresh_backend_badge()

    def _refresh_backend_badge(self):
        planned = llm.available_backend()
        actual = llm.last_backend() or planned
        error = llm.last_error()

        if actual == "gemini":
            self.backend_badge.configure(text="Gemini", text_color=GREEN)
        elif error:
            # Wanted Gemini, got the local model — say why.
            self.backend_badge.configure(text=f"Local  ·  {error}", text_color=YELLOW)
        else:
            self.backend_badge.configure(
                text=f"Local  ·  {settings.get('ollama_model')}", text_color=TEXT_DIM
            )

    # ── Ollama status ──────────────────────────────────────────────────────────

    def _poll_status(self):
        if llm.available_backend() == "gemini":
            self.status_dot.configure(text_color=GREEN)
            self.status_label.configure(text="Gemini")
        elif is_ollama_running():
            self.status_dot.configure(text_color=GREEN)
            self.status_label.configure(text="Online")
        else:
            self.status_dot.configure(text_color=RED)
            self.status_label.configure(text="Offline")
        self.after(5000, self._poll_status)

    # ── Startup ────────────────────────────────────────────────────────────────

    def _startup(self):
        # Ollama is the fallback even when Gemini is selected, so it's worth
        # starting either way — but a missing Ollama is only fatal if there's
        # no Gemini key to fall back on.
        ready = ensure_ollama_running()
        if ready or settings.gemini_key():
            self.brain = Brain()
            self._active_model = settings.get("ollama_model")
            self.after(0, self._on_ready)
        else:
            self.after(0, self._on_ollama_missing)

    def _on_ready(self):
        self._clear_chat()
        name = (settings.get("user_name") or "").strip()
        greeting = (
            f"Hey {name}! What's up?" if name
            else f"Hey! I'm {ASSISTANT_NAME}. What can I help you with?"
        )
        self._add_bubble(greeting, is_user=False)
        self._set_input_state("normal")
        self.entry.focus()
        self._refresh_backend_badge()

        # Re-arm anything pending from last time, and fire what was missed.
        reminders.start()

        # Both are slow on first use — Whisper weights take seconds to load and
        # Get-StartApps takes a second or two. Doing them now means the first
        # mic press and the first "open X" feel instant.
        voice.preload_recognizer()
        app_launcher.warm_cache()

        voice.speak(greeting, ENGLISH)

        if not settings.gemini_key() and settings.get("backend") == "gemini":
            self._add_bubble(
                "Tip: add a free Gemini key in ⚙ Settings and my Tamil gets a lot "
                "better. Until then I'm running on the local model.",
                is_user=False, dim=True,
            )

        if not voice.microphone_available():
            self._add_bubble(
                "I can't see a microphone, so the mic button won't do anything. "
                "Typing works exactly the same.",
                is_user=False, dim=True,
            )

    def _on_ollama_missing(self):
        self._clear_chat()
        self._add_bubble(
            "⚠️  No brain available.\n\n"
            "Either start Ollama (ollama pull gemma3:4b), or add a free Gemini "
            "API key in ⚙ Settings.",
            is_user=False,
        )
        # Settings must stay reachable — it's the only way to add the key that
        # would fix this.
        self._set_input_state("disabled")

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

        # A new request cancels whatever is still being said, so it doesn't keep
        # talking over you after you've moved on.
        voice.stop()

        # Fast-path: opening apps, reminders and memory commands never reach the
        # LLM. quick_match returns text already in the user's language.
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
            reply_text, actions, language = f"⚠️  Couldn't reach any model: {e}", [], ENGLISH

        for action in actions:
            status = tasks.run(action)
            reply_text += f"\n\n({status})"

        self.after(0, self._hide_thinking)
        self.after(0, self._add_bubble, reply_text, False)
        self.after(0, self._refresh_backend_badge)
        self.after(0, lambda: self._set_input_state("normal"))
        self.after(0, lambda: self.entry.focus())
        # Spoken from the worker thread — voice.speak only queues, never blocks.
        voice.speak(reply_text, language)

    def _on_reminder_fired(self, message: str, language: str):
        # reminders.py has already chimed and spoken this; we only display it.
        self.after(0, self._add_bubble, message, False)

    # ── Voice ──────────────────────────────────────────────────────────────────

    def _toggle_speaker(self):
        voice.enabled = not voice.enabled
        settings.set("speak_replies", voice.enabled)
        self.speaker_button.configure(text="🔊" if voice.enabled else "🔇")
        if not voice.enabled:
            voice.stop()

    def start_listening(self):
        if self._listening or self.brain is None:
            return
        self._listening = True
        voice.stop()  # don't record the assistant's own voice back in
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
        frame = ctk.CTkFrame(self.chat_frame, fg_color="transparent", corner_radius=0)
        frame.pack(fill="x", padx=14, pady=(2, 6), anchor="w")

        self._thinking_dot_labels = []
        dots_row = ctk.CTkFrame(frame, fg_color=BUBBLE_BOT, corner_radius=14)
        dots_row.pack(anchor="w")

        for _ in range(3):
            label = ctk.CTkLabel(
                dots_row, text="●", font=ctk.CTkFont(size=11),
                text_color=TEXT_DIM, padx=5, pady=8,
            )
            label.pack(side="left")
            self._thinking_dot_labels.append(label)

        self._thinking_widget = frame
        self._animate_thinking(0)
        self.chat_frame._parent_canvas.yview_moveto(1.0)

    def _animate_thinking(self, step: int):
        if self._thinking_widget is None:
            return
        try:
            for i, label in enumerate(self._thinking_dot_labels):
                label.configure(text_color=ACCENT if i == step % 3 else TEXT_DIM)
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
        for widget in self.chat_frame.winfo_children():
            widget.destroy()

    def _add_bubble(self, text: str, is_user: bool, dim: bool = False):
        is_user_bool = bool(is_user)   # guard against tkinter passing tk.Event
        anchor = "e" if is_user_bool else "w"
        bg = BUBBLE_USER if is_user_bool else BUBBLE_BOT
        fg = "white" if is_user_bool else (TEXT_DIM if dim else TEXT_MAIN)
        pad_x = (80, 14) if is_user_bool else (14, 80)

        outer = ctk.CTkFrame(self.chat_frame, fg_color="transparent")
        outer.pack(fill="x", padx=0, pady=(2, 0))

        ctk.CTkLabel(
            outer, text=text, fg_color=bg, corner_radius=16,
            justify="left", wraplength=340, padx=14, pady=10,
            text_color=fg, font=ctk.CTkFont(family="Segoe UI", size=13),
        ).pack(anchor=anchor, padx=pad_x)

        ctk.CTkLabel(
            outer, text=time.strftime("%H:%M"),
            font=ctk.CTkFont(size=10), text_color=TEXT_TIME,
        ).pack(
            anchor=anchor,
            padx=(18 if not is_user_bool else 0, 0 if not is_user_bool else 18),
            pady=(1, 6),
        )

        self.chat_frame._parent_canvas.yview_moveto(1.0)


if __name__ == "__main__":
    app = ChatApp()
    app.mainloop()
