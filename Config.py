class Config:
    APP_NAME = "Personal AI Assistant"
    OLLAMA_API_URL = "http://localhost:11434/api/chat"
    OLLAMA_TAGS_URL = "http://localhost:11434/api/tags"
    
    # Models to show in the dropdown. 
    # The assistant will try to use the selected one.
    DEFAULT_MODEL = "llama3.1:latest"
    AVAILABLE_MODELS = [
        "llama3.1:latest",
        "qwen2:0.5b"
    ]
    
    # UI Theme settings
    THEME_COLOR = "dark-blue"
    APPEARANCE_MODE = "dark"
    
    # System Prompt for the assistant behavior
    SYSTEM_PROMPT = (
        "You are a helpful, smart, and concise personal AI assistant. "
        "Provide brief and direct answers without unnecessary formatting unless asked."
    )
