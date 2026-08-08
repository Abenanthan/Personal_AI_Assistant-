"""
Personal Assistant — Brain
Wraps the local Ollama model with conversation history and a persona system prompt.
"""

import requests
import json
from config import Config


class OllamaBrain:
    def __init__(self):
        self.api_url = Config.OLLAMA_API_URL
        self.tags_url = Config.OLLAMA_TAGS_URL
        self.model = Config.DEFAULT_MODEL
        self.system_prompt = Config.SYSTEM_PROMPT
        self.chat_history = [
            {"role": "system", "content": self.system_prompt}
        ]

    def is_available(self) -> bool:
        """Checks if the Ollama server is running and accessible."""
        try:
            response = requests.get(self.tags_url, timeout=3)
            return response.status_code == 200
        except requests.RequestException:
            return False

    def change_model(self, model_name: str):
        self.model = model_name

    def clear_history(self):
        self.chat_history = [
            {"role": "system", "content": self.system_prompt}
        ]

    def generate_response(self, user_message: str):
        """Sends the conversation to Ollama and yields the response in chunks."""
        self.chat_history.append({"role": "user", "content": user_message})

        payload = {
            "model": self.model,
            "messages": self.chat_history,
            "stream": True
        }

        full_response = ""
        try:
            with requests.post(self.api_url, json=payload, stream=True, timeout=(10, 120)) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line:
                        chunk = json.loads(line)
                        if "message" in chunk and "content" in chunk["message"]:
                            content_piece = chunk["message"]["content"]
                            full_response += content_piece
                            yield content_piece

            # Once complete, append assistant's full reply to history
            self.chat_history.append({"role": "assistant", "content": full_response})

        except requests.RequestException as e:
            error_msg = f"\n[Error connecting to Ollama: {e}]\nPlease ensure 'ollama serve' is running."
            yield error_msg
