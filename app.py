#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import json
import time
import subprocess
import requests
from seleniumbase import SB

# 从环境变量获取 Cookie / 账号密码 / TG 配置
COOKIES_RAW  = (os.environ.get("KATABUMP_COOKIES") or "").strip()          # JSON 数组 / 对象 / "k=v; k2=v2"
COOKIE_FILE  = (os.environ.get("KATABUMP_COOKIE_FILE") or "").strip()       # 可选：Cookie 文件路径
SERVER_ID    = (os.environ.get("KATABUMP_SERVER_ID") or "406308").strip() # 服务器 ID
EMAIL        = os.environ.get("KATABUMP_EMAIL") or ""                      # 回退/脱敏用
PASSWORD     = os.environ.get("KATABUMP_PASSWORD") or ""                   # 回退用
TG_CHAT_ID   = os.environ.get("TG_CHAT_ID") or ""                          # tg 通知 chat id(可选)
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN") or ""                        # tg 通知 bot token(可选)

BASE_URL      = "https://dashboard.katabump.com"
DASHBOARD_URL = f"{BASE_URL}/dashboard"
SERVER_URL    = f"{BASE_URL}/servers/edit?id={SERVER_ID}"


def send_tg_message(status_icon, status_text, time_left=""):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG_BOT_TOKEN 或 TG_CHAT_ID，跳过 Telegram 推送。")
        return

    local_time = time.gmtime(time.time() + 8 * 3600)
    current_time_str = time.strftime("%Y-%m-%d %H:%M:%S", local_time)

    if "@" in EMAIL:
        name, domain = EMAIL.split("@", 1)
        masked_email = f"{name[:2]}****{name[-2:]}@{domain}" if len(name) > 4 else f"{name}@{domain}"
    elif EMAIL:
        masked_email = EMAIL[:2] + "****"
    else:
        masked_email = "cookie_user"

    text = (
        f"🇫🇷 katabump 续期通知\n\n"
        f"{status_icon} {status_text}\n"
        f"👤 续期账户: {masked_email}\n"
        f"🖥️ 服务器ID: {SERVER_ID}\n"
        f"⏱️ 续期时间: {current_time_str}"
    )
    if time_left and time_left != "未知":
        text += f"\n📝 详情: {time_left}"

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": TG_CHAT_ID, "text": text}, timeout=10)
        if r.status_code == 200:
            print("📩 Telegram 通知发送成功！")
        else:
            print(f"⚠️ Telegram 通知发送失败: {r.text}")
    except Exception as e:
        print(f"⚠️ Telegram 通知发送异常: {e}")


def _normalize_same_site(val):
    if not val:
        return None
    s = str(val).strip().lower()
    if s in ("lax", "strict", "none"):
        return s.capitalize()
    if s in ("no_restriction", "unspecified"):
        return "None"
    return None


def _parse_cookies(raw: str):
    if not raw:
        return []
    raw = raw.strip()
    items = []

    if raw.startswith("[") or raw.startswith("{"):
        data = json.loads(raw)
        if isinstance(data, dict):
            if isinstance(data.get("cookies"), list):
                data = data["cookies"]
            else:
                data = [{"name": k, "value": v} for k, v in data.items()]
        for c in data:
            if not isinstance(c, dict) or not c.get("name"):
                continue
            item = {
                "name": str(c["name"]),
                "value": str(c.get("value", "")),
                "path": c.get("path") or "/",
            }
            domain = c.get("domain")
            if domain:
                item["domain"] = str(domain)
            if isinstance(c.get("secure"), bool):
                item["secure"] = c["secure"]
            if isinstance(c.get("httpOnly"), bool):
                item["httpOnly"] = c["httpOnly"]
            ss = _normalize_same_site(c.get("sameSite"))
            if ss:
                item["sameSite"] = ss
            expiry = c.get("expirationDate") or c.get("expiry")
            if expiry is not None:
                try:
                    item["expiry"] = int(float(expiry))
                except Exception:
                    pass
            items.append(item)
    else:
        for part in raw.split(";"):
            part = part.strip()
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            k = k.strip()
            if k:
                items.append({"name": k, "value": v.strip(), "path": "/"})
    return items


