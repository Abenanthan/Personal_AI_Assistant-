"""
Personal Assistant — Settings and Profile windows

Two CTkToplevel windows opened from the header buttons in ui.py.

SettingsWindow — brain, API key, voices (with live Preview), personality.
ProfileWindow  — everything the assistant knows about you, fully editable.

Both save immediately on change rather than behind an OK button. There's no
"unsaved changes" state to lose, and picking a voice then hearing it apply to
the next reply is the whole point.
"""

import customtkinter as ctk

import config
import llm
import profile
import settings
import theme
import voice
from translate_utils import ENGLISH, TAMIL


class _BaseWindow(ctk.CTkToplevel):
    def __init__(self, parent, title: str, size: str):
        super().__init__(parent)
        self.title(title)
        self.geometry(size)
        self.configure(fg_color=theme.BG_DARK)
        self.transient(parent)

        # Without the delay the window is still being drawn and grab_set()
        # silently fails, leaving the panel behind the main window.
        self.after(120, self._focus)

    def _focus(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass

    def _section(self, parent, text: str):
        ctk.CTkLabel(
            parent, text=text.upper(),
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=theme.TEXT_DIM,
        ).pack(anchor="w", pady=(18, 6))

    def _hint(self, parent, text: str):
        label = ctk.CTkLabel(
            parent, text=text,
            font=ctk.CTkFont(size=11),
            text_color=theme.TEXT_DIM,
            justify="left", wraplength=430,
        )
        label.pack(anchor="w", pady=(2, 0))
        return label


class SettingsWindow(_BaseWindow):
    def __init__(self, parent, on_change=None):
        super().__init__(parent, "Settings", "500x760")
        self.on_change = on_change or (lambda: None)

        body = ctk.CTkScrollableFrame(
            self, fg_color=theme.BG_DARK,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.ACCENT,
        )
        body.pack(fill="both", expand=True, padx=18, pady=(4, 14))

        self._build_brain(body)
        self._build_identity(body)
        self._build_voice(body)
        self._build_persona(body)

    # ── Brain ──────────────────────────────────────────────────────────────────

    def _build_brain(self, body):
        self._section(body, "Brain")

        self.backend_var = ctk.StringVar(value=settings.get("backend"))
        for value, label in (
            ("gemini", "Gemini  ·  free, much better Tamil, needs internet"),
            ("ollama", "Local model  ·  private, works offline, weaker Tamil"),
        ):
            ctk.CTkRadioButton(
                body, text=label, variable=self.backend_var, value=value,
                command=self._save_backend,
                font=ctk.CTkFont(size=12),
                text_color=theme.TEXT_MAIN,
                fg_color=theme.ACCENT, hover_color=theme.HOVER,
                radiobutton_width=17, radiobutton_height=17,
            ).pack(anchor="w", pady=3)

        ctk.CTkLabel(
            body, text="Gemini API key",
            font=ctk.CTkFont(size=12), text_color=theme.TEXT_MAIN,
        ).pack(anchor="w", pady=(12, 4))

        key_row = ctk.CTkFrame(body, fg_color="transparent")
        key_row.pack(fill="x")

        self.key_entry = ctk.CTkEntry(
            key_row, show="•", height=34,
            fg_color=theme.BG_FIELD, border_color=theme.BORDER,
            text_color=theme.TEXT_MAIN, font=ctk.CTkFont(size=12),
            placeholder_text="paste key here",
            placeholder_text_color=theme.TEXT_DIM,
        )
        self.key_entry.pack(side="left", fill="x", expand=True)
        stored = settings.get("gemini_api_key")
        if stored:
            self.key_entry.insert(0, stored)

        self.reveal_button = ctk.CTkButton(
            key_row, text="👁", width=34, height=34,
            fg_color=theme.BG_FIELD, hover_color=theme.HOVER,
            command=self._toggle_reveal,
        )
        self.reveal_button.pack(side="left", padx=(6, 0))

        ctk.CTkButton(
            key_row, text="Save", width=60, height=34,
            fg_color=theme.ACCENT, hover_color="#1d4ed8",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._save_key,
        ).pack(side="left", padx=(6, 0))

        self.key_status = self._hint(body, "")
        self._refresh_key_status()

        self._hint(
            body,
            "Free key from aistudio.google.com/apikey. If the key is missing, "
            "the quota runs out, or you're offline, it falls back to the local "
            "model automatically — it won't just stop working.\n"
            "Note: with Gemini, your messages are sent to Google. The local "
            "model never leaves this machine.",
        )

        ctk.CTkLabel(
            body, text="Gemini model",
            font=ctk.CTkFont(size=12), text_color=theme.TEXT_MAIN,
        ).pack(anchor="w", pady=(12, 4))

        # Google retires model names without warning — gemini-2.5-flash started
        # returning 404 "no longer available to new users" while still appearing
        # in the model listing. llm.py recovers automatically, but this makes the
        # choice visible and lets you trade speed against quality by hand.
        gemini_models = list(config.GEMINI_FALLBACK_MODELS)
        current_gemini = settings.get("gemini_model")
        if current_gemini not in gemini_models:
            gemini_models.insert(0, current_gemini)

        self.gemini_model_var = ctk.StringVar(value=current_gemini)
        ctk.CTkOptionMenu(
            body, variable=self.gemini_model_var, values=gemini_models,
            command=lambda v: settings.set("gemini_model", v),
            height=32, fg_color=theme.BG_FIELD,
            button_color=theme.BORDER, button_hover_color=theme.HOVER,
            dropdown_fg_color=theme.BG_FIELD,
            text_color=theme.TEXT_MAIN, font=ctk.CTkFont(size=11),
        ).pack(anchor="w", fill="x")

        ctk.CTkLabel(
            body, text="Local model",
            font=ctk.CTkFont(size=12), text_color=theme.TEXT_MAIN,
        ).pack(anchor="w", pady=(12, 4))

        from ollama_utils import list_models

        models = list_models() or [settings.get("ollama_model")]
        self.model_var = ctk.StringVar(value=settings.get("ollama_model"))
        ctk.CTkOptionMenu(
            body, variable=self.model_var, values=models,
            command=self._save_model,
            height=32, fg_color=theme.BG_FIELD,
            button_color=theme.BORDER, button_hover_color=theme.HOVER,
            dropdown_fg_color=theme.BG_FIELD,
            text_color=theme.TEXT_MAIN, font=ctk.CTkFont(size=12),
        ).pack(anchor="w", fill="x")

    def _toggle_reveal(self):
        showing = self.key_entry.cget("show") == ""
        self.key_entry.configure(show="•" if showing else "")

    def _save_key(self):
        settings.set("gemini_api_key", self.key_entry.get().strip())
        # The cached client holds the old key; drop it so the next call rebuilds.
        llm.reset_client()
        self._refresh_key_status()
        self.on_change()

    def _refresh_key_status(self):
        import os

        if any(os.environ.get(n) for n in ("GEMINI_API_KEY", "GOOGLE_API_KEY")):
            self.key_status.configure(
                text="Using the key from your environment variable (that wins "
                     "over anything typed here).",
                text_color=theme.GREEN,
            )
        elif settings.gemini_key():
            self.key_status.configure(text="Key saved.", text_color=theme.GREEN)
        else:
            self.key_status.configure(
                text="No key yet — running on the local model.",
                text_color=theme.YELLOW,
            )

    def _save_backend(self):
        settings.set("backend", self.backend_var.get())
        self._refresh_key_status()
        self.on_change()

    def _save_model(self, value):
        settings.set("ollama_model", value)
        self.on_change()

    # ── Identity ───────────────────────────────────────────────────────────────

    def _build_identity(self, body):
        self._section(body, "You")
        ctk.CTkLabel(
            body, text="What should it call you?",
            font=ctk.CTkFont(size=12), text_color=theme.TEXT_MAIN,
        ).pack(anchor="w", pady=(0, 4))

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x")
        self.name_entry = ctk.CTkEntry(
            row, height=34, fg_color=theme.BG_FIELD, border_color=theme.BORDER,
            text_color=theme.TEXT_MAIN, font=ctk.CTkFont(size=12),
            placeholder_text="your name", placeholder_text_color=theme.TEXT_DIM,
        )
        self.name_entry.pack(side="left", fill="x", expand=True)
        self.name_entry.insert(0, settings.get("user_name") or "")
        ctk.CTkButton(
            row, text="Save", width=60, height=34,
            fg_color=theme.ACCENT, hover_color="#1d4ed8",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._save_name,
        ).pack(side="left", padx=(6, 0))

    def _save_name(self):
        settings.set("user_name", self.name_entry.get().strip())
        self.on_change()

    # ── Voice ──────────────────────────────────────────────────────────────────

    def _build_voice(self, body):
        self._section(body, "Voice")
        self._hint(
            body,
            "All voices stream from Microsoft — switching downloads nothing and "
            "takes effect on the next reply.",
        )

        self.tamil_voice_var = self._voice_row(
            body, "Tamil", config.TAMIL_VOICES, settings.get("voice_tamil"),
            "voice_tamil", TAMIL,
        )
        self.english_voice_var = self._voice_row(
            body, "English & Tanglish", config.ENGLISH_VOICES,
            settings.get("voice_english"), "voice_english", ENGLISH,
        )

        ctk.CTkLabel(
            body, text="Speaking speed",
            font=ctk.CTkFont(size=12), text_color=theme.TEXT_MAIN,
        ).pack(anchor="w", pady=(12, 2))

        self.rate_label = ctk.CTkLabel(
            body, text=settings.get("voice_rate"),
            font=ctk.CTkFont(size=11), text_color=theme.TEXT_DIM,
        )
        self.rate_label.pack(anchor="w")

        ctk.CTkSlider(
            body, from_=-40, to=60, number_of_steps=20,
            command=self._save_rate,
            fg_color=theme.BORDER, progress_color=theme.ACCENT,
            button_color=theme.ACCENT, button_hover_color="#1d4ed8",
        ).set(_rate_to_number(settings.get("voice_rate")))

    def _voice_row(self, body, label, values, current, key, language):
        ctk.CTkLabel(
            body, text=label,
            font=ctk.CTkFont(size=12), text_color=theme.TEXT_MAIN,
        ).pack(anchor="w", pady=(12, 4))

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x")

        # A stored voice that isn't in the list (hand-edited settings.json)
        # would otherwise silently reset the dropdown to the first entry.
        options = list(values)
        if current not in options:
            options.insert(0, current)

        var = ctk.StringVar(value=current)
        ctk.CTkOptionMenu(
            row, variable=var, values=options,
            command=lambda value, k=key: self._save_voice(k, value),
            height=32, fg_color=theme.BG_FIELD,
            button_color=theme.BORDER, button_hover_color=theme.HOVER,
            dropdown_fg_color=theme.BG_FIELD,
            text_color=theme.TEXT_MAIN, font=ctk.CTkFont(size=11),
        ).pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            row, text="▶ Preview", width=82, height=32,
            fg_color=theme.BG_FIELD, hover_color=theme.HOVER,
            text_color=theme.TEXT_MAIN, font=ctk.CTkFont(size=11),
            command=lambda v=var, lang=language: voice.preview(v.get(), lang),
        ).pack(side="left", padx=(6, 0))
        return var

    def _save_voice(self, key, value):
        settings.set(key, value)
        self.on_change()

    def _save_rate(self, number):
        rate = f"{int(number):+d}%"
        settings.set("voice_rate", rate)
        self.rate_label.configure(text=rate)

    # ── Personality ────────────────────────────────────────────────────────────

    def _build_persona(self, body):
        self._section(body, "Personality")

        self.persona_var = ctk.StringVar(value=settings.get("persona"))
        for key, spec in config.PERSONAS.items():
            ctk.CTkRadioButton(
                body, text=spec["label"], variable=self.persona_var, value=key,
                command=self._save_persona,
                font=ctk.CTkFont(size=12), text_color=theme.TEXT_MAIN,
                fg_color=theme.ACCENT, hover_color=theme.HOVER,
                radiobutton_width=17, radiobutton_height=17,
            ).pack(anchor="w", pady=3)

        self._hint(body, "Write your own — describe how it should talk to you:")

        self.persona_box = ctk.CTkTextbox(
            body, height=120, fg_color=theme.BG_FIELD,
            border_color=theme.BORDER, border_width=1,
            text_color=theme.TEXT_MAIN, font=ctk.CTkFont(size=12),
            wrap="word",
        )
        self.persona_box.pack(fill="x", pady=(6, 6))
        custom = settings.get("persona_custom")
        if custom:
            self.persona_box.insert("1.0", custom)
        else:
            # Seed with the active preset so there's something to edit rather
            # than a blank box.
            self.persona_box.insert("1.0", settings.persona_text())

        ctk.CTkButton(
            body, text="Save custom personality", height=34,
            fg_color=theme.ACCENT, hover_color="#1d4ed8",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._save_custom_persona,
        ).pack(fill="x", pady=(0, 20))

    def _save_persona(self):
        settings.set("persona", self.persona_var.get())
        self.on_change()

    def _save_custom_persona(self):
        text = self.persona_box.get("1.0", "end").strip()
        # Saving custom text implies wanting to use it — flipping the radio too
        # avoids the trap of writing a personality and seeing nothing change.
        settings.update(persona_custom=text, persona="custom")
        self.persona_var.set("custom")
        self.on_change()


