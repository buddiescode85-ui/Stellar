from __future__ import annotations
import asyncio
import importlib.util
import os
import platform
import re
import subprocess
import sys
import time
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import history_db
import main_db

try:
    import helper_ai
except Exception:
    helper_ai = None

try:
    import ollama
except Exception:
    ollama = None

try:
    from dotenv import load_dotenv
except Exception:
    def load_dotenv() -> bool:
        return False

try:
    from openai import OpenAI
except Exception:
    OpenAI = None

try:
    from google import genai
except Exception:
    genai = None


BASE_DIR = Path(__file__).resolve().parent
DESKTOP_DIR = BASE_DIR / "drive-download-20260630T102541Z-3-001"
LOG_FILE = BASE_DIR / "System_Logs.txt"

INPUT_SAMPLE_RATE = 16000
INPUT_SECONDS = 5
GEMINI_MODEL = "gemini-2.5-flash"
OPENROUTER_MODELS = [
    "openai/gpt-oss-120b:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
]
OLLAMA_MODEL = "qwen3:4b"
SITE_URLS = {
    "instagram": "https://www.instagram.com",
    "gmail": "https://mail.google.com",
    "mail": "https://mail.google.com",
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "facebook": "https://www.facebook.com",
    "x": "https://x.com",
    "twitter": "https://x.com",
}
MAC_BROWSER_APPS = {
    "safari": "Safari",
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "chromium": "Chromium",
    "firefox": "Firefox",
    "edge": "Microsoft Edge",
    "microsoft edge": "Microsoft Edge",
    "brave": "Brave Browser",
    "opera": "Opera",
}


def current_time() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def system_log(category: str, level: str, message: str) -> None:
    with open(LOG_FILE, "a") as f:
        f.write(f"[{level}] [{category}] [{current_time()}]: {message}\n")


_MODULE_CACHE: dict[str, Any] = {}