def _load_cookies_source():
    if COOKIES_RAW:
        try:
            cookies = _parse_cookies(COOKIES_RAW)
            if cookies:
                return cookies
        except Exception as e:
            print(f"⚠️ 解析 KATABUMP_COOKIES 失败: {e}")

    if COOKIE_FILE and os.path.exists(COOKIE_FILE):
        try:
            with open(COOKIE_FILE, "r", encoding="utf-8") as f:
                cookies = _parse_cookies(f.read())
            if cookies:
                return cookies
        except Exception as e:
            print(f"⚠️ 读取 KATABUMP_COOKIE_FILE 失败: {e}")
    return []


def _save_cookies_file(sb):
    if not COOKIE_FILE:
        return
    try:
        cookies = sb.driver.get_cookies()
        parent = os.path.dirname(os.path.abspath(COOKIE_FILE))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(COOKIE_FILE, "w", encoding="utf-8") as f:
            json.dump(cookies, f, ensure_ascii=False, indent=2)
        print(f"💾 已更新 Cookie 文件: {COOKIE_FILE}")
    except Exception as e:
        print(f"⚠️ 保存 Cookie 文件失败: {e}")


def _safe_open(sb, url: str, wait_sec: int = 8) -> bool:
    for attempt in range(3):
        try:
            sb.uc_open_with_reconnect(url, reconnect_time=6)
            time.sleep(wait_sec)
            return True
        except Exception as e:
            msg = str(e)
            print(f"⚠️ 打开页面异常 (第 {attempt + 1}/3 次, {url}): {msg[:180]}")
            time.sleep(3)
            if "Connection refused" in msg or "Max retries exceeded" in msg:
                try:
                    sb.reconnect(timeout=5)
                except Exception:
                    pass
    return False


def _inspect_page(sb):
    info = {"url": "", "title": "", "ready": "", "bodyLen": 0, "srcLen": 0}
    try:
        info["url"] = sb.get_current_url() or ""
    except Exception:
        pass
    try:
        info["title"] = sb.get_title() or ""
    except Exception:
        pass
    try:
        src = sb.driver.page_source or ""
        info["srcLen"] = len(src)
    except Exception:
        src = ""
    try:
        res = sb.execute_script("""
            (function() {
                var b = document.body;
                var t = b ? (b.innerText || b.textContent || '').trim() : '';
                return { ready: document.readyState || '', bodyLen: t.length };
            })()
        """)
        if isinstance(res, dict):
            info["ready"] = res.get("ready", "")
            info["bodyLen"] = int(res.get("bodyLen") or 0)
    except Exception:
        pass
    if info["bodyLen"] == 0 and src:
        plain = re.sub(r"<[^>]+>", " ", src)
        plain = re.sub(r"\s+", " ", plain).strip()
        if len(plain) > 200:
            info["bodyLen"] = len(plain)
    return info


def _is_logged_in_and_loaded(info: dict) -> bool:
    url = (info.get("url") or "").split("?")[0].lower()
    if not url or "/auth/login" in url:
        return False
    if not (url.startswith(DASHBOARD_URL.lower()) or url.startswith(f"{BASE_URL.lower()}/servers")):
        return False
    return (info.get("bodyLen", 0) > 0) or (info.get("srcLen", 0) > 500)


def login_with_cookies(sb) -> bool:
    cookies = _load_cookies_source()
    if not cookies:
        print("ℹ️ 未提供可用 Cookie")
        return False

    print(f"🍪 准备注入 {len(cookies)} 条 Cookie...")
    if not _safe_open(sb, BASE_URL + "/auth/login", wait_sec=4):
        return False

    added = 0
    for c in cookies:
        payload = dict(c)
        try:
            sb.driver.add_cookie(payload)
            added += 1
            continue
        except Exception:
            pass
        for k in ("domain", "sameSite", "expiry"):
            payload.pop(k, None)
        try:
            sb.driver.add_cookie(payload)
            added += 1
        except Exception:
            pass

    print(f"✅ 成功注入 {added}/{len(cookies)} 条 Cookie，先访问 Dashboard 建立会话...")
    _safe_open(sb, DASHBOARD_URL, wait_sec=6)
    info = _inspect_page(sb)
    print(f"📄 Dashboard 状态: {info}")

    if "/auth/login" in (info.get("url") or "").lower():
        print("⚠️ Cookie 失效，被重定向回登录页")
        return False

    print(f"➡️ 跳转服务器详情页: {SERVER_URL}")
    _safe_open(sb, SERVER_URL, wait_sec=6)
    info = _inspect_page(sb)
    print(f"📄 详情页状态: {info}")

    if _is_logged_in_and_loaded(info):
        _save_cookies_file(sb)
        return True

    print("❌ 详情页未加载出有效内容")
    return False


