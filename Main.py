"""
Personal Assistant — Entry point
Run with: python main.py

Needs Ollama running with a model pulled:
    ollama pull gemma3:4b
"""

from ui import ChatApp

if __name__ == "__main__":
    app = ChatApp()
    app.mainloop()
