# ===== 自动续期流程（兼容中英文界面） =====
def _read_alert(sb):
    try:
        el = sb.find_element("div.alert", timeout=4)
        return (el.text or "").strip()
    except Exception:
        return ""


def _goto_server_detail(sb) -> bool:
    print("\n🖥️  正在进入服务器续期页...")
    time.sleep(4)

    alert_text = _read_alert(sb)
    if alert_text and any(k in alert_text.lower() for k in ("can't renew", "无法续期", "未到")):
        print(f"ℹ️  页面顶部提示: {alert_text}")
        send_tg_message("ℹ️", "未到续期时间", alert_text)
        return False

    # 1) 优先按链接 href 匹配
    selectors = [
        'a[href*="/servers/edit?id="]',
        'td a[href*="/servers/edit"]',
        'table a[href*="/servers/edit"]',
        'table a[href*="/servers/"]',
        "table td a",
    ]
    see_link = None
    for sel in selectors:
        try:
            see_link = sb.find_element(sel, timeout=5)
            print(f"✅ 通过选择器找到链接: {sel}")
            break
        except Exception:
            continue

    # 2) 按文本匹配（兼容中文“查看” / 英文“see”）
    if see_link is None:
        for a in sb.find_elements("a"):
            txt = (a.text or "").strip().lower()
            if txt in ("see", "view", "查看", "管理"):
                see_link = a
                print(f"✅ 通过文本 '{txt}' 找到链接")
                break

    if see_link is None:
        print("❌ 未找到 'See' / '查看' 链接")
        return False

    see_link.click()
    time.sleep(4)
    print(f"📄 当前页面: {sb.get_current_url()}")
    return True


def _open_renew_modal(sb) -> bool:
    print("\n🔄 查找 Renew / 续期 按钮...")
    renew_btn = None

    # 1) 优先按 bootstrap 属性 / class 查找
    for sel in ('button[data-bs-target="#renew-modal"]', "button.btn.btn-outline-primary"):
        try:
            renew_btn = sb.find_element(sel, timeout=6)
            break
        except Exception:
            continue

    # 2) 按文本匹配（兼容中文“续期” / 英文“renew”）
    if renew_btn is None:
        for el in sb.find_elements("button, a"):
            txt = (el.text or "").strip().lower()
            if txt in ("renew", "续期"):
                renew_btn = el
                break

    if renew_btn is None:
        print("  ❌ 未找到 Renew / 续期 按钮")
        return False

    sb.execute_script("arguments[0].scrollIntoView({behavior:'smooth', block:'center'});", renew_btn)
    time.sleep(0.8)
    renew_btn.click()
    time.sleep(3)

    try:
        sb.find_element("div.modal.show", timeout=5)
        print("✅ 续期模态框已弹出")
        return True
    except Exception:
        print("⚠️ 未检测到模态框弹出（可能已直接提交或页面结构不同）")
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
