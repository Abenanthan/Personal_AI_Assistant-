"""
Personal Assistant — Desktop UI (Phase A)
Chat window using CustomTkinter. No voice yet — that's Phase B/C.
LLM calls run on a background thread so the window never freezes.
Ollama is started automatically if it isn't already running.
"""

import threading
import requests
import customtkinter as ctk
from config import Config
from brain import OllamaBrain
from tasks import TaskManager
from ollama_utils import ensure_ollama_running

ctk.set_appearance_mode(Config.APPEARANCE_MODE)
ctk.set_default_color_theme(Config.THEME_COLOR)


class ChatApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title(Config.APP_NAME)
        self.geometry("800x600")
        self.minsize(500, 400)

        self.brain = OllamaBrain()
        self.is_generating = False

        self._build_ui()

        # Disable input and start Ollama in the background.
        # The status bar will show progress; input unlocks once ready.
        self._set_input_enabled(False)
        self.status_label.configure(text="⚫ Starting Ollama...", text_color="gray")
        threading.Thread(target=self._startup_thread, daemon=True).start()

    # ------------------------------------------------------------------ startup
    def _startup_thread(self):
        """Runs on a background thread: starts Ollama if needed, then unlocks UI."""
        self.after(0, lambda: self.status_label.configure(
            text="⚫ Starting Ollama...", text_color="gray"
        ))

        ready = ensure_ollama_running(timeout_seconds=20)

        if ready:
            self.after(0, self._on_ollama_ready)
        else:
            self.after(0, self._on_ollama_missing)

    def _on_ollama_ready(self):
        self.status_label.configure(text="🟢 Online", text_color="#2ECC71")
        self._set_input_enabled(True)
        # Start periodic status polling now that we're up
        self.after(5000, self._poll_status)

    def _on_ollama_missing(self):
        self.status_label.configure(text="🔴 Offline", text_color="#E74C3C")
        self._add_message_bubble(
            "⚠️  Could not start Ollama.\n\n"
            "Make sure Ollama is installed (https://ollama.com) and that you have "
            "pulled at least one model:\n\n    ollama pull llama3.1\n\n"
            "Then restart the app.",
            is_user=False,
        )

    # --------------------------------------------------------------- status bar
    def _poll_status(self):
        """Periodic Ollama reachability check — updates the status dot."""
        if self.brain.is_available():
            self.status_label.configure(text="🟢 Online", text_color="#2ECC71")
        else:
            self.status_label.configure(text="🔴 Offline", text_color="#E74C3C")
        self.after(5000, self._poll_status)

    # ----------------------------------------------------------------- UI build
    def _build_ui(self):
        # Top bar
        self.top_frame = ctk.CTkFrame(self, height=50, corner_radius=0)
        self.top_frame.pack(side="top", fill="x")

        self.status_label = ctk.CTkLabel(
            self.top_frame, text="⚫ Checking...", text_color="gray",
            font=ctk.CTkFont(weight="bold")
        )
        self.status_label.pack(side="left", padx=20, pady=10)

        self.model_var = ctk.StringVar(value=Config.DEFAULT_MODEL)
        self.model_selector = ctk.CTkOptionMenu(
            self.top_frame,
            values=Config.AVAILABLE_MODELS,
            variable=self.model_var,
            command=self._on_model_change,
        )
        self.model_selector.pack(side="left", padx=10, pady=10)

        self.clear_btn = ctk.CTkButton(
            self.top_frame, text="Clear Chat", width=100, command=self._clear_chat
        )
        self.clear_btn.pack(side="right", padx=20, pady=10)

        # Chat area
        self.chat_scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.chat_scroll.pack(side="top", fill="both", expand=True, padx=10, pady=10)

        # Input row
        self.bottom_frame = ctk.CTkFrame(self, height=60, corner_radius=0, fg_color="transparent")
        self.bottom_frame.pack(side="bottom", fill="x", padx=10, pady=10)

        self.input_entry = ctk.CTkEntry(
            self.bottom_frame,
            placeholder_text="Type a message or /help...",
            font=ctk.CTkFont(size=14),
        )
        self.input_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.input_entry.bind("<Return>", self._on_enter_pressed)

        self.send_btn = ctk.CTkButton(
            self.bottom_frame, text="Send", width=80, command=self._send_message
        )
        self.send_btn.pack(side="right")

    # ------------------------------------------------------------ UI helpers
    def _set_input_enabled(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        self.input_entry.configure(state=state)
        self.send_btn.configure(state=state)

    def _on_model_change(self, new_model: str):
        self.brain.change_model(new_model)

    def _clear_chat(self):
        self.brain.clear_history()
        for widget in self.chat_scroll.winfo_children():
            widget.destroy()

    def _add_message_bubble(self, text, is_user=True):
        bubble_frame = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        bubble_frame.pack(fill="x", pady=5)

        bg_color = "#2b5c8f" if is_user else "#333333"

        msg_label = ctk.CTkLabel(
            bubble_frame,
            text=text,
            fg_color=bg_color,
            corner_radius=15,
            wraplength=500,
            justify="left",
            padx=15,
            pady=10,
        )
        msg_label.pack(side="right" if is_user else "left", padx=10)
        self.chat_scroll._parent_canvas.yview_moveto(1.0)
        return msg_label

    def _on_enter_pressed(self, event):
        self._send_message()

    # ------------------------------------------------------------ messaging
    def _send_message(self):
        if self.is_generating:
            return

        user_text = self.input_entry.get().strip()
        if not user_text:
            return

        self.input_entry.delete(0, "end")
        self._add_message_bubble(user_text, is_user=True)

        # Slash commands
        if user_text.startswith("/"):
            self._add_message_bubble(TaskManager.process_command(user_text), is_user=False)
            return

        # Quick task shortcuts (open mail, open browser …)
        quick_result = TaskManager.quick_match(user_text)
        if quick_result:
            self._add_message_bubble(quick_result, is_user=False)
            return

        # LLM response on background thread
        self.is_generating = True
        self._set_input_enabled(False)
        self.current_response_label = self._add_message_bubble("", is_user=False)
        threading.Thread(
            target=self._generate_response_thread, args=(user_text,), daemon=True
        ).start()

    def _generate_response_thread(self, user_text):
        full_text = ""
        try:
            for chunk in self.brain.generate_response(user_text):
                full_text += chunk
                self.after(10, self._update_response_bubble, full_text)
        except Exception as e:
            full_text = f"[Error: {e}]"
            self.after(10, self._update_response_bubble, full_text)
        self.after(10, self._on_generation_complete)

    def _update_response_bubble(self, text):
        if hasattr(self, "current_response_label") and self.current_response_label.winfo_exists():
            self.current_response_label.configure(text=text)
            self.chat_scroll._parent_canvas.yview_moveto(1.0)

    def _on_generation_complete(self):
        self.is_generating = False
        self._set_input_enabled(True)
