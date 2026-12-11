from __future__ import annotations

import re
from typing import Any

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
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

SELECTORS = {
    "qr_elements": [
        "img[class*='qrcode']",
        "img[alt*='二维码']",
        "canvas[class*='code']",
        "div[class*='qr'] img",
    ],
    # 快手首登常见强制"绑定手机号"——出现即转人工（先手动过一次再重扫）
    "bind_phone": ["text=绑定手机号", "input[placeholder*='手机号']", "text=实名认证"],
    "scanned_hint": ["text=已扫描", "text=请在手机上确认"],
    "captcha": ["div[class*='verify' i]", "text=拖动滑块", "text=安全验证"],
    "file_input": ["input[type='file'][accept*='video']", "input[type='file']"],
    # 2026-12-10 dump 实证：旧判据三发全空——"重新编辑/上传完成"文案不存在（toast 是
    # "上传成功"且转瞬即逝），类名是 hash 风格（_preview-video_1eni7_…）没有 edit-content。
    # 上传完成后左侧会稳定渲染 *_preview-video_* 预览卡，这是可靠的持久信号。
    "upload_done": [
        "div[class*='preview-video']",
        "text=上传成功",
        "text=重新编辑",
    ],
    "title_input": [
        "#work-description-edit",
        "textarea[placeholder*='标题']",
        "div[contenteditable='true']",
    ],
    "desc_editor": [
        "#work-description-edit",
        "div[contenteditable='true'][class*='desc']",
        "div[contenteditable='true']",
    ],
    # 发布按钮是 div（_button-primary hash 类），不是 <button>；限定在按钮区避免
    # 命中"发布视频"页头、"定时发布"单选等干扰文本。
    "publish_btn": [
        "div[class*='edit-section-btns'] div[class*='button-primary']",
        "button:has-text('发布视频')",
    ],
    "publish_success": ["text=发布成功", "text=提交成功", "text=审核中"],
    "avatar_entry": ["img[class*='avatar']", "div[class*='user-info'] img"],
    "nickname": ["div[class*='user-name']", "span[class*='nickname']"],
    # 2026-12-10 实跑炸点：旧候选里 "a[href*='gifshow.com']/../.." 是 XPath 残骸，
    # Playwright CSS 引擎直接抛解析错——发布已成功却把整单掀成 browser_crash（危险：重试=重复发布）。
    "work_link": ["a[href*='/short-video/']", "a[href*='gifshow.com']", "div[class*='video-card'] a"],
    "manage_url": "https://cp.kuaishou.com/article/manage/video",
    "home_probe": "https://cp.kuaishou.com/article/publish/video",
}

_VIDEO_ID_RE = re.compile(r"(?:short-video/|videoId=)([\w-]+)")


