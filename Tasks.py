"""
Personal Assistant — Task Executor
Handles slash commands and quick action shortcuts.
"""

import subprocess
import sys
import webbrowser
import datetime
import platform
import psutil


QUICK_COMMANDS = {
    "open_mail": ["open mail", "open my mail", "open gmail", "check mail", "check my mail"],
    "open_browser": ["open browser", "open chrome", "open my browser"],
}


class TaskManager:
    @staticmethod
    def get_system_time():
        now = datetime.datetime.now()
        return f"Current System Time: {now.strftime('%Y-%m-%d %H:%M:%S')}"

    @staticmethod
    def get_system_info():
        sys_info = platform.system() + " " + platform.release()
        cpu_usage = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory()
        return f"OS: {sys_info} | CPU Usage: {cpu_usage}% | RAM Usage: {ram.percent}%"

    @staticmethod
    def quick_match(text: str):
        """Returns a status string if text matches an obvious action, else None."""
        lowered = text.lower().strip()
        for action_type, phrases in QUICK_COMMANDS.items():
            if any(phrase in lowered for phrase in phrases):
                return TaskManager.run(action_type)
        return None

    @staticmethod
    def run(action_type: str) -> str:
        if action_type == "open_mail":
            webbrowser.open("https://mail.google.com")
            return "Opened Gmail in your browser."
        if action_type == "open_browser":
            webbrowser.open("https://google.com")
            return "Opened browser."
        return f"Unknown action: {action_type}"

    @staticmethod
    def process_command(command: str):
        """Processes slash commands (starting with '/')"""
        cmd = command.strip().lower()
        if cmd == "/time":
            return TaskManager.get_system_time()
        elif cmd == "/sysinfo":
            return TaskManager.get_system_info()
        elif cmd == "/help":
            return (
                "Available Commands:\n"
                "/time      — Get current system time\n"
                "/sysinfo   — Get CPU & RAM usage\n"
                "/help      — Show this message"
            )
        else:
            return f"Unknown command: {command}. Type /help for a list."
