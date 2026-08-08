import threading
import customtkinter as ctk
from Config import Config
from Brain import OllamaBrain
from Tasks import TaskManager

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
        self._check_status()

    def _build_ui(self):
        # Top Frame for controls
        self.top_frame = ctk.CTkFrame(self, height=50, corner_radius=0)
        self.top_frame.pack(side="top", fill="x")

        # Status Indicator
        self.status_label = ctk.CTkLabel(self.top_frame, text="⚫ Checking...", text_color="gray", font=ctk.CTkFont(weight="bold"))
        self.status_label.pack(side="left", padx=20, pady=10)

        # Model Selector
        self.model_var = ctk.StringVar(value=Config.DEFAULT_MODEL)
        self.model_selector = ctk.CTkOptionMenu(
            self.top_frame, 
            values=Config.AVAILABLE_MODELS,
            variable=self.model_var,
            command=self._on_model_change
        )
        self.model_selector.pack(side="left", padx=10, pady=10)

        # Clear Button
        self.clear_btn = ctk.CTkButton(self.top_frame, text="Clear Chat", width=100, command=self._clear_chat)
        self.clear_btn.pack(side="right", padx=20, pady=10)

        # Main Chat Area
        self.chat_scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.chat_scroll.pack(side="top", fill="both", expand=True, padx=10, pady=10)

        # Bottom Frame for Input
        self.bottom_frame = ctk.CTkFrame(self, height=60, corner_radius=0, fg_color="transparent")
        self.bottom_frame.pack(side="bottom", fill="x", padx=10, pady=10)

        self.input_entry = ctk.CTkEntry(self.bottom_frame, placeholder_text="Type a message or /help...", font=ctk.CTkFont(size=14))
        self.input_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.input_entry.bind("<Return>", self._on_enter_pressed)

        self.send_btn = ctk.CTkButton(self.bottom_frame, text="Send", width=80, command=self._send_message)
        self.send_btn.pack(side="right")

    def _check_status(self):
        if self.brain.is_available():
            self.status_label.configure(text="🟢 Online", text_color="#2ECC71")
        else:
            self.status_label.configure(text="🔴 Offline", text_color="#E74C3C")
        
        # Check again in 5 seconds
        self.after(5000, self._check_status)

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
        align = "e" if is_user else "w"
        
        msg_label = ctk.CTkLabel(
            bubble_frame, 
            text=text, 
            fg_color=bg_color,
            corner_radius=15, 
            wraplength=500,
            justify="left",
            padx=15, 
            pady=10
        )
        msg_label.pack(side="right" if is_user else "left", padx=10)
        
        # Scroll to bottom
        self.chat_scroll._parent_canvas.yview_moveto(1.0)
        return msg_label

    def _on_enter_pressed(self, event):
        self._send_message()

    def _send_message(self):
        if self.is_generating:
            return
            
        user_text = self.input_entry.get().strip()
        if not user_text:
            return

        self.input_entry.delete(0, 'end')
        self._add_message_bubble(user_text, is_user=True)
        
        # Check for task commands
        if user_text.startswith("/"):
            response = TaskManager.process_command(user_text)
            self._add_message_bubble(response, is_user=False)
            return

        # Start thread to generate response
        self.is_generating = True
        self.send_btn.configure(state="disabled")
        
        # Create empty bubble for assistant response
        self.current_response_label = self._add_message_bubble("", is_user=False)
        
        threading.Thread(target=self._generate_response_thread, args=(user_text,), daemon=True).start()

    def _generate_response_thread(self, user_text):
        full_text = ""
        for chunk in self.brain.generate_response(user_text):
            full_text += chunk
            # Schedule UI update on main thread
            self.after(10, self._update_response_bubble, full_text)
            
        # Generation complete
        self.after(10, self._on_generation_complete)
        
    def _update_response_bubble(self, text):
        if hasattr(self, 'current_response_label') and self.current_response_label.winfo_exists():
            self.current_response_label.configure(text=text)
            self.chat_scroll._parent_canvas.yview_moveto(1.0)

    def _on_generation_complete(self):
        self.is_generating = False
        self.send_btn.configure(state="normal")
