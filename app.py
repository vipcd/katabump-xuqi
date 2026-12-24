#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import json
import time
import subprocess
import requests
from seleniumbase import SB

# 从环境变量获取账号密码和 TG 配置
EMAIL        = os.environ.get("KATABUMP_EMAIL") or ""
PASSWORD     = os.environ.get("KATABUMP_PASSWORD") or ""
TG_CHAT_ID   = os.environ.get("TG_CHAT_ID") or ""
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN") or ""
COOKIE_FILE  = os.environ.get("KATABUMP_COOKIE_FILE") or ""

BASE_URL = "https://dashboard.katabump.com"


def send_tg_message(status_icon, status_text, time_left=""):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG_BOT_TOKEN 或 TG_CHAT_ID，跳过 Telegram 推送。")
        return

    local_time = time.gmtime(time.time() + 8 * 3600)
    current_time_str = time.strftime("%Y-%m-%d %H:%M:%S", local_time)

    if "@" in EMAIL:
        name, domain = EMAIL.split("@", 1)
        masked_email = f"{name[:2]}****{name[-2:]}@{domain}" if len(name) > 4 else f"{name}@{domain}"
    else:
        masked_email = (EMAIL[:2] + "****") if EMAIL else "unknown"

    extra = f"\n📝 详情: {time_left}" if time_left and time_left != "未知" else ""
    text = (
        f"🇫🇷 katabump 续期通知\n\n"
        f"{status_icon} {status_text}\n"
        f"👤 续期账户: {masked_email}\n"
        f"⏱️ 续期时间: {current_time_str}{extra}"
    )

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": TG_CHAT_ID, "text": text}, timeout=10)
        if r.status_code == 200:
            print("📩 Telegram 通知发送成功！")
        else:
            print(f"⚠️ Telegram 通知发送失败: {r.text}")
    except Exception as e:
        print(f"⚠️ Telegram 通知发送异常: {e}")


_EXISTS_JS = """
(function(){
    return document.querySelector('input[name="cf-turnstile-response"]') !== null
        || document.querySelector('iframe[src*="challenges.cloudflare.com"]') !== null;
})()
"""

_SOLVED_JS = """
(function(){
    var i = document.querySelector('input[name="cf-turnstile-response"]');
    return !!(i && i.value && i.value.length > 20);
})()
"""


def js_fill_input(sb, selectors, text: str):
    for sel in selectors:
        try:
            el = sb.find_element(sel, timeout=2)
            if el:
                safe_text = text.replace("\\", "\\\\").replace('"', '\\"')
                sb.execute_script(f"""
                (function(){{
                    var el = document.querySelector('{sel}');
                    if (!el) return;
                    el.focus();
                    var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                    if (setter) setter.call(el, "{safe_text}");
                    else el.value = "{safe_text}";
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }})()
                """)
                return sel
        except Exception:
            continue
    return ""


def _activate_window():
    for cls in ["chrome", "chromium", "Chromium", "Chrome", "google-chrome"]:
        try:
            r = subprocess.run(
                ["xdotool", "search", "--onlyvisible", "--class", cls],
                capture_output=True, text=True, timeout=3
            )
            wids = [w for w in r.stdout.strip().splitlines() if w.strip()]
            if wids:
                subprocess.run(["xdotool", "windowactivate", "--sync", wids[0]], timeout=3, stderr=subprocess.DEVNULL)
                time.sleep(0.3)
                return
        except Exception:
            pass


def _save_cookies(sb):
    if not COOKIE_FILE:
        return
    try:
        cookies = sb.driver.get_cookies()
        os.makedirs(os.path.dirname(os.path.abspath(COOKIE_FILE)), exist_ok=True)
        with open(COOKIE_FILE, "w", encoding="utf-8") as f:
            json.dump(cookies, f, ensure_ascii=False, indent=2)
        print(f"💾 已保存 Cookie 到 {COOKIE_FILE}")
    except Exception as e:
        print(f"⚠️ 保存 Cookie 失败: {e}")


