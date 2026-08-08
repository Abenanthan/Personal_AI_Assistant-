"""
Personal Assistant — Desktop UI
A real chat window using CustomTkinter.
- Shows Ollama online/offline status in the header
- Lets the user pick any locally-pulled model from a dropdown
- LLM calls run on a background thread so the window never freezes
"""

import threading

import customtkinter as ctk
import requests

import reminders
import tasks
from brain import Brain
from config import ASSISTANT_NAME, OLLAMA_MODEL
from ollama_utils import ensure_ollama_running, is_ollama_running

OLLAMA_TAGS_URL = "http://localhost:11434/api/tags"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def _fetch_models() -> list[str]:
    """Return list of model names available in Ollama, or a fallback."""
    try:
        r = requests.get(OLLAMA_TAGS_URL, timeout=2)
        if r.status_code == 200:
            data = r.json()
            names = [m["name"] for m in data.get("models", [])]
            return names if names else [OLLAMA_MODEL]
    except Exception:
        pass
    return [OLLAMA_MODEL]


class ChatApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(ASSISTANT_NAME)
        self.geometry("520x700")
        self.minsize(380, 520)

        self.brain = None
        reminders.on_fire = self._on_reminder_fired

        # ── Header bar ───────────────────────────────────────────────────────
        header = ctk.CTkFrame(self, fg_color="#1a1a2e", corner_radius=0)
        header.pack(fill="x", side="top")

        self.title_label = ctk.CTkLabel(
            header, text=ASSISTANT_NAME,
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#e0e0e0",
        )
        self.title_label.pack(side="left", padx=14, pady=10)

        # Online/Offline status dot + text (right side of header)
        status_frame = ctk.CTkFrame(header, fg_color="transparent")
        status_frame.pack(side="right", padx=14, pady=10)

        self.status_dot = ctk.CTkLabel(
            status_frame, text="●", width=16,
            font=ctk.CTkFont(size=14),
            text_color="#ff5555",        # red until confirmed online
        )
        self.status_dot.pack(side="left", padx=(0, 4))

        self.status_label = ctk.CTkLabel(
            status_frame, text="Offline",
            font=ctk.CTkFont(size=12),
            text_color="#aaaaaa",
        )
        self.status_label.pack(side="left")

        # ── Model selector bar ────────────────────────────────────────────────
        model_bar = ctk.CTkFrame(self, fg_color="#111122", corner_radius=0)
        model_bar.pack(fill="x", side="top")

        ctk.CTkLabel(
            model_bar, text="Model:",
            font=ctk.CTkFont(size=12),
            text_color="#888888",
        ).pack(side="left", padx=(12, 6), pady=6)

        self.model_var = ctk.StringVar(value=OLLAMA_MODEL)
        self.model_dropdown = ctk.CTkOptionMenu(
            model_bar,
            variable=self.model_var,
            values=[OLLAMA_MODEL],
            width=200,
            fg_color="#1e1e3a",
            button_color="#2b2b5a",
            button_hover_color="#3a3a7a",
            dropdown_fg_color="#1e1e3a",
            text_color="#cccccc",
            command=self._on_model_changed,
        )
        self.model_dropdown.pack(side="left", padx=(0, 8), pady=6)

        self.refresh_btn = ctk.CTkButton(
            model_bar, text="↻", width=32, height=28,
            fg_color="#2b2b5a", hover_color="#3a3a7a",
            text_color="#cccccc",
            command=self._refresh_models,
        )
        self.refresh_btn.pack(side="left", pady=6)

        # ── Chat history area ─────────────────────────────────────────────────
        self.chat_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.chat_frame.pack(fill="both", expand=True, padx=12, pady=(10, 6))

        # ── Bottom input row ──────────────────────────────────────────────────
        input_row = ctk.CTkFrame(self, fg_color="transparent")
        input_row.pack(fill="x", padx=12, pady=(0, 14))

        self.entry = ctk.CTkEntry(
            input_row, placeholder_text="Type a message...",
            height=38,
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda event: self.send_message())

        self.send_button = ctk.CTkButton(
            input_row, text="Send", width=76, height=38,
            command=self.send_message,
        )
        self.send_button.pack(side="right")

        # Disable input until Ollama is confirmed up
        self.entry.configure(state="disabled")
        self.send_button.configure(state="disabled")
        self._add_bubble("Starting up, checking Ollama…", is_user=False)

        threading.Thread(target=self._startup, daemon=True).start()
        self._poll_status()         # keep status dot live while app runs

    # ── Ollama status polling ─────────────────────────────────────────────────

    def _poll_status(self):
        """Check Ollama every 5 s and update the status dot."""
        online = is_ollama_running()
        if online:
            self.status_dot.configure(text_color="#50fa7b")
            self.status_label.configure(text="Online")
        else:
            self.status_dot.configure(text_color="#ff5555")
            self.status_label.configure(text="Offline")
        self.after(5000, self._poll_status)

    # ── Model dropdown helpers ────────────────────────────────────────────────

    def _refresh_models(self):
        models = _fetch_models()
        self.model_dropdown.configure(values=models)
        current = self.model_var.get()
        if current not in models:
            self.model_var.set(models[0])
            self._on_model_changed(models[0])

    def _on_model_changed(self, chosen_model: str):
        if self.brain is not None:
            self.brain.model = chosen_model
            self.brain.reset()
            self._add_bubble(
                f"Switched to {chosen_model}. Conversation history cleared.",
                is_user=False,
            )

    # ── Startup ───────────────────────────────────────────────────────────────

    def _startup(self):
        ready = ensure_ollama_running()
        if ready:
            self.brain = Brain(model=self.model_var.get())
            self.after(0, self._on_ready)
        else:
            self.after(0, self._on_ollama_missing)

    def _on_ready(self):
        self._clear_chat()
        self._add_bubble(f"Hey! I'm {ASSISTANT_NAME}. What's up?", is_user=False)
        self.entry.configure(state="normal")
        self.send_button.configure(state="normal")
        self._refresh_models()      # populate dropdown with real model list

    def _on_ollama_missing(self):
        self._clear_chat()
        self._add_bubble(
            "I can't reach Ollama. Make sure it's installed (https://ollama.com) "
            "and that you've run 'ollama pull llama3.1' at least once, then restart me.",
            is_user=False,
        )

    # ── Chat logic ────────────────────────────────────────────────────────────

    def _clear_chat(self):
        for widget in self.chat_frame.winfo_children():
            widget.destroy()

    def send_message(self):
        text = self.entry.get().strip()
        if not text or self.brain is None:
            return

        self.entry.delete(0, "end")
        self._add_bubble(text, is_user=True)

        quick_result = tasks.quick_match(text)
        if quick_result:
            self._add_bubble(quick_result, is_user=False)
            return

        self.send_button.configure(state="disabled")
        self._add_bubble("…", is_user=False, tag="thinking")
        threading.Thread(target=self._get_reply, args=(text,), daemon=True).start()

    def _get_reply(self, user_text: str):
        """Runs on a background thread so the UI stays responsive."""
        try:
            reply_text, actions = self.brain.reply(user_text)
        except Exception as e:
            reply_text, actions = f"Something went wrong: {e}", []

        for action in actions:
            status = tasks.run(action)
            reply_text += f"\n\n({status})"

        self.after(0, self._replace_thinking, reply_text)
        self.after(0, lambda: self.send_button.configure(state="normal"))

    def _on_reminder_fired(self, message: str):
        self.after(0, self._add_bubble, message, False)

    # ── Bubble rendering ──────────────────────────────────────────────────────

    def _add_bubble(self, text: str, is_user: bool, tag: str = ""):
        bubble_color = "#2b5fa8" if is_user else "#2a2a2a"
        anchor_side = "e" if is_user else "w"
        text_color = "#ffffff" if is_user else "#dddddd"

        bubble = ctk.CTkLabel(
            self.chat_frame,
            text=text,
            fg_color=bubble_color,
            corner_radius=14,
            justify="left",
            wraplength=340,
            padx=14,
            pady=10,
            text_color=text_color,
            font=ctk.CTkFont(size=13),
        )
        bubble.pack(anchor=anchor_side, pady=5, padx=6)

        if tag == "thinking":
            self._thinking_bubble = bubble

        self.chat_frame._parent_canvas.yview_moveto(1.0)
        return bubble

    def _replace_thinking(self, text: str):
        """Swap the '…' thinking bubble with the real reply."""
        if hasattr(self, "_thinking_bubble"):
            try:
                self._thinking_bubble.configure(text=text)
            except Exception:
                self._add_bubble(text, is_user=False)
            self._thinking_bubble = None
        else:
            self._add_bubble(text, is_user=False)
        self.chat_frame._parent_canvas.yview_moveto(1.0)


if __name__ == "__main__":
    app = ChatApp()
    app.mainloop()