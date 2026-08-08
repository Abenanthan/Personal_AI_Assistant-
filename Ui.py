"""
Personal Assistant — Desktop UI
CustomTkinter chat window with an online/offline status indicator and a
model picker. LLM calls run on a background thread so the window never
freezes while thinking.
"""

import threading

import customtkinter as ctk

import reminders
import tasks
from brain import Brain
from config import ASSISTANT_NAME, OLLAMA_MODEL
from ollama_utils import ensure_ollama_running, is_ollama_running, list_models

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class ChatApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(ASSISTANT_NAME)
        self.geometry("480x680")
        self.minsize(360, 480)

        self.brain = None  # created after we confirm Ollama is up
        reminders.on_fire = self._on_reminder_fired

        # --- Status bar (online/offline + model picker) ---
        status_row = ctk.CTkFrame(self, fg_color="transparent")
        status_row.pack(fill="x", padx=12, pady=(12, 0))

        self.status_dot = ctk.CTkLabel(status_row, text="●", text_color="#888888", width=16)
        self.status_dot.pack(side="left")

        self.status_label = ctk.CTkLabel(status_row, text="Checking...", text_color="#aaaaaa")
        self.status_label.pack(side="left", padx=(2, 12))

        self.model_picker = ctk.CTkOptionMenu(
            status_row, values=[OLLAMA_MODEL], command=self._on_model_change, width=160
        )
        self.model_picker.pack(side="right")

        # --- Chat history area ---
        self.chat_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.chat_frame.pack(fill="both", expand=True, padx=12, pady=(8, 6))

        # --- Bottom input row ---
        input_row = ctk.CTkFrame(self, fg_color="transparent")
        input_row.pack(fill="x", padx=12, pady=(0, 12))

        self.entry = ctk.CTkEntry(input_row, placeholder_text="Type a message...")
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda event: self.send_message())

        self.send_button = ctk.CTkButton(input_row, text="Send", width=70, command=self.send_message)
        self.send_button.pack(side="right")

        self.entry.configure(state="disabled")
        self.send_button.configure(state="disabled")
        self._add_bubble("Starting up, checking Ollama...", is_user=False)

        threading.Thread(target=self._startup, daemon=True).start()
        self._poll_status()

    # ---------- startup / status ----------

    def _startup(self):
        ready = ensure_ollama_running()
        if ready:
            self.brain = Brain(model=OLLAMA_MODEL)
            self.after(0, self._on_ready)
        else:
            self.after(0, self._on_ollama_missing)

    def _on_ready(self):
        self._clear_chat()
        self._add_bubble(f"Hey! I'm {ASSISTANT_NAME}. What's up?", is_user=False)
        self.entry.configure(state="normal")
        self.send_button.configure(state="normal")
        self._refresh_model_list()

    def _on_ollama_missing(self):
        self._clear_chat()
        self._add_bubble(
            "I can't reach Ollama. Make sure it's installed (https://ollama.com) "
            "and that you've run 'ollama pull llama3.1' at least once, then restart me.",
            is_user=False,
        )

    def _refresh_model_list(self):
        models = list_models()
        if models:
            self.model_picker.configure(values=models)
            current = self.brain.model if self.brain else OLLAMA_MODEL
            if current in models:
                self.model_picker.set(current)
            else:
                self.model_picker.set(models[0])
                if self.brain:
                    self.brain.set_model(models[0])

    def _on_model_change(self, selected_model: str):
        if self.brain:
            self.brain.set_model(selected_model)
            self._add_bubble(f"(Switched to model: {selected_model})", is_user=False)

    def _poll_status(self):
        online = is_ollama_running()
        if online:
            self.status_dot.configure(text_color="#3ddc84")
            self.status_label.configure(text="Online")
        else:
            self.status_dot.configure(text_color="#e0533d")
            self.status_label.configure(text="Offline")
        self.after(5000, self._poll_status)  # re-check every 5 seconds

    # ---------- chat ----------

    def _on_reminder_fired(self, message: str):
        # Called from a background scheduler thread — must hop back to the UI thread.
        self.after(0, self._add_bubble, message, False)

    def _clear_chat(self):
        for widget in self.chat_frame.winfo_children():
            widget.destroy()

    def send_message(self):
        text = self.entry.get().strip()
        if not text or self.brain is None:
            return

        self.entry.delete(0, "end")
        self._add_bubble(text, is_user=True)

        # Obvious commands (open mail/app, reminders) are handled instantly,
        # without waiting on the LLM at all.
        quick_result = tasks.quick_match(text)
        if quick_result:
            self._add_bubble(quick_result, is_user=False)
            return

        self.send_button.configure(state="disabled")
        thread = threading.Thread(target=self._get_reply, args=(text,), daemon=True)
        thread.start()

    def _get_reply(self, user_text: str):
        """Runs on a background thread so the UI stays responsive while the LLM thinks."""
        try:
            reply_text, actions = self.brain.reply(user_text)
        except Exception as e:
            reply_text, actions = f"Something went wrong talking to the model: {e}", []

        for action in actions:
            status = tasks.run(action)
            reply_text += f"\n\n({status})"

        self.after(0, self._add_bubble, reply_text, False)
        self.after(0, lambda: self.send_button.configure(state="normal"))

    def _add_bubble(self, text: str, is_user: bool):
        bubble_color = "#2b5fa8" if is_user else "#333333"
        anchor_side = "e" if is_user else "w"

        bubble = ctk.CTkLabel(
            self.chat_frame,
            text=text,
            fg_color=bubble_color,
            corner_radius=12,
            justify="left",
            wraplength=320,
            padx=12,
            pady=8,
        )
        bubble.pack(anchor=anchor_side, pady=4, padx=4)

        # auto-scroll to the latest message
        self.chat_frame._parent_canvas.yview_moveto(1.0)


if __name__ == "__main__":
    app = ChatApp()
    app.mainloop()