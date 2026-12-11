from __future__ import annotations

import re
import time
from typing import Any

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from app.services.browser.base import (
    BrowserPublisher,
    LoginCheck,
    MetricsRow,
    ProfileInfo,
    PublishOutcome,
    clean_title,
    to_number,
)
from app.services.browser.errors import BrowserFlowError
from app.services.browser.helpers import (
    dump_failure,
    find_first,
    has_any,
    heartbeat,
    upload_file,
    wait_first,
    wait_progress_settled,
)
from app.services.browser.stealth import human_click, human_sleep, human_type

# 视频号特殊性：会话过期最快（1~3 天且常静默失效——cookie 在但页面跳登录），
# 执行器对 wechat 平台强制发布前 logged_in 预检 + stale 阈值 recheck（见 executor）。
SELECTORS = {
    "qr_elements": [
        "img.qrcode",
        "img[alt*='二维码']",
        "div[class*='qrcode'] img",
        "canvas[class*='code']",
    ],
    "qr_expired_mask": ["text=过期", "text=刷新", "div[class*='expired']"],
    "qr_refresh_btn": ["text=更新二维码", "text=点击刷新", "div[class*='refresh']"],
    "scanned_hint": ["text=已扫一扫", "text=已扫描", "text=请在微信中确认"],
    "captcha": [
        "text=安全验证",
        "div[class*='verify']",
        "text=环境异常",
        "text=请更换网络",
    ],
    "file_input": ["input[type='file'][accept*='video']", "input[type='file']"],
    # 注意（2026-12-10 shadow 探针实测）：编辑器整体在 wujie 微前端 open shadow 里，
    # Playwright CSS 可穿透；描述框是**裸 contenteditable 属性**（非 ="true"），
    # 且页面/发表按钮在上传开始时就已渲染——upload_done 这类"元素出现"判据全是假信号，
    # 上传完成的唯一可靠判据是"发表"按钮变为 enabled（publish 里用轮询门禁）。
    "upload_done": ["text=重新编辑", "text=上传完成"],
    "title_input": [
        "textarea[placeholder*='标题']",
        "input[placeholder*='标题']",
        "div[contenteditable]",
    ],
    "desc_editor": ["div[contenteditable]", "textarea[placeholder*='描述']"],
    "publish_btn": ["button:has-text('发表')", "div:has-text('发表')[class*='btn']"],
    "publish_success": ["text=已发表", "text=发表成功", "text=审核中"],
    "post_link": ["a[href*='channels.weixin.qq.com/web/pages/feed']", "a[href*='/feed/']"],
    "avatar_entry": ["img[class*='avatar']"],
    "nickname": ["div[class*='nickname']", "span[class*='account-name']"],
    "home_probe": "https://channels.weixin.qq.com/platform",
    "create_url": "https://channels.weixin.qq.com/platform/post/create",
}

_FEED_ID_RE = re.compile(r"(?:feed_id=|/feed/)([\w-]+)")

# 视频号标题/描述校验（2026-12-10 实跑：标题里的中文逗号直接触发
# "标题包含特殊字符，符号仅支持书名号、引号、冒号、加号、问号、百分号、摄氏度"，
# 校验不过发表按钮永久 disabled）。白名单外字符一律换空格（平台官方建议的替代法）。
_TITLE_ALLOWED_EXTRA = set("《》“”‘’「」『』\"':：+?%℃")


def _platform_safe(text: str) -> str:
    out = [
        ch if (ch.isalnum() or ch in _TITLE_ALLOWED_EXTRA or ch == " ") else " "
        for ch in text
    ]
    return re.sub(r"\s+", " ", "".join(out)).strip()