def load_module(module_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module from {file_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _MODULE_CACHE[module_name] = module
    return module


def desktop_module(module_name: str):
    if module_name in _MODULE_CACHE:
        return _MODULE_CACHE[module_name]
    return load_module(module_name, DESKTOP_DIR / f"{module_name}.py")


def require_helper_ai():
    if helper_ai is None:
        raise RuntimeError("helper_ai could not be loaded. Install its AI dependencies, including openai.")
    return helper_ai


@dataclass
class Profile:
    user_id: int
    name: str
    preference: str


class UnifiedAssistant:
    def __init__(self) -> None:
        load_dotenv()
        self.conv_history: list[dict[str, str]] = []
        self.session_history: list[dict[str, str]] = []
        self.important_current_memory: list[str] = []
        self.profile: Profile | None = None
        self.input_mode = "t"
        self.output_mode = "t"
        self.whisper_model = None
        self.gemini_client = self._create_gemini_client()
        self.openrouter_client = None
        if OpenAI is not None and os.getenv("OR_API_KEY"):
            self.openrouter_client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=os.getenv("OR_API_KEY"),
            )

    def _create_gemini_client(self):
        if genai is None:
            return None
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            return None
        return genai.Client(api_key=api_key)

    def initialize_storage(self) -> None:
        main_db.create_table()
        history_db.enable_foreign_key()
        history_db.create_table()
        system_log("SYSTEM", "INFO", "Unified assistant database tables initialized.")

    def choose_io_modes(self) -> None:
        self.input_mode = input("Choose input mode: Voice or Text (Press V for Voice, T for Text): ").strip().lower()
        if self.input_mode == "v":
            from faster_whisper import WhisperModel

            self.whisper_model = WhisperModel("small")
            print("You have chosen: Voice for yourself.")
            system_log("SYSTEM", "INFO", "Voice input mode selected.")
        else:
            self.input_mode = "t"
            print("You have chosen: Text for yourself.")
            system_log("SYSTEM", "INFO", "Text input mode selected.")

        self.output_mode = input("Choose output mode: Voice or Text (Press V for Voice, T for Text): ").strip().lower()
        if self.output_mode == "v":
            print("You have chosen: Voice for the AI.")
        else:
            self.output_mode = "t"
            print("You have chosen: Text for the AI.")
        system_log("SYSTEM", "INFO", "AI output mode selected.")

    def select_profile(self) -> Profile:
        for user in main_db.check_existing():
            if user[2] == 1 and user[3] == 0:
                print(f"{user[0]}: {user[1]} (Private & Inactive)")
            elif user[2] == 1:
                print(f"{user[0]}: {user[1]} (Private)")
            elif user[3] == 0:
                print(f"{user[0]}: {user[1]} (Inactive)")
            else:
                print(f"{user[0]}: {user[1]}")

        choice = input(
            "\nEnter Number of Profile to use it, or\n"
            "Create New Profile (Type N), or\n"
            "Update Preferences of a Profile (Type ID.update), or\n"
            "Deactivate Profile (Type ID.deactivate), or\n"
            "Activate Profile (Type ID.activate), or\n"
            "Exit (type .exit)\n"
            "Enter your Choice: "
        ).strip().lower()

        parts = choice.split(".")
        action = parts[1] if len(parts) > 1 else ""
        raw_id = parts[0]

        if raw_id in {"n", "no", "nope", "nah", "nahh", "negative"}:
            return self._create_profile()
        if raw_id in {"exit", ""}:
            print("Goodbye! Have a Great Day!")
            sys.exit()
        if action == "deactivate":
            self._deactivate_profile(raw_id)
            sys.exit()
        if action == "activate":
            self._activate_profile(raw_id)
            sys.exit()
        if action == "update":
            return self._update_profile(raw_id)
        return self._load_profile(raw_id)

    def _create_profile(self) -> Profile:
        name = input("Enter your name: ").strip()
        preference = input("Enter a description of how you want the AI to behave: ").strip()
        privacy_setting = input("Do you want it to be a Private Profile? (Y/N) ").strip().lower()
        is_private = 1 if privacy_setting == "y" else 0
        if is_private:
            print("Your Profile is Private.")
            print(f"Your Profile Password: {main_db.password}\nKindly save your password.")
        else:
            print("Your Profile is Public.")

        processed_pref = require_helper_ai().summarise_pref(preference)
        user_id = main_db.new_user(name, processed_pref, is_private)
        system_log("PROFILE", "INFO", f"Created new profile with user_id={user_id}.")
        return Profile(user_id=int(user_id), name=name, preference=processed_pref)

    def _load_profile(self, raw_id: str) -> Profile:
        if main_db.fetch_status(raw_id) != 1:
            print("This profile is inactive. Use ID.activate first.")
            sys.exit()

        if main_db.fetch_privacy_setting(raw_id) == 1:
            self._require_profile_password(raw_id, "login")

        try:
            user_id = int(raw_id)
            data = main_db.get_preference(user_id)
            if not data:
                raise ValueError("Profile not found")
            system_log("PROFILE", "INFO", f"Profile selected with user_id={user_id}.")
            return Profile(user_id=user_id, preference=data[0], name=data[1])
        except Exception as exc:
            system_log("PROFILE", "ERROR", f"Invalid profile selection failed: {exc}")
            print("Invalid profile ID")
            sys.exit()

    def _update_profile(self, raw_id: str) -> Profile:
        if main_db.fetch_status(raw_id) != 1:
            print("This profile is inactive. Activate it before updating.")
            sys.exit()
        if main_db.fetch_privacy_setting(raw_id) == 1:
            self._require_profile_password(raw_id, "update")

        preference = input("Enter the new description of how you want the AI to behave: ").strip()
        processed_pref = require_helper_ai().summarise_pref(preference)
        user_id = int(raw_id)
        main_db.update_user_pref(user_id, processed_pref)
        data = main_db.get_preference(user_id)
        system_log("PROFILE", "INFO", f"Profile preferences updated for user_id={user_id}.")
        return Profile(user_id=user_id, preference=data[0], name=data[1])

    def _require_profile_password(self, raw_id: str, purpose: str) -> None:
        password = main_db.fetch_password(raw_id)
        attempts = 3
        while attempts > 0:
            if input("Enter your password: ") == password:
                print("Access Granted!")
                system_log("PROFILE", "INFO", f"Private profile {purpose} granted for user_id={raw_id}.")
                return
            attempts -= 1
            print(f"Invalid password. Attempts remaining: {attempts}")
        system_log("PROFILE", "ERROR", f"Private profile {purpose} failed for user_id={raw_id}.")
        print("Too many attempts failed. Restarting application...")
        sys.exit()

    def _deactivate_profile(self, raw_id: str) -> None:
        user_id = int(raw_id)
        if main_db.fetch_status(user_id) != 1:
            print("This profile is already inactive.")
            return
        confirmation = input(
            "Deactivate Profile\n"
            "This profile will become inactive, but memories and preferences will be preserved.\n"
            "A new activation code will be generated. Continue? (Y/N) "
        ).strip().lower()
        if confirmation == "y":
            activation_code = main_db.deactivate_user(user_id)
            print("Profile Deactivated!")
            print(f"Your Activation Code: {activation_code}\nKindly save it to later activate your profile.")
        else:
            print("Profile deactivation cancelled.")

    def _activate_profile(self, raw_id: str) -> None:
        user_id = int(raw_id)
        if main_db.fetch_status(user_id) == 1:
            print("This profile is already active.")
            return
        stored_code = main_db.fetch_activation_code(user_id)
        attempts = 3
        while attempts > 0:
            code = input("Enter activation code (XXXXX-XXXXX): ").strip()
            if code == stored_code:
                main_db.activate_user(user_id)
                print("Profile Activated! Restart the application to use it.")
                return
            attempts -= 1
            print(f"Invalid Activation Code. Attempts remaining: {attempts}")
        print("Too many attempts. Restart application to try again.")

    def change_profile(self) -> None:
        available_ids = []
        for user in main_db.check_existing():
            print(f"{user[0]}: {user[1]}")
            available_ids.append(user[0])
        changed_profile = int(input("Switch to profile: "))
        if changed_profile not in available_ids:
            print("Invalid Profile ID.")
            return
        if main_db.fetch_privacy_setting(changed_profile) == 1:
            print("Private profiles can only be selected during startup.")
            return
        data = main_db.get_preference(changed_profile)
        self.profile = Profile(user_id=changed_profile, preference=data[0], name=data[1])
        print("Profile Changed!")
        system_log("PROFILE", "INFO", f"Changed active profile to user_id={changed_profile}.")

    def read_user_input(self) -> str:
        if self.input_mode == "v":
            import sounddevice as sd
            from scipy.io.wavfile import write

            print("Recording...")
            recording = sd.rec(int(INPUT_SECONDS * INPUT_SAMPLE_RATE), samplerate=INPUT_SAMPLE_RATE, channels=1)
            sd.wait()
            print("Transcribing...")
            input_file = BASE_DIR / "input.wav"
            write(str(input_file), INPUT_SAMPLE_RATE, recording)
            segments, _ = self.whisper_model.transcribe(str(input_file))
            return "".join(segment.text for segment in segments).strip()
        return input("You: ").strip()

    async def text_to_speech(self, text: str) -> Path:
        import edge_tts

        output = BASE_DIR / "output.wav"
        communicate = edge_tts.Communicate(text, "en-IN-NeerjaNeural")
        await communicate.save(str(output))
        return output

    def speak_or_print(self, response: str) -> None:
        if self.output_mode == "v":
            from playsound3 import playsound

            output = asyncio.run(self.text_to_speech(response))
            playsound(str(output))
        print("AI: " + response)

    def ask_ai(self, prompt: str) -> str:
        if self.gemini_client is not None:
            try:
                system_log("AI", "INFO", "Sending request to Gemini model.")
                response = self.gemini_client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
                return response.text
            except Exception as exc:
                system_log("AI", "WARNING", f"Gemini request failed, falling back to OpenRouter: {exc}")

        for model in OPENROUTER_MODELS:
            if self.openrouter_client is None:
                break
            try:
                system_log("AI", "INFO", f"Using OpenRouter model: {model}.")
                response = self.openrouter_client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                )
                return response.choices[0].message.content
            except Exception as exc:
                system_log("AI", "WARNING", f"OpenRouter model failed: {model}. Error: {exc}")

        if ollama is None:
            raise RuntimeError("No AI provider is available. Install google-genai/openai or ollama.")
        system_log("AI", "WARNING", "All remote AI models failed; switching to Ollama.")
        response = ollama.chat(model=OLLAMA_MODEL, messages=[{"role": "user", "content": prompt}])
        text = response["message"]["content"]
        return text.split("...done thinking.")[-1].strip()

    def summarize_if_needed(self) -> None:
        if len(self.conv_history) <= 24:
            return
        system_log("AI", "INFO", "Summarizing current conversation history.")
        self.important_current_memory.append(require_helper_ai().current_chat_summariser(self.conv_history))
        self.conv_history = self.conv_history[-7:]

    def build_ai_prompt(self, question: str) -> str:
        assert self.profile is not None
        conversation_text = "\n".join(
            f"{msg['role'].title()}: {msg['content']}"
            for msg in self.conv_history[-25:]
        )
        memories = history_db.access_history(self.profile.user_id)
        memory_text = "\n\n".join(f"[{timestamp}]\n{summary}" for summary, timestamp in memories)
        desktop_help = ", ".join(sorted(COMMAND_HINTS))

        return f"""
You are a unified voice and desktop assistant.

Rules:
1. Always respond in a friendly and helpful manner.
2. Keep responses concise and to the point.
3. Do not use the * symbol.
4. Respond according to the user's preference.
5. Do not greet the user in every response.
6. Desktop commands already handled by the system should be acknowledged briefly.

User Name: {self.profile.name}
Preference: {self.profile.preference}

Available desktop command areas:
{desktop_help}

Important Facts from Current Session:
{self.important_current_memory}

Conversation So Far:
{conversation_text}

Past Sessions:
{memory_text}

User's question: {question}
"""

    def save_session_and_exit(self) -> None:
        assert self.profile is not None
        now = current_time()
        response = "Goodbye! Have a great day ahead!"
        self.speak_or_print(response)
        processed_session = require_helper_ai().summarise_session(self.session_history)
        history_db.store_history(now, self.profile.user_id, processed_session)
        system_log("DATABASE", "INFO", f"Stored session history for user_id={self.profile.user_id}.")

    def run(self) -> None:
        self.initialize_storage()
        self.choose_io_modes()
        self.profile = self.select_profile()

        print("Type exit, goodbye, bye, quit, or close to close the application.")
        print("Type .CHANGE to change public profiles.")
        print("Type .HELP to show assistant commands.")
        system_log("SYSTEM", "INFO", "Unified assistant session started.")

        while True:
            self.summarize_if_needed()
            question = self.read_user_input()
            print("\nYou: " + question)

            if not question:
                print("No input detected.")
                continue

            normalized = question.lower().strip()
            if normalized == ".help":
                print_help()
                continue
            if normalized == ".change":
                self.change_profile()
                continue
            if is_exit_command(normalized):
                self.save_session_and_exit()
                break

            self.conv_history.append({"role": "user", "content": question})
            self.session_history.append({"role": "user", "content": question})

            desktop_response = handle_desktop_command(question)
            if desktop_response is not None:
                self.speak_or_print(desktop_response)
                self.conv_history.append({"role": "assistant", "content": desktop_response})
                self.session_history.append({"role": "assistant", "content": desktop_response})
                continue

            print("\nAI is thinking...\n")
            try:
                response = self.ask_ai(self.build_ai_prompt(question))
                self.speak_or_print(response)
                self.conv_history.append({"role": "assistant", "content": response})
                self.session_history.append({"role": "assistant", "content": response})
            except Exception as exc:
                system_log("SYSTEM", "ERROR", f"Unexpected unified loop error: {exc}")
                print(f"An error occurred: {exc}")