def _load_cookies(sb) -> bool:
    if not COOKIE_FILE or not os.path.exists(COOKIE_FILE):
        return False
    try:
        with open(COOKIE_FILE, "r", encoding="utf-8") as f:
            cookies = json.load(f)
        if not cookies:
            return False
        sb.uc_open_with_reconnect(BASE_URL + "/auth/login", reconnect_time=6)
        time.sleep(3)
        for c in cookies:
            c.pop("sameSite", None)
            try:
                sb.driver.add_cookie(c)
            except Exception:
                pass
        sb.uc_open_with_reconnect(BASE_URL + "/dashboard", reconnect_time=6)
        time.sleep(4)
        cur_url = sb.get_current_url().split("?")[0].lower()
        if cur_url.startswith(f"{BASE_URL}/dashboard"):
            print("✅ 通过已保存 Cookie 免登录进入 Dashboard")
            return True
    except Exception as e:
        print(f"⚠️ 加载 Cookie 失败: {e}")
    return False


def handle_turnstile(sb) -> bool:
    print("🔍 处理 Cloudflare Turnstile 验证...")
    time.sleep(2)

    if sb.execute_script(_SOLVED_JS):
        print("✅ 已静默通过")
        return True

    _activate_window()

    for attempt in range(4):
        if sb.execute_script(_SOLVED_JS):
            print(f"✅ Turnstile 通过（第 {attempt} 次尝试）")
            return True

        print(f"🖱️ 第 {attempt + 1} 次尝试处理 Turnstile...")
        clicked = False
        if hasattr(sb, "uc_gui_handle_captcha"):
            try:
                sb.uc_gui_handle_captcha()
                clicked = True
            except Exception as e:
                print(f"⚠️ uc_gui_handle_captcha 异常: {e}")

        if not clicked:
            try:
                sb.uc_gui_click_captcha()
            except Exception as e:
                print(f"⚠️ uc_gui_click_captcha 异常: {e}")

        for _ in range(16):
            time.sleep(0.5)
            if sb.execute_script(_SOLVED_JS):
                print(f"✅ Turnstile 通过（第 {attempt + 1} 次尝试）")
                return True

        time.sleep(1.5)

    print("  ❌ Turnstile 多次尝试均未通过")
    return False


def _is_dashboard(sb) -> bool:
    cur_url = sb.get_current_url().split("?")[0].lower()
    page_title = (sb.get_title() or "").lower()
    return cur_url.startswith(f"{BASE_URL}/dashboard") or "dashboard | katabump" in page_title


def login(sb) -> bool:
    if _load_cookies(sb):
        return True

    print(f"🌐 打开登录页面: {BASE_URL}/auth/login")
    sb.uc_open_with_reconnect(BASE_URL + "/auth/login", reconnect_time=8)

    cf_passed = False
    for i in range(30):
        page_src = (sb.get_page_source() or "").lower()
        if 'name="email"' in page_src or 'type="email"' in page_src:
            cf_passed = True
            print(f"✅ Cloudflare 验证已通过（{i + 1}s）")
            break
        time.sleep(1)
    if not cf_passed:
        print("⚠️ Cloudflare 验证可能未通过，继续尝试...")

    try:
        sb.wait_for_element('input[type="email"]', timeout=15)
    except Exception:
        print("❌ 页面未加载出登录表单")
        sb.save_screenshot("login_load_fail.png")
        return False

    try:
        for btn in sb.find_elements("button"):
            if "accept" in (btn.text or "").lower():
                btn.click()
                time.sleep(0.5)
                break
    except Exception:
        pass

    print("📧 填写邮箱...")
    email_sel = js_fill_input(sb, ['input[type="email"]', 'input[name="email"]'], EMAIL)
    time.sleep(1)

    print("🔑 填写密码...")
    pwd_sel = js_fill_input(sb, ['input[type="password"]', 'input[name="password"]'], PASSWORD)
    time.sleep(2)

    ts_found = False
    for i in range(10):
        if sb.execute_script(_EXISTS_JS):
            ts_found = True
            print(f"✅ 检测到 Turnstile（{i + 1}s）")
            break
        time.sleep(1)

    if ts_found and not handle_turnstile(sb):
        print("❌ 登录界面的 Turnstile 验证失败")
        sb.save_screenshot("login_turnstile_fail.png")
        return False

    print("🖱️ 提交登录表单...")
    submitted = False
    for sel in ['button[type="submit"]', 'form button.btn-primary']:
        try:
            btn = sb.find_element(sel, timeout=2)
            btn.click()
            submitted = True
            break
        except Exception:
            continue
    if not submitted and pwd_sel:
        sb.press_keys(pwd_sel, "\n")

    for _ in range(15):
        time.sleep(1)
        if _is_dashboard(sb):
            print(f"✅ 登录成功！(URL: {sb.get_current_url()}, Title: {sb.get_title()})")
            _save_cookies(sb)
            return True

    print(f"❌ 登录失败，未跳转到 Dashboard。(URL: {sb.get_current_url()}, Title: {sb.get_title()})")
    sb.save_screenshot("login_failed.png")
    return False


