#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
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

BASE_URL   = "https://dashboard.katabump.com"
SERVER_URL = f"{BASE_URL}/servers/edit?id={SERVER_ID}"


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
    """解析 JSON 数组 / dict / Header 字符串 为 Selenium add_cookie 列表"""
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


def _get_page_state(sb):
    try:
        return sb.execute_script("""
            (function() {
                var body = document.body;
                var txt = body ? (body.innerText || body.textContent || '').trim() : '';
                return {
                    readyState: document.readyState,
                    title: document.title || '',
                    url: location.href || '',
                    bodyLen: txt.length
                };
            })()
        """) or {}
    except Exception:
        return {
            "readyState": "",
            "title": sb.get_title() or "",
            "url": sb.get_current_url() or "",
            "bodyLen": 0,
        }


def _wait_for_page_render(sb, timeout: int = 35):
    state = {}
    for i in range(timeout):
        state = _get_page_state(sb)
        url = (state.get("url") or "").lower()
        title = (state.get("title") or "").lower()
        body_len = int(state.get("bodyLen") or 0)
        ready = state.get("readyState") or ""

        if "/auth/login" in url and body_len > 20:
            return state
        if ready == "complete" and body_len > 80 and "just a moment" not in title:
            return state

        if i in (10, 22):
            print(f"⏳ 页面仍在渲染 (第 {i + 1}s, ready={ready}, bodyLen={body_len})，尝试刷新...")
            try:
                sb.driver.refresh()
            except Exception:
                pass
        time.sleep(1)
    return state


def _is_logged_in(sb) -> bool:
    cur_url = (sb.get_current_url() or "").split("?")[0].lower()
    if "/auth/login" in cur_url:
        return False
    return cur_url.startswith(f"{BASE_URL}/dashboard") or cur_url.startswith(f"{BASE_URL}/servers")


def login_with_cookies(sb) -> bool:
    cookies = _load_cookies_source()
    if not cookies:
        print("ℹ️ 未提供可用 Cookie")
        return False

    print(f"🍪 准备注入 {len(cookies)} 条 Cookie...")
    sb.uc_open_with_reconnect(BASE_URL + "/auth/login", reconnect_time=6)
    time.sleep(3)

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

    print(f"✅ 成功注入 {added}/{len(cookies)} 条 Cookie，直达服务器详情页...")
    sb.uc_open_with_reconnect(SERVER_URL, reconnect_time=6)
    state = _wait_for_page_render(sb, timeout=35)

    cur_url = (state.get("url") or sb.get_current_url() or "").lower()
    if "/auth/login" in cur_url:
        print(f"⚠️ Cookie 失效，被重定向回登录页 (URL: {cur_url})")
        return False

    if _is_logged_in(sb):
        print(
            f"✅ Cookie 登录成功！(URL: {state.get('url')}, Title: {state.get('title')}, "
            f"ready={state.get('readyState')}, bodyLen={state.get('bodyLen')})"
        )
        _save_cookies_file(sb)
        return True

    print(f"⚠️ Cookie 未能进入目标页 (URL: {cur_url}, Title: {state.get('title')})")
    return False


# ===== 回退用：账号密码登录（仅当 Cookie 失效且配置了账密时触发） =====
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
    sb.uc_open_with_reconnect(BASE_URL + "/auth/login", reconnect_time=8)
    time.sleep(5)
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
        if _is_logged_in(sb):
            _save_cookies_file(sb)
            sb.uc_open_with_reconnect(SERVER_URL, reconnect_time=6)
            _wait_for_page_render(sb, timeout=25)
            return True
    return False


def login(sb) -> bool:
    if login_with_cookies(sb):
        return True
    if EMAIL and PASSWORD:
        print("🔄 Cookie 失效，尝试账密登录回退...")
        return login_fallback_password(sb)
    return False


# ===== 自动续期流程（直达详情页，兼容中英文与空壳重试） =====
def _read_alert(sb):
    try:
        el = sb.find_element("div.alert", timeout=3)
        return (el.text or "").strip()
    except Exception:
        return ""