def _rate_to_number(rate: str) -> int:
    try:
        return int(str(rate).replace("%", "").replace("+", ""))
    except ValueError:
        return 0


class ProfileWindow(_BaseWindow):
    """Everything the assistant knows about you — add, edit, delete."""

    def __init__(self, parent, on_change=None):
        super().__init__(parent, "What Ace knows about you", "500x600")
        self.on_change = on_change or (lambda: None)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(14, 0))
        ctk.CTkLabel(
            header,
            text="Everything here is something you told it. Nothing is saved "
                 "behind your back.",
            font=ctk.CTkFont(size=11), text_color=theme.TEXT_DIM,
            justify="left", wraplength=440,
        ).pack(anchor="w")

        add_row = ctk.CTkFrame(self, fg_color="transparent")
        add_row.pack(fill="x", padx=18, pady=(12, 8))
        self.add_entry = ctk.CTkEntry(
            add_row, height=36, fg_color=theme.BG_FIELD,
            border_color=theme.BORDER, text_color=theme.TEXT_MAIN,
            font=ctk.CTkFont(size=12),
            placeholder_text="Add something — e.g. I'm allergic to peanuts",
            placeholder_text_color=theme.TEXT_DIM,
        )
        self.add_entry.pack(side="left", fill="x", expand=True)
        self.add_entry.bind("<Return>", lambda e: self._add())
        ctk.CTkButton(
            add_row, text="Add", width=60, height=36,
            fg_color=theme.ACCENT, hover_color="#1d4ed8",
            font=ctk.CTkFont(size=12, weight="bold"), command=self._add,
        ).pack(side="left", padx=(6, 0))

        self.list_frame = ctk.CTkScrollableFrame(
            self, fg_color=theme.BG_DARK,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.ACCENT,
        )
        self.list_frame.pack(fill="both", expand=True, padx=18, pady=(0, 8))

        ctk.CTkButton(
            self, text="Forget everything", height=34,
            fg_color="transparent", hover_color="#3a1520",
            border_width=1, border_color=theme.RED, text_color=theme.RED,
            font=ctk.CTkFont(size=12), command=self._clear,
        ).pack(fill="x", padx=18, pady=(0, 14))

        self._render()

    def _render(self):
        for widget in self.list_frame.winfo_children():
            widget.destroy()

        facts = profile.all_facts()
        if not facts:
            ctk.CTkLabel(
                self.list_frame,
                text="Nothing yet.\n\nTell it \"remember that I hate coriander\" "
                     "in the chat, or type above.",
                font=ctk.CTkFont(size=12), text_color=theme.TEXT_DIM,
                justify="left",
            ).pack(anchor="w", pady=20, padx=4)
            return

        for index, fact in enumerate(facts):
            self._fact_row(index, fact["text"])

    def _fact_row(self, index: int, text: str):
        row = ctk.CTkFrame(self.list_frame, fg_color=theme.BUBBLE_BOT, corner_radius=8)
        row.pack(fill="x", pady=3)

        entry = ctk.CTkEntry(
            row, height=32, fg_color="transparent", border_width=0,
            text_color=theme.TEXT_MAIN, font=ctk.CTkFont(size=12),
        )
        entry.insert(0, profile._to_second_person(text))
        entry.pack(side="left", fill="x", expand=True, padx=(8, 0), pady=4)
        # Save on Enter or when focus leaves, so editing needs no extra button.
        entry.bind("<Return>", lambda e, i=index, w=entry: self._edit(i, w))
        entry.bind("<FocusOut>", lambda e, i=index, w=entry: self._edit(i, w))

        ctk.CTkButton(
            row, text="✕", width=30, height=30,
            fg_color="transparent", hover_color="#3a1520",
            text_color=theme.TEXT_DIM, font=ctk.CTkFont(size=13),
            command=lambda i=index: self._delete(i),
        ).pack(side="right", padx=(0, 6))

    def _add(self):
        text = self.add_entry.get().strip()
        if not text:
            return
        profile.add(profile._to_third_person(text))
        self.add_entry.delete(0, "end")
        self._render()
        self.on_change()

    def _edit(self, index: int, entry):
        text = entry.get().strip()
        if not text:
            return
        current = profile.all_facts()
        if index < len(current) and profile._to_second_person(
            current[index]["text"]
        ) == text:
            return  # unchanged — don't churn the file on every focus change
        profile.replace(index, profile._to_third_person(text))
        self.on_change()

    def _delete(self, index: int):
        profile.remove(index)
        self._render()
        self.on_change()

    def _clear(self):
        profile.clear()
        self._render()
        self.on_change()