def is_exit_command(text: str) -> bool:
    text = text.strip("?!. ")
    exit_phrases = {
        "exit",
        "quit",
        "close",
        "bye",
        "goodbye",
        "please exit",
        "please quit",
        "please close",
    }
    return text in exit_phrases


def first_number(text: str, default: int | None = None) -> int | None:
    match = re.search(r"(\d+)", text)
    if match:
        return int(match.group(1))
    return default


def has_word(text: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def command_result(result: dict[str, Any]) -> str:
    if result.get("status") == "ok":
        if result.get("message"):
            return str(result["message"])
        details = {k: v for k, v in result.items() if k != "status"}
        return "Done." if not details else ", ".join(f"{k}: {v}" for k, v in details.items())
    return "I could not complete that desktop action: " + str(result.get("message", "unknown error"))


def extract_after_keywords(text: str, keywords: list[str]) -> str:
    lower = text.lower()
    for keyword in keywords:
        idx = lower.find(keyword)
        if idx != -1:
            return text[idx + len(keyword):].strip(" :")
    return ""


def normalize_site_url(raw_target: str) -> str:
    target = raw_target.strip()
    lower = target.lower()
    if lower in SITE_URLS:
        return SITE_URLS[lower]
    if lower.startswith("http://") or lower.startswith("https://"):
        return target
    if " " in target:
        return f"https://www.google.com/search?q={target.replace(' ', '+')}"
    if "." not in target:
        return f"https://{target}.com"
    return f"https://{target}"


def open_site_in_browser(site: str, browser_name: str) -> dict[str, Any]:
    url = normalize_site_url(site)
    browser = browser_name.strip().lower()
    system = platform.system()

    try:
        if system == "Darwin":
            app_name = MAC_BROWSER_APPS.get(browser, browser_name.strip())
            subprocess.Popen(["open", "-a", app_name, url])
            return {"status": "ok", "message": f"Opened {url} in {app_name}"}

        if system == "Windows":
            if browser in {"edge", "microsoft edge"}:
                webbrowser.get("windows-default").open(url)
            else:
                try:
                    webbrowser.get(browser).open(url)
                except Exception:
                    webbrowser.open(url)
            return {"status": "ok", "message": f"Opened {url} in {browser_name}"}

        if browser in {"firefox", "chrome", "chromium", "brave", "opera"}:
            try:
                webbrowser.get(browser).open(url)
            except Exception:
                webbrowser.open(url)
        else:
            webbrowser.open(url)
        return {"status": "ok", "message": f"Opened {url} in {browser_name}"}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


def handle_volume_command(text: str, lower: str) -> str | None:
    if "volume" not in lower and "mute" not in lower:
        return None
    volume_control = desktop_module("volume_control")
    if "unmute" in lower:
        return command_result(volume_control.unmute_volume())
    if "toggle mute" in lower:
        return command_result(volume_control.toggle_mute())
    if "mute" in lower:
        return command_result(volume_control.mute_volume())
    if "increase" in lower or "raise" in lower or "up" in lower:
        return command_result(volume_control.increase_volume(first_number(lower, 10)))
    if "decrease" in lower or "lower" in lower or "down" in lower or "reduce" in lower:
        return command_result(volume_control.decrease_volume(first_number(lower, 10)))
    if "set" in lower:
        level = first_number(lower)
        if level is None:
            return "Tell me the volume level from 0 to 100."
        return command_result(volume_control.set_volume(level))
    if "what" in lower or "status" in lower or "current" in lower or "get" in lower:
        return command_result(volume_control.get_volume())
    return None


def handle_brightness_command(text: str, lower: str) -> str | None:
    if "brightness" not in lower:
        return None
    brightness_control = desktop_module("brightness_control")
    if "increase" in lower or "raise" in lower or "up" in lower:
        return command_result(brightness_control.increase_brightness(first_number(lower, 10)))
    if "decrease" in lower or "lower" in lower or "down" in lower or "reduce" in lower:
        return command_result(brightness_control.decrease_brightness(first_number(lower, 10)))
    if "set" in lower:
        level = first_number(lower)
        if level is None:
            return "Tell me the brightness level from 0 to 100."
        return command_result(brightness_control.set_brightness(level))
    if "what" in lower or "status" in lower or "current" in lower or "get" in lower:
        return command_result(brightness_control.get_brightness())
    return None


def handle_wifi_bluetooth_command(text: str, lower: str) -> str | None:
    wifi_bluetooth = None
    if "wifi" in lower or "wi-fi" in lower:
        wifi_bluetooth = desktop_module("wifi_bluetooth")
        if "turn on" in lower or has_word(lower, "enable") or has_word(lower, "on"):
            return command_result(wifi_bluetooth.enable_wifi())
        if "turn off" in lower or has_word(lower, "disable") or has_word(lower, "off"):
            return command_result(wifi_bluetooth.disable_wifi())
        if has_word(lower, "toggle"):
            return command_result(wifi_bluetooth.toggle_wifi())
        if has_word(lower, "status") or has_word(lower, "is") or has_word(lower, "check"):
            return command_result(wifi_bluetooth.get_wifi_status())

    if "bluetooth" in lower:
        wifi_bluetooth = wifi_bluetooth or desktop_module("wifi_bluetooth")
        if "turn on" in lower or has_word(lower, "enable") or has_word(lower, "on"):
            return command_result(wifi_bluetooth.enable_bluetooth())
        if "turn off" in lower or has_word(lower, "disable") or has_word(lower, "off"):
            return command_result(wifi_bluetooth.disable_bluetooth())
        if has_word(lower, "toggle"):
            return command_result(wifi_bluetooth.toggle_bluetooth())
        if has_word(lower, "status") or has_word(lower, "is") or has_word(lower, "check"):
            return command_result(wifi_bluetooth.get_bluetooth_status())
    return None


def handle_browser_command(text: str, lower: str) -> str | None:
    browser_automation = None
    browser_match = re.match(
        r"^open\s+(?P<site>.+?)\s+(?:in|using|with)\s+(?P<browser>[a-z0-9 ._-]+)$",
        lower,
        flags=re.IGNORECASE,
    )
    if browser_match:
        site = browser_match.group("site").strip()
        browser = browser_match.group("browser").strip()
        return command_result(open_site_in_browser(site, browser))
    if lower.startswith("open website "):
        browser_automation = desktop_module("browser_automation")
        return command_result(browser_automation.open_url(text[len("open website "):].strip()))
    if lower.startswith("open url "):
        browser_automation = desktop_module("browser_automation")
        return command_result(browser_automation.open_url(text[len("open url "):].strip()))
    if lower.startswith("open "):
        browser_automation = desktop_module("browser_automation")
        target = text[len("open "):].strip()
        if "." in target or target.startswith("http"):
            return command_result(browser_automation.open_url(target))
        if target.lower() in {"gmail", "mail"}:
            return command_result(browser_automation.open_gmail())
        if target.lower().startswith("youtube"):
            query = target[7:].strip()
            return command_result(browser_automation.open_youtube(query))
        return command_result(browser_automation.system_open_app(target))
    if lower.startswith("close "):
        browser_automation = desktop_module("browser_automation")
        target = text[len("close "):].strip()
        return command_result(browser_automation.close_system_app(target))
    if lower.startswith("google "):
        browser_automation = desktop_module("browser_automation")
        return command_result(browser_automation.google_search(text[len("google "):].strip()))
    if lower.startswith("search google for "):
        browser_automation = desktop_module("browser_automation")
        return command_result(browser_automation.google_search(text[len("search google for "):].strip()))
    if lower.startswith("youtube "):
        browser_automation = desktop_module("browser_automation")
        return command_result(browser_automation.open_youtube(text[len("youtube "):].strip()))
    return None


def handle_screen_command(text: str, lower: str) -> str | None:
    if lower.startswith("click "):
        screen_vision = desktop_module("screen_vision")
        target = text[len("click "):].strip()
        return command_result(screen_vision.click_text(target))
    if lower.startswith("find text "):
        screen_vision = desktop_module("screen_vision")
        target = text[len("find text "):].strip()
        return command_result(screen_vision.find_text_on_screen(target))
    if lower.startswith("press "):
        screen_vision = desktop_module("screen_vision")
        key = text[len("press "):].strip()
        return command_result(screen_vision.press_key(key))
    if lower.startswith("type "):
        screen_vision = desktop_module("screen_vision")
        to_type = text[len("type "):].strip()
        return command_result(screen_vision.type_into_focused(to_type))
    return None


def handle_gesture_command(text: str, lower: str) -> str | None:
    if "gesture" not in lower and "hand control" not in lower:
        return None
    gesture_control = desktop_module("gesture_control")
    if "start" in lower or "enable" in lower or "turn on" in lower:
        return command_result(gesture_control.start_gesture_control())
    if "stop" in lower or "disable" in lower or "turn off" in lower:
        return command_result(gesture_control.stop_gesture_control())
    if "status" in lower or "running" in lower:
        return command_result(gesture_control.gesture_status())
    return None


def handle_instagram_command(text: str, lower: str) -> str | None:
    if "instagram" not in lower or "message" not in lower:
        return None
    browser_automation = desktop_module("browser_automation")
    match = re.search(r"message\s+@?([\w.]+)\s+(.+)", text, flags=re.IGNORECASE)
    if not match:
        return "Use: message USERNAME MESSAGE on Instagram."
    username, message = match.group(1), match.group(2)
    message = re.sub(r"\s+on\s+instagram\s*$", "", message, flags=re.IGNORECASE)
    return command_result(browser_automation.message_instagram(username, message))


COMMAND_HANDLERS: list[Callable[[str, str], str | None]] = [
    handle_volume_command,
    handle_brightness_command,
    handle_wifi_bluetooth_command,
    handle_instagram_command,
    handle_browser_command,
    handle_screen_command,
    handle_gesture_command,
]

COMMAND_HINTS = {
    "volume",
    "brightness",
    "wifi",
    "bluetooth",
    "open/close apps",
    "open websites",
    "google search",
    "youtube search",
    "instagram messages",
    "click visible text",
    "find screen text",
    "press keys",
    "type focused text",
    "gesture control",
}


def handle_desktop_command(text: str) -> str | None:
    lower = text.lower().strip()
    for handler in COMMAND_HANDLERS:
        try:
            response = handler(text, lower)
        except Exception as exc:
            return f"I could not load that desktop feature: {exc}"
        if response is not None:
            system_log("DESKTOP", "INFO", f"Handled desktop command: {text}")
            return response
    return None


def print_help() -> None:
    print(
        "Commands:\n"
        ".CHANGE - change public profiles\n"
        "exit/goodbye/bye/quit/close - exit and save session memory\n"
        "set/increase/decrease volume 50\n"
        "set/increase/decrease brightness 50\n"
        "turn on/off wifi, turn on/off bluetooth\n"
        "open gmail, open youtube music, open example.com, close chrome\n"
        "google python decorators, youtube lo-fi music\n"
        "click Submit, find text Settings, press enter, type hello\n"
        "start gesture control, stop gesture control, gesture status\n"
    )


if __name__ == "__main__":
    try:
        UnifiedAssistant().run()
    finally:
        try:
            if "browser_automation" in _MODULE_CACHE:
                _MODULE_CACHE["browser_automation"].close_browser()
        except Exception:
            pass