def _ensure_on_server_detail(sb) -> bool:
    cur_url = (sb.get_current_url() or "").lower()
    if f"id={SERVER_ID}".lower() not in cur_url:
        print(f"🖥️  跳转至服务器详情页: {SERVER_URL}")
        sb.uc_open_with_reconnect(SERVER_URL, reconnect_time=6)
        _wait_for_page_render(sb, timeout=30)

    alert_text = _read_alert(sb)
    if alert_text and any(k in alert_text.lower() for k in ("can't renew", "unable", "无法续期", "未到")):
        print(f"ℹ️  页面提示: {alert_text}")
        send_tg_message("⏳", "未到续期时间", alert_text)
        return False
    return True


def _find_and_click_renew_js(sb, click: bool = False):
    return sb.execute_script("""
        (function(doClick) {
            function collectNodes(root, out) {
                var nodes = root.querySelectorAll('button, a, [role="button"], input[type="submit"]');
                for (var i = 0; i < nodes.length; i++) out.push(nodes[i]);
                var all = root.querySelectorAll('*');
                for (var j = 0; j < all.length; j++) {
                    if (all[j].shadowRoot) collectNodes(all[j].shadowRoot, out);
                }
            }
            var els = [];
            collectNodes(document, els);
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
                    if (doClick) {
                        el.click();
                    }
                    return { found: true, tag: el.tagName, text: txt, total: els.length, texts: texts.slice(0, 20) };
                }
            }
            var bodyTxt = (document.body && (document.body.innerText || document.body.textContent) || '').trim();
            return {
                found: false,
                total: els.length,
                bodyLen: bodyTxt.length,
                readyState: document.readyState,
                texts: texts.slice(0, 20)
            };
        })(arguments[0]);
    """, click)


def _open_renew_modal(sb) -> bool:
    print("\n🔄 查找 Renew / 续期 按钮...")

    btn_info = None
    for attempt in range(25):
        try:
            btn_info = _find_and_click_renew_js(sb, click=False)
        except Exception as e:
            print(f"  ⚠️ JS 查找异常: {e}")
            btn_info = None

        if btn_info and btn_info.get("found"):
            print(f"  ✅ 找到按钮: <{btn_info.get('tag')}> '{btn_info.get('text')}'")
            break

        if attempt in (8, 18):
            print(f"  ⏳ 未渲染出按钮 (第 {attempt + 1}s, state={btn_info})，尝试重新打开详情页...")
            try:
                sb.driver.get(SERVER_URL)
            except Exception:
                pass
        time.sleep(1)

    if not btn_info or not btn_info.get("found"):
        msg = (
            f"未找到 Renew / 续期 按钮 (URL: {sb.get_current_url()}, "
            f"ready={btn_info.get('readyState') if btn_info else ''}, "
            f"bodyLen={btn_info.get('bodyLen') if btn_info else 0}, "
            f"候选文本: {btn_info.get('texts', []) if btn_info else []})"
        )
        print(f"  ❌ {msg}")
        send_tg_message("❌", "续期失败", msg)
        return False

    time.sleep(0.6)
    try:
        _find_and_click_renew_js(sb, click=True)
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
        clicked = sb.execute_script("""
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
        if not clicked:
            print("⚠️ 未找到模态框内的确认按钮")
    time.sleep(8)


def _check_renew_result(sb):
    print("\n📋 检查续期结果...")
    alert_text = _read_alert(sb)
    if not alert_text:
        time.sleep(3)
        alert_text = _read_alert(sb)

    if alert_text:
        print(f"📩 页面提示: {alert_text}")
        low = alert_text.lower()
        if any(kw in low for kw in ("can't renew", "unable", "无法续期", "未到")):
            send_tg_message("⏳", "未到续期时间", alert_text)
        elif any(kw in low for kw in ("renewed", "success", "extended", "成功", "已续期")):
            send_tg_message("✅", "续期成功", alert_text)
        else:
            send_tg_message("ℹ️", "续期操作已执行", alert_text)
    else:
        print("ℹ️ 未检测到明确的提示框，可能续期操作未生效")
        send_tg_message("ℹ️", "续期操作已执行", "未检测到明确提示")


def renew_server(sb):
    print("\n" + "#" * 25)
    print("  开始自动续期流程")
    print("#" * 25)

    if not _ensure_on_server_detail(sb):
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
            print("\n❌ 登录失败，终止后续续期操作。")
            send_tg_message("❌", "登录失败", "Cookie 无效或未配置")


if __name__ == "__main__":
    main()