class ChannelsPublisher(BrowserPublisher):
    platform = "wechat"  # 沿用历史平台码，避免旧数据迁移
    login_url = "https://channels.weixin.qq.com"
    upload_url = SELECTORS["create_url"]
    manage_url = "https://channels.weixin.qq.com/platform"
    flow_version = 1

    def open_login_page(self, page: Any) -> None:
        page.goto(self.login_url, wait_until="domcontentloaded")
        human_sleep(1.0, 2.0)

    def _qr_locator(self, page: Any) -> Any | None:
        return find_first(page, SELECTORS["qr_elements"], per_timeout_ms=1500)

    def capture_qr(self, page: Any) -> bytes | None:
        loc = self._qr_locator(page)
        if loc is None:
            return None
        try:
            return loc.screenshot()
        except Exception:
            return None

    def refresh_qr_if_expired(self, page: Any) -> None:
        # 微信 QR 约 2min 轮换且过期后是遮罩，必须点刷新才可用
        if has_any(page, SELECTORS["qr_expired_mask"], per_timeout_ms=500):
            btn = find_first(page, SELECTORS["qr_refresh_btn"], per_timeout_ms=1500)
            if btn is not None:
                btn.click()
                human_sleep(0.8, 1.5)

    def is_scanned(self, page: Any) -> bool:
        return has_any(page, SELECTORS["scanned_hint"], per_timeout_ms=400)

    def captcha_detected(self, page: Any) -> bool:
        return has_any(page, SELECTORS["captcha"], per_timeout_ms=500)

    def logged_in(self, ctx: Any) -> LoginCheck:
        page = ctx.new_page()
        try:
            page.goto(SELECTORS["home_probe"], wait_until="domcontentloaded", timeout=30000)
            human_sleep(1.5, 2.5)
            url = page.url.lower()
            if "login" in url or "qrcode" in url:
                return LoginCheck(False, "redirected_to_login")
            # 与其他三平台同修（2026-12-09）：视频号失效的形态本就是"cookie 在但跳登录"，
            # 上面的 URL 判据已覆盖；页面元素只做软佐证，渲染慢不再误判未登录。
            if has_any(
                page, SELECTORS["post_link"] + [SELECTORS["nickname"][0], "text=内容", "text=发表"],
                per_timeout_ms=1500,
            ):
                return LoginCheck(True)
            return LoginCheck(True, "url_probe_ok_home_soft_miss")
        except Exception as exc:
            return LoginCheck(False, f"probe_error:{type(exc).__name__}")
        finally:
            page.close()

    def profile_info(self, ctx: Any) -> ProfileInfo:
        page = ctx.new_page()
        try:
            page.goto(self.manage_url, wait_until="domcontentloaded")
            human_sleep(1.5, 2.5)
            nickname = ""
            nick = find_first(page, SELECTORS["nickname"], per_timeout_ms=3000)
            if nick is not None:
                nickname = clean_title(nick.inner_text())
            avatar = ""
            av = find_first(page, SELECTORS["avatar_entry"], per_timeout_ms=2000)
            if av is not None:
                avatar = av.get_attribute("src") or ""
            return ProfileInfo(platform_uid="", nickname=nickname, avatar=avatar)
        finally:
            page.close()

    def _dismiss_overlays(self, page: Any) -> None:
        """视频号发布页偶发新手引导气泡/遮罩吞点击（2026-12-10 实测标题框 click 30s 超时）。
        先 Esc，再试点掉常见引导按钮文案；全部尽力而为。"""
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        for sel in ("text=我知道了", "text=下次再说", "text=暂不需要", "text=跳过引导"):
            loc = find_first(page, [sel], per_timeout_ms=300)
            if loc is not None:
                try:
                    loc.click(timeout=1500)
                except Exception:
                    pass

    def publish(
        self,
        ctx: Any,
        *,
        video_path: str,
        cover_path: str,
        title: str,
        hashtags: list[str],
    ) -> PublishOutcome:
        page = ctx.new_page()
        try:
            page.goto(self.upload_url, wait_until="domcontentloaded")
            human_sleep(1.0, 2.0)
            url = page.url.lower()
            if "login" in url or "qrcode" in url:
                raise BrowserFlowError("login_expired", "视频号登录态已失效（该会话本就短），需重新扫码")
            if self.captcha_detected(page):
                raise BrowserFlowError("captcha", "视频号触发安全验证/环境异常，请人工处理一次")
            upload_file(page, SELECTORS["file_input"], video_path)
            heartbeat(self.job_dir, "uploaded")
            # 上传后编辑器 DOM 立即就位（v2 探针：t=2s 全部渲染），真正慢的是转码——
            # 转码完成的门禁挪到点发表前用按钮 enabled 轮询，这里不再用"元素出现"假判据。
            human_sleep(1.5, 2.5)

            # 2026-12-10 实跑修正：标题正文应写进描述框（contenteditable），新版页面多出来的
            # "填写短标题…"可选 input 常被引导遮罩挡住、click 直接超时，旧顺序（标题优先命中它）
            # 把整单误判成 selector_drift。先清遮罩；短标题改为尽力填、失败不拦主流程。
            self._dismiss_overlays(page)
            safe_title = _platform_safe(title)
            desc = wait_first(page, SELECTORS["desc_editor"], timeout_ms=60000)
            human_type(desc, safe_title)
            if safe_title != title.strip():
                heartbeat(self.job_dir, "title_sanitized", {"to": safe_title[:40]})
            try:
                short = find_first(
                    page,
                    ["input[placeholder*='标题']", "textarea[placeholder*='标题']"],
                    per_timeout_ms=1500,
                )
                if short is not None:
                    short.fill(safe_title[:20])
            except Exception:
                pass
            heartbeat(self.job_dir, "typed")
            human_sleep(0.4, 0.9)

            # 视频号封面对通常默认首帧，换图入口版本差异大：尽力而为
            try:
                cover_btn = find_first(page, ["text=选择封面", "text=更换封面"], per_timeout_ms=2000)
                if cover_btn is not None:
                    cover_btn.click()
                    human_sleep(0.8, 1.4)
                    cin = find_first(
                        page, ["div[class*='modal'] input[type='file']", "input[type='file']"],
                        per_timeout_ms=2000,
                    )
                    if cin is not None:
                        cin.set_input_files(cover_path)
                        confirm = find_first(page, ["text=确定"], per_timeout_ms=2000)
                        if confirm is not None:
                            confirm.click()
            except Exception:
                pass

            # 转码完成门禁。三个实测坑：① Playwright 1.50 Python 绑定的 Locator.is_enabled
            # 内部错走 is_editable，对 <button> 必抛"Element is not an <input>…"；
            # ② 发表按钮在上传一开始就渲染且 disabled 属性恒 False（v2 探针 t=2s 实测）；
            # ③ text= 引擎连 display:none 的残留进度节点也匹配（2026-12-10 门禁死转 420s 实跑）
            # ——必须逐个 is_visible() 校验，只认**可见**的进度文本。
            pub_btn = page.locator(SELECTORS["publish_btn"][0]).first
            pub_btn.wait_for(state="visible", timeout=30000)
            deadline = time.monotonic() + 420
            while time.monotonic() < deadline:
                busy = ""
                try:
                    cls = (pub_btn.get_attribute("class") or "").lower()
                    if "disabled" in cls or pub_btn.get_attribute("disabled") is not None:
                        busy = "btn_disabled"
                except Exception:
                    busy = "btn_probe_error"
                if not busy:
                    for pat in ("上传中", "正在上传", "转码中", "解析中"):
                        try:
                            loc = page.locator(f"text={pat}")
                            if any(
                                loc.nth(i).is_visible()
                                for i in range(min(loc.count(), 8))
                            ):
                                busy = f"text:{pat}"
                                break
                        except Exception:
                            busy = f"text_probe_error:{pat}"
                            break
                if not busy:
                    break
                heartbeat(self.job_dir, "gate_waiting", {"reason": busy})
                human_sleep(2.0, 3.5)
            else:
                raise BrowserFlowError(
                    "upload_timeout", "视频上传/转码 420s 未完成（发表按钮始终不可点），可稍后重试"
                )
            heartbeat(self.job_dir, "click_publish")
            human_click(pub_btn)
            heartbeat(self.job_dir, "waiting_landing")
            wait_progress_settled(
                page, SELECTORS["publish_success"] + ["text=全部"], timeout_s=90
            )
            video_id, video_url = self._latest_post(ctx)
            if not video_url and self.job_dir is not None:
                dump_failure(page, self.job_dir, "publish_landing")
            return PublishOutcome(
                video_id=video_id, video_url=video_url, pending_review=True
            )  # 视频号发表后进审核是常态，回采阶段翻正
        except BrowserFlowError as exc:
            if exc.screenshot is None and self.job_dir is not None:
                rel_png, rel_html = dump_failure(page, self.job_dir, "publish")
                exc.screenshot, exc.page_dump = rel_png, rel_html
            raise
        except PlaywrightTimeoutError:
            # 必须在 page.close() 前留现场：runner 兜底 dump 时页面已被 finally 关掉，
            # 拿不到截图（record 5 两轮 selector_drift 全是 screenshot:null 的原因）。
            if self.job_dir is not None:
                try:
                    dump_failure(page, self.job_dir, "drift")
                except Exception:
                    pass
            raise
        finally:
            page.close()

    def _latest_post(self, ctx: Any) -> tuple[str, str]:
        # 同快手 _latest_video：发表成功后的回找只许降级、不许掀桌（重试=重复发布）。
        try:
            page = ctx.new_page()
            try:
                page.goto(self.manage_url, wait_until="domcontentloaded")
                human_sleep(2.5, 4.0)
                link = find_first(page, SELECTORS["post_link"], per_timeout_ms=10000)
                if link is None:
                    return "", ""
                href = link.get_attribute("href") or ""
                m = _FEED_ID_RE.search(href)
                return (m.group(1) if m else "", href)
            finally:
                page.close()
        except Exception:
            return "", ""

    # 侧栏导航在 open shadow root 里且 href 全是 javascript:;（探针实证 2026-12-11）：
    # locator 穿不进去、goto 猜路径会得到空白页，只能递归穿透按文案点。
    # 只调 el.click() 对这套 Vue 路由常常不生效，所以补一轮完整指针事件。
    _CLICK_TEXT_JS = """(text) => {
        const fire = (t) => {
            const r = t.getBoundingClientRect();
            const o = {bubbles: true, cancelable: true, view: window,
                       clientX: r.left + r.width / 2, clientY: r.top + r.height / 2};
            for (const type of ["pointerover","pointerdown","mousedown","pointerup",
                                "mouseup","click"]) {
                t.dispatchEvent(type.startsWith("pointer")
                    ? new PointerEvent(type, {...o, pointerId: 1})
                    : new MouseEvent(type, o));
            }
        };
        const walk = (root) => {
            for (const el of root.querySelectorAll("*")) {
                const own = Array.from(el.childNodes).filter(n => n.nodeType === 3)
                    .map(n => n.textContent).join("").trim();
                if (own === text) {
                    fire(el.closest("[role='button'],a,li,div,span") || el);
                    return true;
                }
                if (el.shadowRoot && walk(el.shadowRoot)) return true;
            }
            return false;
        };
        return walk(document);
    }"""

    @staticmethod
    def _pump(page: Any, seconds: float, until: list) -> None:
        """等 response 事件到位。同步 Playwright 只在 API 调用期间派发事件，裸 sleep 收不到。"""
        deadline = time.time() + seconds
        while time.time() < deadline and not until:
            time.sleep(0.3)
            try:
                page.title()
            except Exception:  # noqa: BLE001
                break

    # 消息导航在 open shadow root 里（探针实证），需递归穿透才能点到「私信」
    _CLICK_DM_JS = """() => {
        const walk = (root) => {
            for (const el of root.querySelectorAll("*")) {
                const own = Array.from(el.childNodes).filter(n => n.nodeType === 3)
                    .map(n => n.textContent).join("").trim();
                if (own === "私信") {
                    (el.closest("[role='button'],a,li,div,span") || el).click();
                    return true;
                }
                if (el.shadowRoot && walk(el.shadowRoot)) return true;
            }
            return false;
        };
        return walk(document);
    }"""

    def collect_dm_stats(self, ctx: Any) -> dict[str, Any] | None:
        """未读私信数：/platform 会调 notification/notification_list，响应带 data.unreadCount。

        直接 expect 一次偶发不触发（该接口由首页顺带发起，时机不定），所以改成监听 + 事件泵，
        必要时 shadow-click「私信」再等一轮。判据务必收 2xx——该族接口返回 HTTP 201。
        """
        hits: list = []
        page = ctx.new_page()

        def on_resp(resp: Any) -> None:
            try:
                # 视频号 mmfinderassistant-bin 全族返回 HTTP 201（探针实测 2026-12-11：
                # notification_list / post_list / get-session-info 等 20+ 条无一例外）。
                # 这里写死 == 200 的话该分支永远进不来——这就是视频号 dm_stats 一直为 null
                # 的真正原因，不是账号没开通。
                if "notification/notification_list" in resp.url and 200 <= resp.status < 300:
                    hits.append(resp)
            except Exception:
                pass

        page.on("response", on_resp)
        try:
            page.goto(SELECTORS["home_probe"], wait_until="domcontentloaded", timeout=45000)
            deadline = time.time() + 12
            while time.time() < deadline and not hits:
                time.sleep(0.3)
                try:
                    page.title()  # 同步事件泵
                except Exception:
                    break
            if not hits:
                try:
                    page.evaluate(self._CLICK_DM_JS)
                except Exception:
                    pass
                deadline = time.time() + 10
                while time.time() < deadline and not hits:
                    time.sleep(0.3)
                    try:
                        page.title()
                    except Exception:
                        break
            if not hits:
                return None
            body = hits[-1].json()
            data = body.get("data") or {}
            items = data.get("list") or []
            # 口径按需求收敛成「未读」：notification_list 直接给 data.unreadCount
            # （探针实证 2026-12-11：{"list":[…],"unreadCount":0}），与抖音 user_message/unread_count
            # 同 kind，metrics-summary 按 kind 聚合时能并到一栏，不再自造 msgs_30d 这种第三套口径。
            return {
                "kind": "unread",
                "value": int(data.get("unreadCount") or 0),
                "total": len(items),
            }
        except Exception:
            return None
        finally:
            page.close()

    def collect_metrics(self, ctx: Any) -> list[MetricsRow]:
        check = self.logged_in(ctx)
        if not check.logged_in:
            raise BrowserFlowError("login_expired", f"视频号登录态失效：{check.reason or '未知原因'}")

        # 首选接口截获（探针实证 2026-12-11，.local/diag/works-deep-wechat.json）：
        # POST /micro/{content,interaction}/cgi-bin/mmfinderassistant-bin/post/post_list
        #   → data.list[] 含 objectId / description / readCount / likeCount / commentCount /
        #     forwardCount / favCount / createTime / status / commentList
        # 注意该族接口返回 HTTP **201**，判据写死 == 200 会一条都收不到。
        rows_api: list[dict] = []
        page = ctx.new_page()

        def on_resp(resp: Any) -> None:
            try:
                if "post/post_list" not in resp.url or not 200 <= resp.status < 300:
                    return
                items = ((resp.json() or {}).get("data") or {}).get("list") or []
            except Exception:  # noqa: BLE001
                return
            if items:
                rows_api.extend(items)

        page.on("response", on_resp)
        try:
            page.goto(self.manage_url, wait_until="domcontentloaded")
            self._pump(page, 10.0, rows_api)
            if not rows_api:
                # 侧栏「内容管理」是父级，点了不跳；必须再点子项「视频」才进作品列表
                for menu in ("内容管理", "视频"):
                    try:
                        page.evaluate(self._CLICK_TEXT_JS, menu)
                    except Exception:  # noqa: BLE001
                        break
                    self._pump(page, 10.0, rows_api)
                    if rows_api:
                        break
        finally:
            page.close()
        out: list[MetricsRow] = []
        for r in rows_api[:50]:
            # desc 是对象不是字符串（探针实证：desc={media:[…], shortTitle:[{shortTitle:…}],
            # description:"标题", mediaType, location}）——直接 str() 会把整个 media dict 当标题
            desc = r.get("desc")
            if isinstance(desc, dict):
                short = (desc.get("shortTitle") or [{}])[0]
                title = desc.get("description") or (
                    short.get("shortTitle") if isinstance(short, dict) else ""
                ) or ""
            else:
                title = str(desc or r.get("description") or "")
            out.append(
                MetricsRow(
                    platform_video_id=str(r.get("objectId") or "")[:100],
                    title=clean_title(title)[:200],
                    views=int(r.get("readCount") or 0),
                    likes=int(r.get("likeCount") or 0),
                    comments=int(r.get("commentCount") or 0),
                    shares=int(r.get("forwardCount") or 0),
                )
            )
        if out:
            return out

        # 接口没吃到才退 DOM 解析兜底
        page = ctx.new_page()
        rows: list[MetricsRow] = []
        try:
            page.goto(self.manage_url, wait_until="domcontentloaded")
            human_sleep(2.5, 4.0)
            cards = page.locator("div[class*='feed-item'], div[class*='post-card'], div[class*='content-item']").all()
            for card in cards[:50]:
                try:
                    text = card.inner_text()
                    numbers = [to_number(n) for n in re.findall(r"[\d.,]+\s*(?:万|w)?", text)]
                    href = ""
                    link = card.locator("a[href]").first
                    try:
                        href = link.get_attribute("href") or ""
                    except Exception:
                        pass
                    m = _FEED_ID_RE.search(href)
                    rows.append(
                        MetricsRow(
                            platform_video_id=m.group(1) if m else "",
                            title=clean_title(text.split("\n", 1)[0])[:200],
                            # 视频号卡片角标顺序：阅读/点赞/评论/分享（转发）
                            views=numbers[0] if numbers else 0,
                            likes=numbers[1] if len(numbers) > 1 else 0,
                            comments=numbers[2] if len(numbers) > 2 else 0,
                            shares=numbers[3] if len(numbers) > 3 else 0,
                        )
                    )
                except Exception:
                    continue
            if not rows:
                # 同 xiaohongshu.collect_metrics：0 行不能报成功（2026-12-11 实测 37.5s/0 行/
                # status=success，前端只表现为「点了刷新转 60 秒没反应」）。
                # 顺带存证据：视频号是微前端，探针见页面长期卡在 loading 转圈且出现
                # 「暂时无法使用该功能」，没截图下次根本分不清是结构变了还是账号没开通。
                png = html = None
                if self.job_dir is not None:
                    png, html = dump_failure(page, self.job_dir, "collect_empty")
                raise BrowserFlowError(
                    "selector_drift",
                    "视频号未取到作品数据（post_list 接口与卡片 DOM 双双空手，页面结构可能变化）",
                    screenshot=png,
                    page_dump=html,
                )
            return rows
        finally:
            page.close()
