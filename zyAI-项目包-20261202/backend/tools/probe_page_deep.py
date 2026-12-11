"""页面数据源深探针：进指定场景页，全量截 JSON 接口（含请求体），定采集选型。

用法（cwd=backend，账号 id 必须是 status=active 且 login_status=valid 的那条）：
    .venv/Scripts/python.exe -X utf8 tools/probe_page_deep.py wechat 15 works      # 作品列表接口
    .venv/Scripts/python.exe -X utf8 tools/probe_page_deep.py xiaohongshu 10 works
    .venv/Scripts/python.exe -X utf8 tools/probe_page_deep.py kuaishou 17 comments  # 评论接口
产物：.local/diag/<scene>-deep-<platform>.json / -<n>.png

scene=works 用于修「collect_metrics 静默返回 0 行」（2026-12-11 实测小红书 9.7s/视频号 37.5s
各 0 行却报 success）：先拿到页面自己调的作品列表接口，再照 douyin.py:364 改成接口截获。

相对 probe_dm_deep.py 的三处修正（2026-12-11 快手/视频号两轮空手而归的原因）：
  1. 监听挂在 context 上而不是 page 上 —— 站内新开页/iframe 请求以前全漏了；
  2. 不靠猜 URL 直达 —— 先扫导航里的真实 href 再跟跳，SPA 改版不容易瞎；
  3. evaluate 前查 page 存活 —— 上次快手 fatal 是导航中途 evaluate 炸了，整轮没记录。
只读：只 goto + 点纯文本导航项，绝不点任何写操作按钮。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.browser import runtime  # noqa: E402
from app.services.browser.profile_lock import acquire_profile_lock  # noqa: E402
from app.services.browser.stealth import ensure_ascii_driver, human_sleep, launch_context  # noqa: E402

DIAG_DIR = BACKEND / ".local" / "diag"
DIAG_DIR.mkdir(parents=True, exist_ok=True)

# 判定「值得看」的接口关键词（命中即高亮进 summary）
INTEREST = ("comment", "interact", "pinglun", "review", "im/", "message", "notice", "chat",
            "post", "note", "video", "work", "aweme", "finder", "list")
# 被踢到这些域 = 登录态已死，立刻收工别在站内瞎逛（少碰一次风控）
LOGIN_HOSTS = ("passport.kuaishou.com", "id.kuaishou.com", "mp.weixin.qq.com",
               "reg.qq.com", "passport.douyin.com", "creator.douyin.com/login")

CONFIG: dict[str, dict] = {
    "kuaishou": {
        "entry": "https://cp.kuaishou.com",
        "candidates": [
            "https://cp.kuaishou.com/interact/comment",
            "https://cp.kuaishou.com/article/manage/comment",
        ],
        "click_chain": [["互动管理", "评论管理"]],
        "click_texts": ["评论管理", "互动管理", "评论"],
        "nav_hosts": ("cp.kuaishou.com",),
    },
    "wechat": {
        "entry": "https://channels.weixin.qq.com/platform",
        "candidates": [
            "https://channels.weixin.qq.com/platform/comment",
            "https://channels.weixin.qq.com/platform/interact",
        ],
        "click_chain": [["互动管理", "评论"], ["互动管理", "私信"]],
        "click_texts": ["互动管理", "评论", "私信"],
        "nav_hosts": ("channels.weixin.qq.com",),
    },
    "douyin": {
        "entry": "https://creator.douyin.com/creator-micro/interaction/comment",
        "candidates": ["https://creator.douyin.com/creator-micro/interaction/comment"],
        "click_texts": ["评论"],
        "nav_hosts": ("creator.douyin.com",),
    },
    "xiaohongshu": {
        "entry": "https://www.xiaohongshu.com/notification",
        "candidates": [
            "https://creator.xiaohongshu.com/interactive/comment",
            "https://creator.xiaohongshu.com/new/comment_management",
        ],
        "click_texts": ["评论管理", "评论"],
        "nav_hosts": ("creator.xiaohongshu.com", "www.xiaohongshu.com"),
    },
}

# scene=works：作品/内容管理页，目的是拿到「列表接口」而不是猜 DOM 类名
WORKS_CONFIG: dict[str, dict] = {
    "xiaohongshu": {
        # 实测 /new/note-manager 直接 goto 是空白 body（但 /api/galaxy/user/info 报 success，
        # 说明登录态没问题）——所以从创作服务平台首页进，跟真实导航 href 走
        "entry": "https://creator.xiaohongshu.com/",
        # 实测 /new/note-manager 空白（channels 同类问题：死路由）。第二轮拿到
        # /api/galaxy/creator/datacenter/note/base 与 home/latest_note_data 两个单篇接口，
        # 但还缺「带浏览/点赞/评论的笔记列表」——在数据中心→内容分析页，走 click_chain 进
        "candidates": ["https://creator.xiaohongshu.com/statistics/data-analysis"],
        "click_chain": [["数据中心", "内容分析"], ["内容", "内容分析"]],
        "click_texts": ["数据中心", "内容分析", "内容管理", "已发布"],
        "nav_hosts": ("creator.xiaohongshu.com", "edith.xiaohongshu.com", "www.xiaohongshu.com"),
    },
    "wechat": {
        # channels.py:89 的 manage_url 是 /platform 首页，压根不是作品页。
        # 实测导航项 href 全是 javascript:;（纯 JS 路由），goto 猜路径不可行 → 必须链式点击：
        # 侧栏「内容管理」是父级，点开后才轮到子项「视频」
        "entry": "https://channels.weixin.qq.com/platform",
        "candidates": [],
        # 评论/私信接口顺带在同一次会话里拿——监听器抓的是全部 JSON，scene 只决定导航目标，
        # 少开一次 profile 就少一次风控暴露
        "click_chain": [
            ["内容管理", "视频"],
            ["互动管理", "评论"],
            ["互动管理", "私信"],
        ],
        "click_texts": ["内容管理", "视频", "图文"],
        "nav_hosts": ("channels.weixin.qq.com",),
    },
    "kuaishou": {
        "entry": "https://cp.kuaishou.com/article/manage/video",
        "candidates": ["https://cp.kuaishou.com/article/manage/video"],
        "click_texts": ["作品管理", "作品"],
        "nav_hosts": ("cp.kuaishou.com",),
    },
    "douyin": {
        "entry": "https://creator.douyin.com/creator-micro/content/manage",
        "candidates": ["https://creator.douyin.com/creator-micro/content/manage"],
        "click_texts": ["作品管理"],
        "nav_hosts": ("creator.douyin.com",),
    },
}

# 页面存活才 evaluate；导航中途返回 None 而不是抛（上次快手就死在这）
SAFE_EVAL = """(fn) => { try { return eval(fn)(); } catch (e) { return String(e); } }"""

NAV_JS = """() => {
    const texts = [];
    for (const el of document.querySelectorAll("a, span, div, li, tab, .tabs-tab, [role='tab']")) {
        const t = (el.innerText || "").trim();
        if (t && t.length <= 12 && el.childElementCount === 0) texts.push(t);
    }
    const hrefs = [];
    for (const a of document.querySelectorAll("a[href]")) {
        const t = (a.innerText || "").trim();
        if (t && t.length <= 12) hrefs.push({text: t, href: a.href});
    }
    return {texts: Array.from(new Set(texts)).slice(0, 80), hrefs: hrefs.slice(0, 80)};
}"""

# shadow DOM 穿透找导航（视频号助手导航在 open shadow root 里，常规 locator 点不到）
# 只 el.click() 对 Vue/React 导航常常不生效（监听在 pointerdown 上），补一套完整事件序列
JS_CLICK_TEXT = """(text) => {
    const hit = [];
    const fire = (t) => {
        const r = t.getBoundingClientRect();
        const opt = {bubbles: true, cancelable: true, view: window,
                     clientX: r.left + r.width / 2, clientY: r.top + r.height / 2};
        for (const type of ["pointerover","pointerdown","mousedown","pointerup",
                            "mouseup","click"]) {
            t.dispatchEvent(type.startsWith("pointer")
                ? new PointerEvent(type, {...opt, pointerId: 1})
                : new MouseEvent(type, opt));
        }
    };
    const walk = (root) => {
        for (const el of root.querySelectorAll("*")) {
            const own = Array.from(el.childNodes).filter(n => n.nodeType === 3)
                .map(n => n.textContent).join("").trim();
            if (own === text) {
                const t = el.closest("[role='button'],a,li,div,span,.tabs-tab,[role='tab']") || el;
                fire(t);
                hit.push(el.tagName + '/' + t.tagName);
                if (hit.length >= 2) return true;
            }
            if (el.shadowRoot && walk(el.shadowRoot)) return true;
        }
        return false;
    };
    walk(document);
    return hit;
}"""

BODY_JS = """() => (document.body ? document.body.innerText.replace(/\\s+/g, " ").slice(0, 800) : "")"""

SCROLL_JS = """() => {
    const sc = document.scrollingElement || document.documentElement;
    sc.scrollBy(0, Math.max(600, window.innerHeight * 0.8));
    for (const el of document.querySelectorAll("*")) {
        if (el.scrollHeight > el.clientHeight + 400 && el.clientHeight > 200) el.scrollBy(0, 800);
    }
    return sc.scrollTop;
}"""


def _alive(page) -> bool:
    try:
        return bool(page) and not page.is_closed()
    except Exception:  # noqa: BLE001
        return False


def _eval(page, js, arg=None):
    if not _alive(page):
        return None
    try:
        return page.evaluate(js, arg) if arg is not None else page.evaluate(js)
    except Exception as exc:  # noqa: BLE001
        return f"__eval_error__:{type(exc).__name__}:{str(exc)[:100]}"


def _classify(url: str) -> str:
    path = urlsplit(url).path.lower()
    if any(k in path for k in ("comment", "interact", "review")):
        return "comment"
    if any(k in path for k in ("im/", "message", "notice", "chat", "private")):
        return "im"
    if any(k in path for k in ("post", "note", "video", "work", "aweme", "finder", "list")):
        return "list"
    return "other"


def main() -> int:
    platform = sys.argv[1] if len(sys.argv) > 1 else "kuaishou"
    account_id = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    scene = sys.argv[3] if len(sys.argv) > 3 else "comments"
    cfg = (WORKS_CONFIG if scene == "works" else CONFIG)[platform]
    prefix = f"{scene}-deep-{platform}"
    report: dict = {
        "platform": platform, "account_id": account_id, "scene": scene,
        "started_at": time.strftime("%F %T"), "apis": [], "steps": [],
        "login_bounced": False,
    }
    shots: list[str] = []

    ensure_ascii_driver()
    from playwright.sync_api import sync_playwright

    profile = runtime.profile_dir_for(f"{platform}-{account_id}")
    if not profile.exists():
        print(f"[abort] profile 不存在：{profile}（该账号从没登录过浏览器模式）")
        return 2

    with acquire_profile_lock(profile), sync_playwright() as pw:
        ctx = launch_context(pw, profile)
        page = ctx.new_page()

        def on_response(resp) -> None:
            try:
                ctype = (resp.headers or {}).get("content-type", "")
                if "json" not in ctype and "text" not in ctype:
                    return
                host = urlsplit(resp.url).netloc
                if not 200 <= resp.status < 300:
                    # 非 2xx 留痕：视频号内容列表卡住时，得知道是请求没发、还是发了被拒
                    if any(h in host for h in cfg["nav_hosts"]):
                        report.setdefault("failed", []).append(
                            {"url": resp.url[:240], "status": resp.status}
                        )
                    return
                # 注意视频号返回的是 HTTP 201（探针实测），只认 200 会把整族接口全滤掉
                path = urlsplit(resp.url).path.lower()
                if path.endswith((".js", ".css", ".png", ".jpg", ".svg", ".woff", ".ico")):
                    return
                if not any(h in host for h in cfg["nav_hosts"]) and not any(
                    k in resp.url.lower() for k in INTEREST
                ) and "/cgi-bin" not in path:
                    return
                body = ""
                try:
                    body = resp.text()[:3000]
                except Exception:  # noqa: BLE001
                    body = ""
                if not body.lstrip().startswith(("{", "[")):
                    return  # 只要 JSON 负载
                req = resp.request
                report["apis"].append({
                    "url": resp.url[:400], "path": urlsplit(resp.url).path,
                    "kind": _classify(resp.url),
                    "status": resp.status,
                    "method": req.method,
                    "post_data": (req.post_data or "")[:1200],
                    "body": body,
                })
            except Exception:  # noqa: BLE001
                pass

        def on_request(req) -> None:
            # 站内新页也挂上监听
            try:
                p = req.frame.page
                if p not in watched:
                    watched.add(p)
                    p.on("response", on_response)
            except Exception:  # noqa: BLE001
                pass

        watched: set = {page}
        ctx.on("response", on_response)
        ctx.on("request", on_request)

        api_cursor = [0]  # 每步记下「这一步新截到了哪些接口」，用于把接口归因到动作

        def step(tag: str) -> dict | None:
            if not _alive(page):
                return None
            host = urlsplit(page.url).netloc
            info = {
                "step": tag, "url": page.url[:200], "title": (_eval(page, "document.title") or ""),
            }
            # 视频号被踢到的是 channels.weixin.qq.com/login.html —— 域名正常、login 在路径里，
            # 上一版只查 host 所以漏判，把「已掉登录」误读成「页面卡在转圈」
            _path = urlsplit(page.url).path.lower()
            if (
                any(h in page.url for h in LOGIN_HOSTS)
                or "login" in host
                or "login" in _path
                or "qrcode" in _path
            ):
                report["login_bounced"] = True
                info["login_bounced"] = True
            info["body"] = _eval(page, BODY_JS)
            info["body_len"] = len(info["body"] or "")
            info["new_apis"] = [
                f"{a['kind']}:{a['path']}" for a in report["apis"][api_cursor[0]:]
            ][:14]
            api_cursor[0] = len(report["apis"])
            return info

        def shoot(name: str) -> None:
            if not _alive(page):
                return
            try:
                path = DIAG_DIR / name
                page.screenshot(path=str(path))
                shots.append(name)
            except Exception:  # noqa: BLE001
                pass

        try:
            # 1) 入口页：先把导航读出来，后面的跳转跟着真实 href 走
            page.goto(cfg["entry"], wait_until="domcontentloaded", timeout=45000)
            human_sleep(5.0, 7.0)
            nav = _eval(page, NAV_JS) or {}
            s = step("entry")
            if s:
                s["nav_texts"] = (nav or {}).get("texts")
                report["steps"].append(s)
            report["nav_texts"] = (nav or {}).get("texts")
            # 跟文案含目标关键词的真实 href（works 场景要认「内容/作品/笔记」）
            want_keys = ["评论", "互动", "私信", "消息", "comment", "interact"]
            if scene == "works":
                want_keys += ["内容", "作品", "笔记", "视频", "post", "note", "manage"]
            hrefs = (nav or {}).get("hrefs") or []
            report["nav_hrefs"] = [
                h for h in hrefs if any(k in (h.get("text", "") + h.get("href", "")) for k in want_keys)
            ][:12]
            shoot(f"{prefix}-1-entry.png")

            # 2026-12-11 教训：猜 URL 的 goto 一旦落到空白页，后面的「点导航」就在空 DOM 上跑，
            # 整轮 0 接口（视频号那次这么废的）。所以顺序改成 点击 → 真实 href → 猜的直达。
            def blank() -> bool:
                b = _eval(page, BODY_JS) or ""
                return not isinstance(b, str) or len(b) < 24

            def back_to_entry() -> None:
                try:
                    page.goto(cfg["entry"], wait_until="domcontentloaded", timeout=45000)
                    human_sleep(4.0, 6.0)
                except Exception:  # noqa: BLE001
                    pass

            def wait_loaded(limit: float = 18.0) -> int:
                """等列表真渲染出来：视频号内容页卡在 loading 转圈时，早看=空白、晚看=有数据。

                上一轮 0 接口很可能就是看太早（截图整页只有一个 spinner），不是账号没开通。
                """
                deadline = time.time() + limit
                size = 0
                while time.time() < deadline:
                    b = _eval(page, BODY_JS) or ""
                    size = len(b) if isinstance(b, str) else 0
                    if size > 120:
                        return size
                    human_sleep(1.0, 1.6)
                return size

            def try_click(text: str):
                """shadow DOM + 完整指针事件优先，再退到 Playwright locator。"""
                hit = _eval(page, JS_CLICK_TEXT, text)
                if not hit or isinstance(hit, str):
                    try:
                        page.get_by_text(text, exact=True).first.click(timeout=3000)
                        return ["locator"]
                    except Exception:  # noqa: BLE001
                        return hit if isinstance(hit, str) else []
                return hit

            # 2a) 链式点击 父菜单→子项：实测视频号侧栏「内容管理」点下去 URL 和接口都不动，
            # 必须再点子项「视频」才真正进作品列表（javascript:; 路由，goto 猜不出来）
            for chain in cfg.get("click_chain") or []:
                if blank():
                    back_to_entry()
                trail = " > ".join(chain)
                hits = []
                for text in chain:
                    hits.append({text: try_click(text)})
                    human_sleep(3.5, 5.5)
                loaded = wait_loaded()
                st = step(f"chain:{trail}")
                if st:
                    st["hits"] = hits
                    st["loaded_len"] = loaded
                    report["steps"].append(st)
                for _ in range(2):  # 懒加载逼出列表接口
                    _eval(page, SCROLL_JS)
                    human_sleep(1.5, 2.5)
                st2 = step(f"chain-scrolled:{trail}")
                if st2:
                    report["steps"].append(st2)
                shoot(f"{prefix}-chain.png")
                if report["login_bounced"]:
                    break

            # 2b) 单点导航
            for text in cfg["click_texts"]:
                if blank():
                    back_to_entry()
                hit = try_click(text)
                if not hit:
                    report["steps"].append({"step": f"click:{text}", "hit": []})
                    continue
                loaded = wait_loaded()
                st = step(f"clicked:{text}")
                if st:
                    st["hit"] = hit
                    st["loaded_len"] = loaded
                    report["steps"].append(st)
                for _ in range(2):  # 懒加载：滚两屏把列表接口逼出来
                    _eval(page, SCROLL_JS)
                    human_sleep(1.5, 2.5)
                st2 = step(f"scrolled:{text}")
                if st2:
                    report["steps"].append(st2)
                shoot(f"{prefix}-click.png")
                if report["login_bounced"]:
                    break

            # 3) 真实 href 跳转
            for h in (report.get("nav_hrefs") or [])[:3]:
                href = h.get("href") or ""
                if not href.startswith("http"):
                    continue
                try:
                    page.goto(href, wait_until="domcontentloaded", timeout=30000)
                except Exception as exc:  # noqa: BLE001
                    report["steps"].append({"step": f"href:{h.get('text')}", "error": str(exc)[:120]})
                    continue
                human_sleep(4.0, 6.0)
                st = step(f"href:{h.get('text')}")
                if st:
                    st["href"] = href[:200]
                    report["steps"].append(st)
                shoot(f"{prefix}-href.png")
                if report["login_bounced"]:
                    break

            # 4) 猜的直达页放最后（会污染 DOM，前面都用不上了才试）
            for i, url in enumerate(cfg["candidates"]):
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                except Exception as exc:  # noqa: BLE001
                    report["steps"].append({"step": f"goto:{url}", "error": str(exc)[:120]})
                    continue
                human_sleep(4.0, 6.0)
                st = step(f"candidate:{url}")
                if st:
                    st["blank"] = blank()
                    report["steps"].append(st)
                shoot(f"{prefix}-{i + 2}.png")
                if report["login_bounced"]:
                    break
        except Exception as exc:  # noqa: BLE001
            report["fatal"] = f"{type(exc).__name__}: {exc}"[:200]
        finally:
            ctx.close()

    # 按 path+post_data 去重，评论/IM 类排前面
    seen: set[tuple] = set()
    deduped = []
    for a in report["apis"]:
        key = (a["method"], a["path"], a["post_data"][:120])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(a)
    deduped.sort(key=lambda a: ({"comment": 0, "im": 1, "list": 2, "other": 3}[a["kind"]], a["path"]))
    report["apis"] = deduped
    fl = []
    seen_f: set[tuple] = set()
    for f in report.get("failed") or []:
        key = (f["status"], f["url"].split("?")[0])
        if key not in seen_f:
            seen_f.add(key)
            fl.append(f)
    report["failed"] = fl
    report["screenshots"] = shots
    report["counts"] = {
        "apis": len(deduped),
        "comment": sum(1 for a in deduped if a["kind"] == "comment"),
        "im": sum(1 for a in deduped if a["kind"] == "im"),
        "list": sum(1 for a in deduped if a["kind"] == "list"),
    }

    out = DIAG_DIR / f"{prefix}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved {out}")
    print(f"login_bounced={report['login_bounced']} counts={report['counts']}")
    for st in report["steps"]:
        print("  STEP", st.get("step"), "->", str(st.get("url"))[:90],
              "| hit:", json.dumps(st.get("hit") or st.get("hits"), ensure_ascii=False)[:90]
              if (st.get("hit") or st.get("hits")) else "",
              "| blank:", st.get("blank", ""),
              "| len:", st.get("loaded_len") or st.get("body_len") or "",
              "| new:", ",".join(st.get("new_apis") or [])[:180],
              "| err:", str(st.get("error", ""))[:60])
    for f in report.get("failed") or []:
        print("  FAIL", f["status"], f["url"][:120])
    for a in deduped:
        if a["kind"] == "other":
            continue
        print(f"  [{a['kind']}] {a['method']} {a['path']}")
        print("     body:", a["body"][:260].replace("\n", " "))
        if a["post_data"]:
            print("     post:", a["post_data"][:160].replace("\n", " "))
    print("  nav_texts:", json.dumps((report.get("nav_texts") or [])[:40], ensure_ascii=False)[:600])
    return 0


if __name__ == "__main__":
    sys.exit(main())
