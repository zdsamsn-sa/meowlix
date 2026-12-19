#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meowlix FreeGP 自动登录 / 开机 / 续期扫描
面板: https://freegp.meowlix.cc
"""

from __future__ import annotations

import os
import time
import socket
import subprocess

import requests
from seleniumbase import SB

# ---------- 配置 ----------
EMAIL = os.environ.get("EMAIL", "").strip()
PASSWORD = os.environ.get("PASSWORD", "").strip()
SERVER_ID = os.environ.get("SERVER_ID", "1161ba23").strip()
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()

BASE_URL = "https://freegp.meowlix.cc"
SERVER_URL = f"{BASE_URL}/server/{SERVER_ID}/overview"
LOGIN_URL = f"{BASE_URL}/auth/login"

IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
PROXY_SERVER = os.environ.get("PROXY_SERVER", "http://127.0.0.1:1081").strip()

# ---------- JS ----------
_EXPAND_JS = """
(function() {
    document.querySelectorAll('iframe').forEach(function(f){
        var s = (f.src || '');
        if (s.indexOf('challenges.cloudflare.com') !== -1 || s.indexOf('turnstile') !== -1 || !s) {
            f.style.cssText += ';width:300px!important;height:70px!important;min-width:300px!important;min-height:65px!important;visibility:visible!important;opacity:1!important;pointer-events:auto!important;z-index:2147483647!important;';
            var p = f.parentElement;
            for (var i = 0; i < 12 && p; i++) {
                try { p.style.overflow = 'visible'; p.style.zIndex = '2147483646'; } catch(e) {}
                p = p.parentElement;
            }
        }
    });
    document.querySelectorAll('.cf-turnstile, [data-sitekey]').forEach(function(el){
        el.style.visibility = 'visible';
        el.style.opacity = '1';
        el.style.pointerEvents = 'auto';
    });
    return 'done';
})()
"""

_EXISTS_JS = """
(function(){
    if (document.querySelector('input[name="cf-turnstile-response"]')) return true;
    if (document.querySelector('.cf-turnstile, [data-sitekey]')) return true;
    var ifr = document.querySelectorAll('iframe');
    for (var i = 0; i < ifr.length; i++) {
        var s = ifr[i].src || '';
        if (s.indexOf('challenges.cloudflare.com') !== -1 || s.indexOf('turnstile') !== -1) return true;
    }
    var body = (document.body && document.body.innerText) || '';
    if (body.indexOf('Verify you are human') !== -1) return true;
    if (body.indexOf('Success!') !== -1) return true;
    return false;
})()
"""

_SOLVED_JS = """
(function(){
    var i = document.querySelector('input[name="cf-turnstile-response"]');
    if (i && i.value && String(i.value).length > 20) return true;
    var body = (document.body && document.body.innerText) || '';
    if (body.indexOf('Success!') !== -1) return true;
    var nodes = document.querySelectorAll('div, span, label, p');
    for (var n = 0; n < nodes.length; n++) {
        var t = (nodes[n].innerText || nodes[n].textContent || '').trim();
        if (t === 'Success!' || t === 'Success') return true;
    }
    if (document.querySelector('[data-state="success"]')) return true;
    return false;
})()
"""

# 用 Sign in / 密码框推算 Turnstile 复选框坐标（主文档可访问）
_REL_CLICK_JS = """
(function(){
    function rect(el){
        var r = el.getBoundingClientRect();
        return {x:r.left, y:r.top, w:r.width, h:r.height, cx:r.left+r.width/2, cy:r.top+r.height/2};
    }
    var points = [];
    var buttons = Array.from(document.querySelectorAll('button'));
    var signBtn = buttons.find(function(b){
        var t = (b.innerText || b.textContent || '').trim().toLowerCase();
        return t === 'sign in' || t === 'login' || t === 'log in';
    });
    var pwd = document.querySelector('input[type="password"]');
    var email = document.querySelector('input[type="email"], input[type="text"]');

    // iframe（即使跨域也能拿外壳坐标）
    document.querySelectorAll('iframe').forEach(function(f){
        var r = f.getBoundingClientRect();
        if (r.width > 20 && r.height > 20) {
            points.push({x: Math.round(r.left + 22), y: Math.round(r.top + r.height/2), tag: 'iframe-left'});
            points.push({x: Math.round(r.left + 30), y: Math.round(r.top + r.height/2), tag: 'iframe-left2'});
            points.push({x: Math.round(r.left + r.width*0.15), y: Math.round(r.top + r.height*0.5), tag: 'iframe-15'});
        }
    });
    document.querySelectorAll('.cf-turnstile, [data-sitekey]').forEach(function(el){
        var r = el.getBoundingClientRect();
        if (r.width > 10) {
            points.push({x: Math.round(r.left + 22), y: Math.round(r.top + r.height/2), tag: 'widget'});
        }
    });

    // Sign in 上方 ≈ Turnstile 区域（复选框在左侧）
    if (signBtn) {
        var br = rect(signBtn);
        var left = br.x + 18;
        // 按钮上方 40~110px
        [55, 70, 85, 100, 45, 120].forEach(function(dy){
            points.push({x: Math.round(left), y: Math.round(br.y - dy), tag: 'above-signin-'+dy});
            points.push({x: Math.round(left + 10), y: Math.round(br.y - dy), tag: 'above-signin2-'+dy});
        });
    }
    // 密码框下方
    if (pwd) {
        var pr = rect(pwd);
        [40, 55, 70, 85].forEach(function(dy){
            points.push({x: Math.round(pr.x + 20), y: Math.round(pr.y + pr.h + dy), tag: 'below-pwd-'+dy});
        });
    }
    // 邮箱/密码左缘对齐
    if (email) {
        var er = rect(email);
        if (signBtn) {
            var midY = (er.y + er.h + rect(signBtn).y) / 2;
            points.push({x: Math.round(er.x + 20), y: Math.round(midY), tag: 'mid-form'});
            points.push({x: Math.round(er.x + 28), y: Math.round(midY), tag: 'mid-form2'});
        }
    }
    return points;
})()
"""

_FILL_JS = """
return (function(email, password) {
    const all = Array.from(document.querySelectorAll('input'));
    const visible = all.filter(el => {
        const t = (el.type || 'text').toLowerCase();
        if (['hidden','submit','button','checkbox','radio','file'].includes(t)) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    });
    function setVal(el, val) {
        const setter = Object.getOwnPropertyDescriptor(
            window.HTMLInputElement.prototype, 'value'
        ).set;
        el.focus();
        if (setter) setter.call(el, val);
        else el.value = val;
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        el.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }));
        el.dispatchEvent(new Event('blur', { bubbles: true }));
    }
    let emailEl = null, pwdEl = null;
    for (const el of visible) {
        const t = (el.type || '').toLowerCase();
        const ph = (el.placeholder || '').toLowerCase();
        const n = (el.name || '').toLowerCase();
        if (t === 'password') { pwdEl = el; continue; }
        if (t === 'email' || ph.includes('email') || ph.includes('user') ||
            n.includes('email') || n.includes('user')) emailEl = el;
    }
    if (!emailEl) {
        for (const el of visible) {
            const t = (el.type || 'text').toLowerCase();
            if (t === 'text' || t === 'email' || t === '') { emailEl = el; break; }
        }
    }
    if (!emailEl || !pwdEl) return { ok: false, email: !!emailEl, password: !!pwdEl, visible: visible.length };
    setVal(emailEl, email);
    setVal(pwdEl, password);
    return { ok: true, filledEmail: String(emailEl.value || ''), filledPwdLen: (password || '').length };
})(arguments[0], arguments[1]);
"""


def send_tg(icon: str, title: str, detail: str = "") -> None:
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG，跳过推送")
        return
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 8 * 3600))
    masked = EMAIL
    if "@" in EMAIL:
        n, d = EMAIL.split("@", 1)
        masked = f"{n[:2]}****{n[-2:]}@{d}" if len(n) > 4 else EMAIL
    text = (
        f"🚀 Meowlix FreeGP 通知\n\n{icon} {title}\n"
        f"👤 账户: {masked}\n🖥️ 服务器: {SERVER_ID}\n⏱️ 时间: {ts}\n{detail}"
    )
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage",
            json={"chat_id": TG_CHAT_ID, "text": text},
            timeout=15,
        )
        print("📩 TG 成功" if r.status_code == 200 else f"⚠️ TG 失败: {r.text[:200]}")
    except Exception as e:
        print(f"⚠️ TG 异常: {e}")


def send_tg_photo(path: str, caption: str = "") -> None:
    if not TG_BOT_TOKEN or not TG_CHAT_ID or not path or not os.path.isfile(path):
        return
    try:
        with open(path, "rb") as f:
            r = requests.post(
                f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto",
                data={"chat_id": TG_CHAT_ID, "caption": (caption or path)[:1000]},
                files={"photo": f},
                timeout=60,
            )
        print(f"📸 截图已推送: {path}" if r.status_code == 200 else f"⚠️ 截图失败: {r.text[:120]}")
    except Exception as e:
        print(f"⚠️ 截图推送异常: {e}")


def shot(sb, name: str, caption: str = "", push: bool = True) -> str:
    try:
        sb.save_screenshot(name)
        print(f"📷 截图: {name}")
        if push:
            send_tg_photo(name, caption or name)
        return name
    except Exception as e:
        print(f"⚠️ 截图失败 {name}: {e}")
        return ""


def _xdotool_click(x: int, y: int) -> None:
    try:
        subprocess.run(
            ["xdotool", "mousemove", "--sync", str(int(x)), str(int(y))],
            timeout=3, stderr=subprocess.DEVNULL,
        )
        time.sleep(0.08)
        subprocess.run(["xdotool", "click", "1"], timeout=2, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"  xdotool 异常: {e}")


def _cdp_click(sb, x: int, y: int) -> None:
    try:
        x, y = int(x), int(y)
        sb.driver.execute_cdp_cmd(
            "Input.dispatchMouseEvent",
            {"type": "mouseMoved", "x": x, "y": y, "button": "none", "buttons": 0},
        )
        time.sleep(0.05)
        sb.driver.execute_cdp_cmd(
            "Input.dispatchMouseEvent",
            {"type": "mousePressed", "x": x, "y": y, "button": "left", "buttons": 1, "clickCount": 1},
        )
        time.sleep(0.05)
        sb.driver.execute_cdp_cmd(
            "Input.dispatchMouseEvent",
            {"type": "mouseReleased", "x": x, "y": y, "button": "left", "buttons": 0, "clickCount": 1},
        )
    except Exception as e:
        print(f"  CDP 点击异常: {e}")


def fill_login_form(sb, email: str, password: str) -> bool:
    if not email or not password:
        print(f"❌ 环境变量为空 EMAIL={bool(email)} PASSWORD={bool(password)}")
        return False
    try:
        result = sb.execute_script(_FILL_JS, email, password)
        print(f"📝 JS 填写: {result}")
        if result and result.get("ok"):
            fe = str(result.get("filledEmail") or "")
            if fe and fe not in ("undefined", "null"):
                return True
    except Exception as e:
        print(f"⚠️ JS 填表: {e}")

    for sel in [
        'input[placeholder*="email" i]',
        'input[placeholder*="Username" i]',
        'input[type="email"]',
        'input[type="text"]',
        'input[name="username"]',
        'input[name="email"]',
    ]:
        try:
            if sb.is_element_present(sel):
                sb.click(sel)
                time.sleep(0.2)
                try:
                    sb.clear(sel)
                except Exception:
                    pass
                sb.type(sel, email)
                print(f"✅ type 邮箱: {sel}")
                break
        except Exception:
            continue
    try:
        if sb.is_element_present("input[type='password']"):
            sb.click("input[type='password']")
            time.sleep(0.2)
            try:
                sb.clear("input[type='password']")
            except Exception:
                pass
            sb.type("input[type='password']", password)
            print("✅ type 密码")
            return True
    except Exception as e:
        print(f"⚠️ 填密码: {e}")
    return False


def _is_solved(sb) -> bool:
    try:
        return bool(sb.execute_script(_SOLVED_JS))
    except Exception:
        return False


def _debug_token(sb) -> None:
    try:
        info = sb.execute_script(
            """
            (function(){
                var i = document.querySelector('input[name="cf-turnstile-response"]');
                var body = (document.body && document.body.innerText) || '';
                return {
                    hasInput: !!i,
                    valLen: i && i.value ? String(i.value).length : 0,
                    hasSuccessText: body.indexOf('Success!') !== -1,
                    hasVerifyText: body.indexOf('Verify you are human') !== -1,
                    title: document.title || '',
                    url: location.href
                };
            })()
            """
        )
        print(f"  · token 调试: {info}")
    except Exception as e:
        print(f"  · token 调试失败: {e}")


def handle_turnstile(sb) -> bool:
    print("🔍 处理 Cloudflare Turnstile...")
    time.sleep(1.5)

    try:
        exists = sb.execute_script(_EXISTS_JS)
    except Exception:
        exists = False
    src = (sb.get_page_source() or "").lower()
    if not exists and "verify you are human" not in src and "success!" not in src and "cf-turnstile" not in src:
        print("ℹ️ 无 Turnstile 控件")
        return True

    if _is_solved(sb):
        print("✅ 已通过（Success! 或 token）")
        _debug_token(sb)
        return True

    for _ in range(5):
        try:
            sb.execute_script(_EXPAND_JS)
        except Exception:
            pass
        time.sleep(0.35)

    for attempt in range(12):
        if _is_solved(sb):
            print(f"✅ Turnstile 通过（第 {attempt} 次前）")
            _debug_token(sb)
            return True

        print(f"🖱️ 第 {attempt + 1} 次尝试过盾...")
        try:
            sb.execute_script(_EXPAND_JS)
        except Exception:
            pass

        # A. SeleniumBase 专用
        try:
            sb.uc_gui_click_captcha()
            print("  · uc_gui_click_captcha 已调用")
        except Exception as e:
            print(f"  · uc_gui_click_captcha: {e}")

        time.sleep(1.5)
        if _is_solved(sb):
            print("✅ 通过（uc）")
            _debug_token(sb)
            return True
        _debug_token(sb)

        # B. 相对 Sign in / 密码框 / iframe 外壳 的坐标
        points = []
        try:
            points = sb.execute_script(_REL_CLICK_JS) or []
        except Exception as e:
            print(f"  · 相对坐标失败: {e}")
        print(f"  · 相对坐标点数: {len(points)}")
        for p in points[:16]:
            if _is_solved(sb):
                print("✅ 通过（相对坐标循环中）")
                return True
            x, y = int(p["x"]), int(p["y"])
            if x < 5 or y < 5:
                continue
            print(f"  · 点击 ({x},{y}) tag={p.get('tag')}")
            _cdp_click(sb, x, y)
            time.sleep(0.1)
            _xdotool_click(x, y)
            time.sleep(0.9)
            if _is_solved(sb):
                print(f"✅ 通过（{x},{y} / {p.get('tag')}）")
                _debug_token(sb)
                return True

        # C. 等待 token / Success
        for w in range(14):
            time.sleep(0.5)
            if _is_solved(sb):
                print(f"✅ 通过（等待中 attempt={attempt + 1}）")
                _debug_token(sb)
                return True

        print(f"⚠️ 第 {attempt + 1} 次未通过")
        if attempt in (2, 5, 8):
            shot(sb, f"ts_try_{attempt + 1}.png", f"Turnstile 第{attempt + 1}次", push=False)

    if _is_solved(sb) or "Success!" in (sb.get_page_source() or ""):
        print("✅ 最终检测：已通过")
        return True
    print("❌ Turnstile 多次失败")
    return False


def _click_sign_in(sb) -> None:
    for text in ["Sign in", "Login", "Log in", "登录"]:
        try:
            btn = f'button:contains("{text}")'
            if sb.is_element_present(btn):
                sb.click(btn)
                print(f"✅ 点击: {text}")
                return
        except Exception as e:
            print(f"  点按钮失败 {text}: {e}")
    try:
        sb.press_keys("input[type='password']", "\n")
        print("⌨️ 回车提交")
    except Exception:
        pass


def _wait_login_form(sb, timeout: int = 30) -> bool:
    for i in range(timeout):
        if sb.is_element_present("input[type='password']"):
            print(f"✅ 密码框出现（{i + 1}s）")
            return True
        src = (sb.get_page_source() or "").lower()
        if "sign in" in src and "password" in src:
            time.sleep(1)
            if sb.is_element_present("input[type='password']"):
                print(f"✅ 密码框出现（文案后 {i + 1}s）")
                return True
        time.sleep(1)
    return False


def login(sb) -> bool:
    print(f"🌐 打开登录页: {LOGIN_URL}")

    for open_try in range(2):
        try:
            sb.uc_open_with_reconnect(LOGIN_URL, reconnect_time=8)
        except Exception as e:
            print(f"⚠️ 打开异常: {e}")
        time.sleep(4)
        if _wait_login_form(sb, timeout=25):
            break
        print(f"⚠️ 第 {open_try + 1} 次未等到登录表单，重试...")
        shot(sb, f"login_wait_{open_try + 1}.png", "⚠️ 等待登录表单", push=False)
        try:
            print(f"  URL: {sb.get_current_url()}  title: {sb.get_title()}")
        except Exception:
            pass
    else:
        shot(sb, "login_wait.png", "⚠️ 等待登录表单超时")

    if not fill_login_form(sb, EMAIL, PASSWORD):
        print("⚠️ 首次填表失败，再等 5s...")
        time.sleep(5)
        if not _wait_login_form(sb, timeout=10) or not fill_login_form(sb, EMAIL, PASSWORD):
            shot(sb, "login_no_form.png", "❌ 填表失败")
            return False
    print("✅ 已填账号密码")
    time.sleep(1.5)

    print("⏳ 等待可能出现的 Turnstile...")
    ts_found = False
    for i in range(12):
        try:
            if sb.execute_script(_EXISTS_JS):
                ts_found = True
                print(f"✅ 检测到 Turnstile（填表后 {i + 1}s）")
                break
        except Exception:
            pass
        src = (sb.get_page_source() or "").lower()
        if "verify you are human" in src or "cf-turnstile" in src or "success!" in src:
            ts_found = True
            print(f"✅ 页面出现人机验证文案（{i + 1}s）")
            break
        time.sleep(1)

    if ts_found:
        if not handle_turnstile(sb):
            if "Success!" in (sb.get_page_source() or ""):
                print("⚠️ 页面有 Success!，按已通过继续")
            else:
                shot(sb, "login_turnstile_fail.png", "❌ Turnstile 失败")
                return False
    else:
        print("ℹ️ 填表后仍无 Turnstile，继续提交")

    print("🖱️ 提交登录...")
    _click_sign_in(sb)
    time.sleep(2)

    try:
        need = False
        src = (sb.get_page_source() or "").lower()
        if "verify you are human" in src and "success!" not in src:
            need = True
        try:
            if sb.execute_script(_EXISTS_JS) and not _is_solved(sb):
                need = True
        except Exception:
            pass
        if need:
            print("🔐 提交后需再过 Turnstile...")
            if handle_turnstile(sb) or "Success!" in (sb.get_page_source() or ""):
                _click_sign_in(sb)
            else:
                shot(sb, "login_turnstile_after_submit.png", "❌ 提交后 Turnstile 失败")
                return False
    except Exception as e:
        print(f"⚠️ 提交后检查: {e}")

    print("⏳ 等待登录成功...")
    for _ in range(30):
        time.sleep(1)
        url = (sb.get_current_url() or "").lower()
        src = (sb.get_page_source() or "").lower()

        if (
            "invalid credentials" in src
            or "incorrect password" in src
            or "invalid email or password" in src
            or "these credentials do not match" in src
        ):
            print("❌ 账号或密码错误")
            shot(sb, "login_bad.png", "❌ Invalid credentials")
            return False

        if "/auth/login" in url:
            if "success!" in src:
                print("⏳ 盾已 Success，再次点击 Sign in...")
                _click_sign_in(sb)
                time.sleep(2)
            continue

        if any(k in url for k in ("/server", "/account", "/dashboard")):
            print(f"✅ 登录成功: {sb.get_current_url()}")
            return True
        if any(k in src for k in ("sign out", "logout", "dashboard", "your servers")):
            print(f"✅ 登录成功: {sb.get_current_url()}")
            return True

    print(f"❌ 登录超时: {sb.get_current_url()}")
    shot(sb, "login_failed.png", "❌ 登录超时")
    return False


def check_and_power_on(sb) -> None:
    print(f"\n🖥️ 服务器页: {SERVER_URL}")
    sb.open(SERVER_URL)
    time.sleep(5)
    shot(sb, "server_page.png", "🖥️ 服务器 Overview")

    src = (sb.get_page_source() or "").lower()
    offline = any(k in src for k in ("offline", "stopped", "installing", "离线"))
    online = any(k in src for k in ("online", "running", "starting", "在线"))
    print(f"状态启发式 online={online} offline={offline}")

    if online and not offline:
        print("✅ 在线，跳过开机")
        return

    for name in ["Start", "Power On", "开机", "Start Server"]:
        try:
            sel = f'button:contains("{name}")'
            if sb.is_element_visible(sel, timeout=2):
                sb.click(sel)
                print(f"✅ 开机: {name}")
                time.sleep(6)
                shot(sb, "after_start.png", f"⚡ 已点开机 {name}")
                send_tg("⚡", "已尝试开机", name)
                return
        except Exception:
            continue
    print("⚠️ 未找到 Start 按钮")
    shot(sb, "no_start.png", "⚠️ 未找到开机按钮", push=True)


def do_renew(sb) -> None:
    print("\n🔄 扫描续期入口...")
    pages = [
        SERVER_URL,
        f"{BASE_URL}/server/{SERVER_ID}",
        f"{BASE_URL}/",
        f"{BASE_URL}/account",
    ]
    keywords = [
        "Renew", "Extend", "Claim", "Keep alive", "Add time",
        "续期", "延长", "领取", "Boost", "Invite",
    ]

    for url in pages:
        try:
            print(f"📄 {url}")
            sb.open(url)
            time.sleep(4)
            safe_name = url.rstrip("/").split("/")[-1] or "home"
            shot(sb, f"scan_{safe_name}.png", f"扫描 {url}", push=False)
            try:
                items = sb.execute_script(
                    """
                    return Array.from(document.querySelectorAll('button, a, [role="button"]'))
                      .filter(el => {
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0;
                      })
                      .map(el => (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' '))
                      .filter(t => t && t.length < 80).slice(0, 40);
                    """
                )
                print("🧭 可点击:")
                for t in items or []:
                    print(f"   - {t!r}")
            except Exception:
                pass

            for name in keywords:
                for tag in ("button", "a"):
                    sel = f'{tag}:contains("{name}")'
                    try:
                        if sb.is_element_present(sel):
                            sb.click(sel)
                            print(f"✅ 点击: {name}")
                            time.sleep(3)
                            handle_turnstile(sb)
                            for conf in ["Confirm", "OK", "Yes", "Continue", "确认"]:
                                try:
                                    csel = f'button:contains("{conf}")'
                                    if sb.is_element_visible(csel, timeout=1):
                                        sb.click(csel)
                                        break
                                except Exception:
                                    pass
                            time.sleep(4)
                            shot(sb, "after_renew.png", f"✅ 已点 {name}")
                            send_tg("✅", "续期相关操作", f"{name} @ {url}")
                            return
                    except Exception:
                        continue
        except Exception as e:
            print(f"⚠️ {url}: {e}")

    print("⚠️ 未找到续期按钮")
    send_tg("ℹ️", "未找到面板内续期按钮", "可能需 Discord 邀请/Boost")
    shot(sb, "no_renew.png", "ℹ️ 未找到续期按钮")


def main() -> None:
    print("#" * 36)
    print("  Meowlix FreeGP Auto Renew")
    print("#" * 36)

    if not EMAIL or not PASSWORD:
        print("❌ 请设置 Secrets: EMAIL / PASSWORD")
        raise SystemExit(1)

    proxy = None
    if IS_PROXY and PROXY_SERVER:
        try:
            host, port = "127.0.0.1", 1081
            if "://" in PROXY_SERVER:
                part = PROXY_SERVER.split("://", 1)[1]
                if ":" in part:
                    host, port_s = part.rsplit(":", 1)
                    port = int(port_s.split("/")[0])
            with socket.create_connection((host, port), timeout=2):
                proxy = PROXY_SERVER
                print(f"🔗 代理可用: {proxy}")
        except Exception as e:
            print(f"⚠️ 代理端口不可用 ({e})，改用直连")
            proxy = None
    else:
        print("🌐 直连")

    with SB(
        uc=True,
        test=True,
        headed=True,
        headless=False,
        proxy=proxy,
        locale_code="en",
    ) as sb:
        try:
            try:
                sb.set_window_size(1920, 1080)
            except Exception:
                pass

            if not login(sb):
                print("\n❌ 登录失败")
                send_tg("❌", "登录失败", "")
                raise SystemExit(1)

            send_tg("✅", "登录成功", "")
            check_and_power_on(sb)
            do_renew(sb)
            print("\n✅ 流程结束")
        except SystemExit:
            raise
        except Exception as e:
            print(f"\n❌ 异常: {e}")
            try:
                shot(sb, "error.png", f"❌ {str(e)[:200]}")
            except Exception:
                pass
            send_tg("❌", "脚本异常", str(e)[:200])
            raise SystemExit(1)


if __name__ == "__main__":
    main()