# ===== 回退用：账号密码登录 =====
_EXISTS_JS = """
(function(){
    return document.querySelector('input[name="cf-turnstile-response"]') !== null;
})()
"""
_SOLVED_JS = """
(function(){
    var i = document.querySelector('input[name="cf-turnstile-response"]');
    return !!(i && i.value && i.value.length > 20);
})()
"""


def js_fill_input(sb, selector: str, text: str):
    safe_text = text.replace("\\", "\\\\").replace('"', '\\"')
    sb.execute_script(f"""
    (function(){{
        var el = document.querySelector('{selector}');
        if (!el) return;
        var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
        if (setter) setter.call(el, "{safe_text}");
        else el.value = "{safe_text}";
        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
    }})()
    """)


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
                time.sleep(0.2)
                return
        except Exception:
            pass


def handle_turnstile(sb) -> bool:
    time.sleep(2)
    if sb.execute_script(_SOLVED_JS):
        return True
    _activate_window()
    for _ in range(4):
        try:
            sb.uc_gui_click_captcha()
        except Exception:
            pass
        for _ in range(12):
            time.sleep(0.5)
            if sb.execute_script(_SOLVED_JS):
                return True
    return False


def login_fallback_password(sb) -> bool:
    if not EMAIL or not PASSWORD:
        return False
    print(f"🌐 回退账密登录: {BASE_URL}/auth/login")
    if not _safe_open(sb, BASE_URL + "/auth/login", wait_sec=6):
        return False
    try:
        sb.wait_for_element('input[type="email"]', timeout=15)
    except Exception:
        return False

    js_fill_input(sb, 'input[type="email"]', EMAIL)
    time.sleep(1)
    js_fill_input(sb, 'input[type="password"]', PASSWORD)
    time.sleep(2)

    if sb.execute_script(_EXISTS_JS) and not handle_turnstile(sb):
        return False

    try:
        sb.press_keys('input[type="password"]', "\n")
    except Exception:
        pass

    for _ in range(12):
        time.sleep(1)
        info = _inspect_page(sb)
        if _is_logged_in_and_loaded(info):
            _save_cookies_file(sb)
            _safe_open(sb, SERVER_URL, wait_sec=6)
            return True
    return False


def login(sb) -> bool:
    if login_with_cookies(sb):
        return True
    if EMAIL and PASSWORD:
        print("🔄 Cookie 失效或页面异常，尝试账密登录回退...")
        return login_fallback_password(sb)
    return False


# ===== 自动续期流程 =====
def _read_alert(sb):
    try:
        el = sb.find_element("div.alert", timeout=3)
        return (el.text or "").strip()
    except Exception:
        return ""