class KuaishouPublisher(BrowserPublisher):
    platform = "kuaishou"
    login_url = "https://cp.kuaishou.com"
    upload_url = "https://cp.kuaishou.com/article/publish/video"
    manage_url = SELECTORS["manage_url"]
    flow_version = 1

    def open_login_page(self, page: Any) -> None:
        page.goto(self.login_url, wait_until="domcontentloaded")
        human_sleep(1.0, 2.0)
        if has_any(page, SELECTORS["bind_phone"], per_timeout_ms=1500):
            raise BrowserFlowError(
                "manual_required",
                "快手该账号首登需要绑定手机/实名，请在弹出的浏览器里人工完成一次后重新发起扫码",
            )

    def capture_qr(self, page: Any) -> bytes | None:
        loc = find_first(page, SELECTORS["qr_elements"], per_timeout_ms=1200)
        if loc is None:
            for frame in page.frames:
                if frame == page.main_frame:
                    continue
                try:
                    loc = find_first(frame, SELECTORS["qr_elements"], per_timeout_ms=800)
                    if loc is not None:
                        break
                except Exception:
                    continue
        if loc is None:
            return None
        try:
            return loc.screenshot()
        except Exception:
            return None

    def is_scanned(self, page: Any) -> bool:
        return has_any(page, SELECTORS["scanned_hint"], per_timeout_ms=400)

    def captcha_detected(self, page: Any) -> bool:
        return has_any(page, SELECTORS["captcha"], per_timeout_ms=400)

    def logged_in(self, ctx: Any) -> LoginCheck:
        names = {c["name"] for c in ctx.cookies("https://cp.kuaishou.com")}
        # 快手创作者平台会话 cookie（kuaishou.web.cp.api_ph / userId 类）
        if not any(n.startswith("kuaishou.web.cp") or n == "userId" for n in names):
            return LoginCheck(False, "no_session_cookie")
        page = ctx.new_page()
        try:
            page.goto(SELECTORS["home_probe"], wait_until="domcontentloaded", timeout=30000)
            human_sleep(2.0, 3.0)
            if "login" in page.url.lower():
                return LoginCheck(False, "redirected_to_login")
            # 判据与抖音同修：未重定向=有效；file_input 常为隐藏元素须用 attached，
            # 且只做软佐证，不否决 cookie+URL 结论（2026-12-09）
            if has_any(page, SELECTORS["file_input"], per_timeout_ms=1500, state="attached"):
                return LoginCheck(True)
            return LoginCheck(True, "url_probe_ok_upload_form_soft_miss")
        finally:
            page.close()

    def profile_info(self, ctx: Any) -> ProfileInfo:
        page = ctx.new_page()
        try:
            page.goto("https://cp.kuaishou.com/profile", wait_until="domcontentloaded")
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
            if "login" in page.url.lower():
                raise BrowserFlowError("login_expired", "快手登录态已失效，需重新扫码")
            if self.captcha_detected(page):
                raise BrowserFlowError("captcha", "快手触发安全验证，请人工处理一次")
            upload_file(page, SELECTORS["file_input"], video_path)
            heartbeat(self.job_dir, "uploading")
            wait_progress_settled(page, SELECTORS["upload_done"], timeout_s=420)
            heartbeat(self.job_dir, "uploaded")
            human_sleep(1.0, 2.0)

            title_loc = wait_first(page, SELECTORS["title_input"], timeout_ms=20000)
            human_type(title_loc, title)
            heartbeat(self.job_dir, "typed")
            human_sleep()
            caption = " ".join(t if t.startswith("#") else f"#{t}" for t in hashtags)
            if caption:
                desc = find_first(page, SELECTORS["desc_editor"], per_timeout_ms=3000)
                if desc is not None and desc != title_loc:
                    desc.click()
                    human_sleep(0.3, 0.6)
                    page.keyboard.type(caption + " ", delay=90)

            # 快手发布页自带封面选择（拖拽框选帧），此处沿用默认帧+换图尝试
            try:
                cover_btn = find_first(page, ["text=封面", "text=更换封面"], per_timeout_ms=2500)
                if cover_btn is not None:
                    cover_btn.click()
                    human_sleep(0.8, 1.4)
                    cin = find_first(page, ["div[class*='cover'] input[type='file']"], per_timeout_ms=2000)
                    if cin is not None:
                        cin.set_input_files(cover_path)
                        confirm = find_first(page, ["text=确定", "text=保存"], per_timeout_ms=2000)
                        if confirm is not None:
                            confirm.click()
            except Exception:
                pass

            btn = wait_first(page, SELECTORS["publish_btn"], timeout_ms=30000)
            heartbeat(self.job_dir, "click_publish")
            human_click(btn)
            heartbeat(self.job_dir, "waiting_landing")
            wait_progress_settled(
                page, SELECTORS["publish_success"] + ["text=作品管理"], timeout_s=90
            )
            video_id, video_url = self._latest_video(ctx)
            if not video_url and self.job_dir is not None:
                dump_failure(page, self.job_dir, "publish_landing")
            return PublishOutcome(video_id=video_id, video_url=video_url)
        except BrowserFlowError as exc:
            if exc.screenshot is None and self.job_dir is not None:
                rel_png, rel_html = dump_failure(page, self.job_dir, "publish")
                exc.screenshot, exc.page_dump = rel_png, rel_html
            raise
        except PlaywrightTimeoutError:
            # 同视频号教训：finally 先关页会让 runner 兜底 dump 扑空（screenshot:null）
            if self.job_dir is not None:
                try:
                    dump_failure(page, self.job_dir, "drift")
                except Exception:
                    pass
            raise
        finally:
            page.close()

    def _latest_video(self, ctx: Any) -> tuple[str, str]:
        """回找作品链接：这一步在发表成功之后，任何失败都只降级为"没拿到 id/url"，
        绝不能向上抛——否则已成功的发布被记成 browser_crash，用户重试=同账号重复发同内容。
        （回采任务 collect.py 会按标题匹配把 pending_review 翻正并补齐 id/指标。）"""
        try:
            page = ctx.new_page()
            try:
                page.goto(self.manage_url, wait_until="domcontentloaded")
                human_sleep(2.0, 3.5)
                link = find_first(page, SELECTORS["work_link"], per_timeout_ms=10000)
                if link is None:
                    return "", ""
                href = link.get_attribute("href") or ""
                if href and not href.startswith("http"):
                    href = "https://cp.kuaishou.com" + href
                m = _VIDEO_ID_RE.search(href)
                return (m.group(1) if m else "", href)
            finally:
                page.close()
        except Exception:
            return "", ""

    # 2026-12-11 两次实跑证伪旧选择器（video-item/work-item 类名与短链 anchor 均不存在），
    # 探针进一步抓到真源：列表接口 rest/cp/works/v2/video/pc/photo/list 直接给
    # workId/playCount/likeCount/commentCount（无分享数字段，shares 恒 0）——API 首选，DOM 兜底。
    # 登录失效时该 SPA 不改 URL、直接渲染"立即登录"墙（diag 探针实证），故按内容判登录墙。
    _LOGIN_WALL_HINTS = ("立即登录", "立即入驻", "扫码登录", "登录后查看")
    _PHOTO_LIST_API = "works/v2/video/pc/photo/list"

    def _parse_work_row(self, text: str, anchors: list[str]) -> MetricsRow | None:
        m = re.search(
            r"(?:^|\s)(?:\d{1,2}:\d{2}\s+)?(.{2,120}?)\s*(?:已发布|审核中|未通过|待发布)",
            text,
        )
        if m is None:
            return None
        title = clean_title(m.group(1))
        if not title:
            return None
        tail = text[m.end():]
        dm = re.search(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?", tail)
        if dm:
            tail = tail[dm.end():]
        numbers = [to_number(n) for n in re.findall(r"\d[\d.]*\s*(?:万|w)?", tail)][:3]
        video_id = ""
        for href in anchors:
            vm = _VIDEO_ID_RE.search(href or "")
            if vm:
                video_id = vm.group(1)
                break
        return MetricsRow(
            platform_video_id=video_id,
            title=title[:200],
            views=numbers[0] if numbers else 0,
            # 行内图标顺序：▷播放 ◇评论 ♡点赞；分享在列表页不展示
            comments=numbers[1] if len(numbers) > 1 else 0,
            likes=numbers[2] if len(numbers) > 2 else 0,
            shares=0,
        )

    def _collect_via_api(self, ctx: Any) -> list[MetricsRow]:
        """首选：截获作品列表接口的 JSON（探针实证字段齐全，比 DOM 稳定）。

        注意（2026-12-11 实跑教训）：同步 Playwright 的事件只在调用 API 期间派发，
        裸 time.sleep 轮询收不到 response 回调——必须用 expect_response 结构化等待。
        """
        page = ctx.new_page()
        items: list[dict] = []
        try:
            with page.expect_response(
                lambda resp: self._PHOTO_LIST_API in resp.url and resp.status == 200,
                timeout=20000,
            ) as info:
                page.goto(self.manage_url, wait_until="domcontentloaded")
            body = info.value.json()
            items = (body.get("data") or {}).get("list") or []
        except PlaywrightTimeoutError:
            return []
        except Exception:
            return []
        finally:
            page.close()
        rows: list[MetricsRow] = []
        for item in items[:50]:
            rows.append(
                MetricsRow(
                    platform_video_id=str(item.get("workId") or ""),
                    title=clean_title(str(item.get("title") or ""))[:200],
                    views=int(item.get("playCount") or 0),
                    likes=int(item.get("likeCount") or 0),
                    comments=int(item.get("commentCount") or 0),
                    shares=0,  # 快手列表接口无分享字段
                )
            )
        return rows

    def collect_dm_stats(self, ctx: Any) -> dict[str, Any] | None:
        """快手创作者后台没有私信会话管理（2026-12-11 探针实证），只有「互动未读通知数」近似值。

        该接口由 /profile 页自动调用但触发时机不稳（实跑一次 expect 超时），
        用监听+事件泵多页面重试，别指望单页一次性命中。
        """
        import time as _time

        hits: list = []
        page = ctx.new_page()

        def on_resp(resp: Any) -> None:
            try:
                if "unReadCountV3" in resp.url and resp.status == 200:
                    hits.append(resp)
            except Exception:
                pass

        page.on("response", on_resp)
        try:
            for url in ("https://cp.kuaishou.com/profile", "https://cp.kuaishou.com", self.manage_url):
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=45000)
                except Exception:
                    continue
                deadline = _time.time() + 15
                while _time.time() < deadline and not hits:
                    _time.sleep(0.3)
                    try:
                        page.title()  # 同步事件泵（裸 sleep 收不到 response）
                    except Exception:
                        break
                if not hits:
                    # 通知轮询疑似要交互后才启动：点一下侧栏「互动管理」文本再等
                    try:
                        page.get_by_text("互动管理", exact=True).first.click(timeout=1500)
                    except Exception:
                        pass
                    deadline = _time.time() + 6
                    while _time.time() < deadline and not hits:
                        _time.sleep(0.3)
                        try:
                            page.title()
                        except Exception:
                            break
                if hits:
                    break
            if not hits:
                return None
            body = hits[-1].json()
            return {"kind": "unread", "value": int(((body.get("data") or {}).get("unReadCount")) or 0)}
        except Exception:
            return None
        finally:
            page.close()

    def collect_metrics(self, ctx: Any) -> list[MetricsRow]:
        check = self.logged_in(ctx)
        if not check.logged_in:
            raise BrowserFlowError("login_expired", f"快手登录态失效：{check.reason or '未知原因'}")
        rows = self._collect_via_api(ctx)
        if rows:
            return rows

        # DOM 兜底：行块判据 = 含状态文案 + 含发布日期（"已发布"徽标节点没有日期，
        # 之前纯状态判据只会匹到徽标——2026-12-11 实跑教训）
        page = ctx.new_page()
        try:
            page.goto(self.manage_url, wait_until="domcontentloaded")
            human_sleep(3.0, 5.0)
            for item in page.evaluate(_WORK_ROWS_JS):
                row = self._parse_work_row(item.get("text") or "", item.get("anchors") or [])
                if row is not None:
                    rows.append(row)
            if not rows:
                body = (page.inner_text("body") or "")[:3000]
                if any(hint in body for hint in self._LOGIN_WALL_HINTS):
                    raise BrowserFlowError("login_expired", "快手作品管理页要求重新登录，请到「我的-平台账号」重新扫码")
                raise BrowserFlowError("selector_drift", "快手作品管理页未识别到任何作品行（页面结构可能变化）")
            return rows
        finally:
            page.close()


_WORK_ROWS_JS = """() => {
    const STATUS = ["已发布", "审核中", "未通过", "待发布"];
    const hasStatus = (t) => STATUS.some((s) => t.includes(s));
    const hasDate = (t) => /\\d{4}-\\d{2}-\\d{2}/.test(t);
    const out = [];
    for (const el of document.querySelectorAll("div, li, tr")) {
        const t = el.innerText || "";
        if (t.length > 600 || !hasStatus(t) || !hasDate(t)) continue;
        let hasInner = false;
        for (const c of el.querySelectorAll("div, li, tr")) {
            const ct = c.innerText || "";
            if (ct.length < t.length && hasStatus(ct) && hasDate(ct)) { hasInner = true; break; }
        }
        if (hasInner) continue;
        out.push({
            text: t.replace(/\\s+/g, " ").slice(0, 300),
            anchors: Array.from(el.querySelectorAll("a")).map((a) => a.href).slice(0, 6),
        });
        if (out.length >= 50) break;
    }
    return out;
}"""