def _read_alert(sb):
    try:
        el = sb.find_element("div.alert", timeout=4)
        return (el.text or "").strip()
    except Exception:
        return ""


def _goto_server_detail(sb) -> bool:
    print("\n🖥️  正在进入服务器续期页...")
    time.sleep(3)

    alert_text = _read_alert(sb)
    if alert_text and "can't renew" in alert_text.lower():
        print(f"ℹ️  页面顶部提示: {alert_text}")
        send_tg_message("ℹ️", "未到续期时间", alert_text)
        return False

    selectors = [
        'a[href*="/servers/edit?id="]',
        'td a[href*="/servers/edit"]',
        'table a[href*="/servers/edit"]',
        "table td a",
    ]
    see_link = None
    for sel in selectors:
        try:
            see_link = sb.find_element(sel, timeout=8)
            break
        except Exception:
            continue

    if see_link is None:
        for a in sb.find_elements("a"):
            if (a.text or "").strip().lower() == "see":
                see_link = a
                break

    if see_link is None:
        print("❌ 未找到 'See' 链接")
        sb.save_screenshot("servers_page_fail.png")
        return False

    see_link.click()
    time.sleep(4)
    return True


def _open_renew_modal(sb) -> bool:
    print("\n🔄 查找 Renew 按钮...")
    try:
        renew_btn = sb.find_element('button[data-bs-target="#renew-modal"]', timeout=10)
    except Exception:
        try:
            renew_btn = sb.find_element("button.btn.btn-outline-primary", timeout=5)
        except Exception:
            print("  ❌ 未找到 Renew 按钮")
            return False

    renew_btn.click()
    time.sleep(2)
    try:
        sb.find_element("div.modal.show", timeout=5)
        return True
    except Exception:
        return False


def _submit_renew(sb):
    print("🖱️  点击模态框中的 Renew 按钮...")
    try:
        submit = sb.find_element("div.modal-footer button.btn.btn-primary", timeout=10)
        submit.click()
    except Exception:
        pass
    time.sleep(6)


def _check_renew_result(sb):
    alert_text = _read_alert(sb) or ""
    low = alert_text.lower()
    if "can't renew" in low or "unable" in low:
        send_tg_message("⏳", "未到续期时间", alert_text)
    elif any(kw in low for kw in ("renewed", "success", "extended")):
        send_tg_message("✅", "续期成功", alert_text)
    else:
        send_tg_message("ℹ️", "续期操作已执行", alert_text or "未检测到明确提示")


def renew_server(sb):
    if not _goto_server_detail(sb):
        return
    if not _open_renew_modal(sb):
        return
    _submit_renew(sb)
    _check_renew_result(sb)


def main():
    print("#" * 25)
    print("   katabump 自动登录续期")
    print("#" * 25)

    IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
    proxy_str = os.environ.get("PROXY_SERVER", "").strip() or "http://127.0.0.1:1081"
    sb_kwargs = {"uc": True, "headless": False}

    if IS_PROXY:
        print(f"🔗 挂载代理: {proxy_str}")
        sb_kwargs["proxy"] = proxy_str
    else:
        print("🌐 未使用代理，直连访问")

    with SB(**sb_kwargs) as sb:
        try:
            sb.open("https://api.ip.sb/ip")
            print(f"📍  当前出口IP: {sb.get_text('body')}")
        except Exception:
            pass

        if login(sb):
            renew_server(sb)
        else:
            print("\n❌ 登录失败，终止后续续期操作。")
            send_tg_message("❌", "登录失败", "未知")


if __name__ == "__main__":
    main()