def _open_renew_modal(sb) -> bool:
    print("\n🔄 查找 Renew / 续期 按钮...")
    btn_info = None
    for _ in range(12):
        try:
            btn_info = sb.execute_script("""
                (function() {
                    var els = Array.from(document.querySelectorAll('button, a, [role="button"], input[type="submit"]'));
                    var texts = [];
                    for (var i = 0; i < els.length; i++) {
                        var el = els[i];
                        var target = (el.getAttribute('data-bs-target') || '').toLowerCase();
                        var cls = (el.className || '').toLowerCase();
                        var txt = (el.value || el.innerText || el.textContent || '').trim().toLowerCase();
                        if (txt) texts.push(txt);
                        if (
                            target.indexOf('renew') !== -1 ||
                            txt === 'renew' ||
                            txt === '续期' ||
                            txt.indexOf('renew') !== -1 ||
                            txt.indexOf('续期') !== -1 ||
                            cls.indexOf('btn-outline-primary') !== -1
                        ) {
                            el.scrollIntoView({behavior: 'instant', block: 'center'});
                            return { found: true, tag: el.tagName, text: txt, texts: texts.slice(0, 20) };
                        }
                    }
                    return { found: false, texts: texts.slice(0, 20) };
                })()
            """)
        except Exception as e:
            print(f"  ⚠️ JS 查找异常: {e}")
            btn_info = None

        if btn_info and btn_info.get("found"):
            print(f"  ✅ 找到按钮: <{btn_info.get('tag')}> '{btn_info.get('text')}'")
            break
        time.sleep(1)

    if not btn_info or not btn_info.get("found"):
        info = _inspect_page(sb)
        msg = f"未找到 Renew / 续期 按钮 (state={info}, 候选={btn_info.get('texts', []) if btn_info else []})"
        print(f"  ❌ {msg}")
        send_tg_message("❌", "续期失败", msg)
        return False

    time.sleep(0.6)
    try:
        sb.execute_script("""
            (function() {
                var els = Array.from(document.querySelectorAll('button, a, [role="button"], input[type="submit"]'));
                for (var i = 0; i < els.length; i++) {
                    var el = els[i];
                    var target = (el.getAttribute('data-bs-target') || '').toLowerCase();
                    var cls = (el.className || '').toLowerCase();
                    var txt = (el.value || el.innerText || el.textContent || '').trim().toLowerCase();
                    if (
                        target.indexOf('renew') !== -1 ||
                        txt === 'renew' ||
                        txt === '续期' ||
                        txt.indexOf('renew') !== -1 ||
                        txt.indexOf('续期') !== -1 ||
                        cls.indexOf('btn-outline-primary') !== -1
                    ) {
                        el.click();
                        return true;
                    }
                }
                return false;
            })()
        """)
    except Exception as e:
        print(f"  ⚠️ 点击按钮异常: {e}")

    print("🖱️ 已点击 Renew / 续期 按钮，等待确认框...")
    time.sleep(3)

    try:
        sb.find_element("div.modal.show", timeout=6)
        print("✅ 续期模态框已弹出")
        return True
    except Exception:
        alert_text = _read_alert(sb)
        if alert_text:
            print(f"📩 页面提示: {alert_text}")
            send_tg_message("ℹ️", "续期操作已触发", alert_text)
        else:
            msg = "点击 Renew 后未检测到模态框弹出"
            print(f"⚠️ {msg}")
            send_tg_message("⚠️", "续期结果待确认", msg)
        return False


def _submit_renew(sb):
    print("🖱️  点击模态框中的确认续期按钮...")
    try:
        submit = sb.find_element("div.modal.show div.modal-footer button.btn.btn-primary", timeout=8)
        submit.click()
    except Exception:
        sb.execute_script("""
            (function(){
                var modal = document.querySelector('div.modal.show') || document;
                var btns = modal.querySelectorAll('button');
                for (var i = 0; i < btns.length; i++) {
                    var t = (btns[i].textContent || '').trim().toLowerCase();
                    if (/renew|续期|confirm|确认/.test(t)) {
                        btns[i].click();
                        return true;
                    }
                }
                return false;
            })()
        """)
    time.sleep(8)


def _check_renew_result(sb):
    print("\n📋 检查续期结果...")
    alert_text = _read_alert(sb) or ""
    low = alert_text.lower()
    if any(kw in low for kw in ("can't renew", "unable", "无法续期", "未到")):
        send_tg_message("⏳", "未到续期时间", alert_text)
    elif any(kw in low for kw in ("renewed", "success", "extended", "成功", "已续期")):
        send_tg_message("✅", "续期成功", alert_text)
    else:
        send_tg_message("ℹ️", "续期操作已执行", alert_text or "未检测到明确提示")


def renew_server(sb):
    print("\n" + "#" * 25)
    print("  开始自动续期流程")
    print("#" * 25)

    alert_text = _read_alert(sb)
    if alert_text and any(k in alert_text.lower() for k in ("can't renew", "unable", "无法续期", "未到")):
        print(f"ℹ️  页面提示: {alert_text}")
        send_tg_message("⏳", "未到续期时间", alert_text)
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

    print("🚀 启动浏览器...")
    with SB(**sb_kwargs) as sb:
        try:
            sb.open("https://api.ip.sb/ip")
            print(f"📍  当前出口IP: {sb.get_text('body')}")
        except Exception:
            pass

        if login(sb):
            renew_server(sb)
        else:
            print("\n❌ 登录或页面加载失败，终止后续续期操作。")
            send_tg_message("❌", "登录失败", "Cookie 无效或驱动连接中断")


if __name__ == "__main__":
    main()
