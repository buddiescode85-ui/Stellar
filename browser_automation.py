"""
browser_automation.py - Browser & Social Automation via Selenium + System App Launcher
Reuses a single Chrome driver for the whole session.
"""

import os
import time
import platform
import subprocess

# ── driver singleton ──────────────────────────────────────────────────────────
_driver = None

def _get_driver():
    global _driver
    if _driver is not None:
        try:
            _ = _driver.title
            return _driver
        except Exception:
            _driver = None

    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    from webdriver_manager.chrome import ChromeDriverManager

    opts = Options()
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_experimental_option("excludeSwitches", ["enable-logging"])
    opts.add_argument("--log-level=3")

    dir_path = os.path.dirname(os.path.abspath(__file__))
    profile_dir = os.path.join(dir_path, "chrome_profile")
    opts.add_argument(f"--user-data-dir={profile_dir}")

    os.environ["WDM_LOG"] = "0"
    os.environ["WDM_PRINT_FIRST_LINE"] = "False"

    service = Service(ChromeDriverManager().install())
    _driver = webdriver.Chrome(service=service, options=opts)
    _driver.maximize_window()
    return _driver


def close_browser():
    global _driver
    try:
        if _driver:
            _driver.quit()
    except Exception:
        pass
    _driver = None
    return {"status": "ok", "message": "Browser closed"}


# ── URL / navigation ──────────────────────────────────────────────────────────

def open_url(url: str):
    try:
        if "." not in url and not url.startswith("http") and "/" not in url and " " not in url:
            url = url + ".com"
        if not url.startswith("http"):
            url = "https://" + url
        d = _get_driver()
        d.get(url)
        time.sleep(0.8)
        return {"status": "ok", "url": url, "title": d.title}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def google_search(query: str):
    try:
        from selenium.webdriver.common.by import By
        d = _get_driver()
        d.get(f"https://www.google.com/search?q={query}")
        time.sleep(1.5)
        results = [el.text for el in d.find_elements(By.CSS_SELECTOR, "h3") if el.text][:5]
        return {"status": "ok", "query": query, "top_results": results}
    except Exception as e:
        return {"status": "error", "message": str(e)}


# ── Social shortcuts ──────────────────────────────────────────────────────────

def open_youtube(query: str = ""):
    url = (f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"
           if query else "https://www.youtube.com")
    return open_url(url)


def open_gmail():
    return open_url("https://mail.google.com")


def message_instagram(username: str, message: str):
    try:
        from selenium.webdriver.common.by import By
        from selenium.webdriver.common.keys import Keys

        d = _get_driver()
        
        # 1. Navigate to user's profile
        profile_url = f"https://www.instagram.com/{username}/"
        d.get(profile_url)
        time.sleep(4.0)
        
        # 2. Try to find the Message button
        message_btn = None
        for selector in [
            "//div[text()='Message']",
            "//button[text()='Message']",
            "//a[text()='Message']",
            "//div[contains(text(), 'Message')]",
            "//button[contains(text(), 'Message')]"
        ]:
            try:
                message_btn = d.find_element(By.XPATH, selector)
                if message_btn:
                    break
            except Exception:
                pass
                
        if not message_btn:
            for el in d.find_elements(By.TAG_NAME, "button") + d.find_elements(By.TAG_NAME, "div"):
                try:
                    if el.text.strip().lower() == "message":
                        message_btn = el
                        break
                except Exception:
                    pass

        if not message_btn:
            return {"status": "error", 
                    "message": f"Could not find 'Message' button on profile page of '{username}'. "
                               "Are you logged into Instagram in this browser session?"}

        message_btn.click()
        time.sleep(4.0)

        # 3. Handle potential popups
        for selector in [
            "//button[text()='Not Now']",
            "//button[contains(text(), 'Not Now')]"
        ]:
            try:
                not_now = d.find_element(By.XPATH, selector)
                not_now.click()
                time.sleep(1.0)
                break
            except Exception:
                pass

        # 4. Find the message input textbox
        text_box = None
        for selector in [
            "//div[@role='textbox']",
            "//textarea[contains(@placeholder, 'Message')]",
            "//p"
        ]:
            try:
                elements = d.find_elements(By.XPATH, selector)
                for el in elements:
                    if (el.get_attribute("role") == "textbox" or 
                        el.get_attribute("contenteditable") == "true" or 
                        "message" in (el.get_attribute("placeholder") or "").lower() or
                        "message" in (el.get_attribute("aria-label") or "").lower()):
                        text_box = el
                        break
                if text_box:
                    break
            except Exception:
                pass

        if not text_box:
            try:
                text_box = d.find_element(By.CSS_SELECTOR, "div[role='textbox'], div[contenteditable='true'], textarea")
            except Exception:
                pass

        if not text_box:
            return {"status": "error", "message": "Could not locate DM chat box. Are you logged in?"}

        # 5. Focus, type, and send
        text_box.click()
        time.sleep(0.5)
        text_box.send_keys(message)
        time.sleep(0.5)
        text_box.send_keys(Keys.ENTER)

        return {"status": "ok", "message": f"Successfully sent message '{message}' to '{username}' on Instagram."}
    except Exception as e:
        return {"status": "error", "message": f"Instagram automation failed: {str(e)}"}


