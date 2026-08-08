import datetime
import platform
import psutil

class TaskManager:
    @staticmethod
    def get_system_time():
        """Returns the current system time as a formatted string."""
        now = datetime.datetime.now()
        return f"Current System Time: {now.strftime('%Y-%m-%d %H:%M:%S')}"

    @staticmethod
    def get_system_info():
        """Returns basic system and resource usage info."""
        sys_info = platform.system() + " " + platform.release()
        cpu_usage = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory()
        return f"OS: {sys_info} | CPU Usage: {cpu_usage}% | RAM Usage: {ram.percent}%"
        
    @staticmethod
    def process_command(command: str):
        """Processes special UI commands (starting with '/')"""
        cmd = command.strip().lower()
        if cmd == "/time":
            return TaskManager.get_system_time()
        elif cmd == "/sysinfo":
            return TaskManager.get_system_info()
        elif cmd == "/help":
            return "Available Commands:\n/time - Get current time\n/sysinfo - Get CPU/RAM usage\n/help - Show this message"
        else:
            return f"Unknown command: {command}. Type /help for a list of commands."
