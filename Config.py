ASSISTANT_NAME = "Personal AI Assistant"
OLLAMA_MODEL = "llama3.1:latest"

SYSTEM_PROMPT = (
    "You are a helpful, smart, and concise personal AI assistant. "
    "Provide brief and direct answers without unnecessary formatting unless asked."
)

class Config:
    APP_NAME = ASSISTANT_NAME
    OLLAMA_API_URL = "http://localhost:11434/api/chat"
    OLLAMA_TAGS_URL = "http://localhost:11434/api/tags"
    
    DEFAULT_MODEL = OLLAMA_MODEL
    AVAILABLE_MODELS = [
        "llama3.1:latest",
        "qwen2:0.5b"
    ]
    
    THEME_COLOR = "dark-blue"
    APPEARANCE_MODE = "dark"
    
    SYSTEM_PROMPT = SYSTEM_PROMPT