# ── System app launcher & closer ──────────────────────────────────────────────

def system_open_app(app_name: str):
    """Open a system application. Supports UWP Store apps on Windows."""
    try:
        low = app_name.lower().strip()
        OS = platform.system()

        # ── Windows UWP URI mappings ──────────────────────────────────────────
        if OS == "Windows":
            uwp_map = {
                "instagram": "instagram:",
                "insta": "instagram:",
                "spotify": "spotify:",
                "netflix": "netflix:",
                "whatsapp": "whatsapp:",
                "telegram": "tg:",
                "calculator": "calculator:",
                "calendar": "outlookcal:",
                "mail": "outlookmail:",
                "photos": "ms-photos:",
                "camera": "microsoft.windows.camera:",
                "maps": "bingmaps:",
                "store": "ms-windows-store:",
                "xbox": "xbox:",
            }

            # Check UWP map first
            for key, uri in uwp_map.items():
                if key in low:
                    os.system(f"start {uri}")
                    return {"status": "ok", "message": f"Launched {app_name} (system app)"}

            # Standard executables
            if "explorer" in low or "file explorer" in low:
                os.startfile("explorer.exe")
            elif "settings" in low:
                os.system("start ms-settings:")
            elif "cmd" in low or "command prompt" in low:
                os.startfile("cmd.exe")
            elif "notepad" in low:
                os.startfile("notepad.exe")
            else:
                os.startfile(app_name)
        else:
            if "explorer" in low or "file explorer" in low:
                subprocess.Popen(["open", "."])
            else:
                subprocess.Popen(["open", "-a", app_name] if OS == "Darwin" else [app_name])
        return {"status": "ok", "message": f"Launched {app_name}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def close_system_app(app_name: str):
    try:
        low = app_name.lower().strip()
        if "browser" in low or "chrome" in low:
            return close_browser()
            
        OS = platform.system()
        if OS == "Windows":
            import win32gui
            import win32con
            
            closed = False
            
            def callback(hwnd, extra):
                nonlocal closed
                if not win32gui.IsWindowVisible(hwnd):
                    return True
                title = win32gui.GetWindowText(hwnd).lower()
                cls = win32gui.GetClassName(hwnd)
                
                # File explorer windows have class 'CabinetWClass'
                if ("explorer" in low or "file explorer" in low) and cls == "CabinetWClass":
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                    closed = True
                # Settings app title is 'Settings' and class is 'ApplicationFrameWindow'
                elif "settings" in low and ("settings" in title or cls == "ApplicationFrameWindow") and "settings" in title:
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                    closed = True
                elif "notepad" in low and cls == "Notepad":
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                    closed = True
                elif low in title:
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                    closed = True
                return True
                
            win32gui.EnumWindows(callback, None)
            if closed:
                return {"status": "ok", "message": f"Closed window for {app_name}"}
            else:
                # Fallback to taskkill for specific apps
                if "explorer" in low or "file explorer" in low:
                    return {"status": "error", "message": "Could not find open File Explorer window"}
                
                proc_map = {
                    "settings": "SystemSettings.exe",
                    "notepad": "notepad.exe",
                    "cmd": "cmd.exe"
                }
                for k, v in proc_map.items():
                    if k in low:
                        os.system(f"taskkill /f /im {v}")
                        return {"status": "ok", "message": f"Terminated {app_name}"}
                return {"status": "error", "message": f"No active window found for {app_name}"}
        else:
            if "explorer" in low or "file explorer" in low:
                return {"status": "error", "message": "Close app is only fully supported on Windows"}
            else:
                subprocess.run(["pkill", "-f", app_name])
                return {"status": "ok", "message": f"Sent close signal to {app_name}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
