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
    click_first,
    dump_failure,
    find_first,
    has_any,
    upload_file,
    wait_first,
    wait_progress_settled,
)
from app.services.browser.stealth import human_sleep, human_type

# ⚠ 选择器对应 2026-12 抖音创作者后台；平台改版时先跑 kind=recheck + 失败截图定位漂移点
SELECTORS = {
    "qr_frames": ["iframe"],  # 登录 QR 在 sec-login iframe 内，逐 frame 探测
    "qr_elements": [
        "img[class*='qrcode']",
        "img[alt*='二维码']",
        "div[class*='qrcode'] img",
        "canvas[class*='qrcode']",
    ],
    "scan_tab": ["text=扫码登录", "div[class*='login-tab']:has-text('扫码')"],
    "scanned_hint": ["text=已扫描", "text=请在手机上确认", "text=扫码成功"],
    "captcha": [
        "div[class*='verify' i]",
        "div[class*='captcha' i]",
        "text=拖动滑块",
        "text=安全验证",
    ],
    "file_input": ["input[type='file'][accept*='video']", "input[type='file']"],
    "upload_done": [
        # 2026-12-10 实跑定罪：抖音新版把编辑表单内联在上传页（单页布局），
        # 旧版"重新编辑/视频上传完成"信号永不再现 → 420s 空等误报 upload_timeout。
        # 新判据=表单分区标题出现（仅编辑态可见，空上传页没有）。
        "text=发布设置",
        "text=基础信息",
        "text=重新编辑",
        "div[class*='upload-complete']",
        "text=视频上传完成",
    ],
    "title_input": [
        "input[placeholder*='作品标题']",
        "input[placeholder*='标题']",
        "div[contenteditable='true'][data-placeholder*='标题']",
    ],
    "desc_editor": [
        "div.zone-container[contenteditable='true']",
        "div[contenteditable='true'][data-e2e='content-editor']",
        "div[contenteditable='true']",
    ],
    "cover_btn": ["text=更换封面", "text=封面设置", "div[class*='cover'] >> text=更换"],
    "cover_upload_input": ["div[class*='cover-modal'] input[type='file']", "input[type='file']"],
    "publish_btn": [
        # 2026-12-10 dump 定罪：导航"作品发布"下拉触发器也是 <button>，
        # 旧 has-text 候选会先命中它（只弹菜单不发布）。真按钮文本恰为"发布"。
        "button:text-is('发布')",
        "button:has-text('发布'):not(:has-text('定时')):not(:has-text('作品发布'))",
        "div[class*='btn-publish']",
    ],
    "publish_success": ["text=发布成功", "text=作品发布成功", ".semi-toast:has-text('发布')"],
    "avatar_entry": [
        "[data-e2e='user-info-avatar']",
        "div[class*='user-info'] img",
        "img[class*='avatar']",
    ],
    "nickname": [
        "[data-e2e='user-info'] div[class*='name']",
        "div[class*='user-name']",
        "div[class*='nickname']",
    ],
    "video_card_link": ["a[href*='/video/']"],
    "logged_in_url_probe": "https://creator.douyin.com/creator-micro/home",
    "manage_url": "https://creator.douyin.com/creator-micro/content/manage",
}

_AWEME_ID_RE = re.compile(r"/video/(\d+)")


class DouyinPublisher(BrowserPublisher):
    platform = "douyin"
    login_url = "https://creator.douyin.com/creator-micro/content/upload"
    upload_url = "https://creator.douyin.com/creator-micro/content/upload"
    manage_url = SELECTORS["manage_url"]
    flow_version = 1

    # ---------- 登录 ----------
    def open_login_page(self, page: Any) -> None:
        page.goto(self.login_url, wait_until="domcontentloaded")
        # 未登录会跳转 login.douyin.com；若有"扫码登录"页签先切过去
        tab = find_first(page, SELECTORS["scan_tab"], per_timeout_ms=2500)
        if tab is not None:
            tab.click()
            human_sleep()

    def _qr_locator(self, page: Any) -> Any | None:
        # 先主文档，再逐个 iframe（sec-login 跨域 iframe）
        loc = find_first(page, SELECTORS["qr_elements"], per_timeout_ms=1000)
        if loc is not None:
            return loc
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            try:
                loc = find_first(frame, SELECTORS["qr_elements"], per_timeout_ms=1000)
                if loc is not None:
                    return loc
            except Exception:
                continue
        return None

    def capture_qr(self, page: Any) -> bytes | None:
        loc = self._qr_locator(page)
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
        cookies = {c["name"] for c in ctx.cookies("https://www.douyin.com")}
        if "sessionid" not in cookies and "sessionid_tcc" not in cookies:
            return LoginCheck(False, "no_session_cookie")
        page = ctx.new_page()
        try:
            page.goto(
                SELECTORS["logged_in_url_probe"],
                wait_until="domcontentloaded",
                timeout=30000,
            )
            # 创作后台是客户端跳转把失效会话踢去 login：先静置再读 URL，避免抢跑
            human_sleep(2.0, 3.0)
            if "login" in page.url.lower():
                return LoginCheck(False, "redirected_to_login")
            # 未被重定向 = 会话有效，这是硬判据；头像只是软佐证。
            # 旧版把头像当硬判据（3 选择器各等 6s）：后台标签页 SPA 渲染慢时
            # 把已登录 profile 误判为未登录，扫码流程苦等永不出现在页面上的二维码
            # （2026-12-09 实跑事故，见 browser-jobs/login-login-8 result.json）。
            if has_any(page, SELECTORS["avatar_entry"], per_timeout_ms=1500):
                return LoginCheck(True)
            return LoginCheck(True, "url_probe_ok_avatar_soft_miss")
        finally:
            page.close()

    def profile_info(self, ctx: Any) -> ProfileInfo:
        page = ctx.new_page()
        try:
            page.goto(SELECTORS["logged_in_url_probe"], wait_until="domcontentloaded")
            human_sleep(1.0, 2.0)
            nickname = ""
            nick = find_first(page, SELECTORS["nickname"], per_timeout_ms=3000)
            if nick is not None:
                nickname = clean_title(nick.inner_text())
            uid = ""
            avatar = ""
            av = find_first(page, SELECTORS["avatar_entry"], per_timeout_ms=2000)
            if av is not None:
                avatar = av.get_attribute("src") or ""
            # uid 尽力而为：个人主页链接中的 sec_uid
            link = find_first(page, ["a[href*='/user/MS4']"], per_timeout_ms=1500)
            if link is not None:
                href = link.get_attribute("href") or ""
                m = re.search(r"/user/([^/?#]+)", href)
                uid = m.group(1) if m else ""
            return ProfileInfo(platform_uid=uid, nickname=nickname, avatar=avatar)
        finally:
            page.close()

    # ---------- 发布 ----------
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
            if "login" in page.url:
                raise BrowserFlowError("login_expired", "抖音登录态已失效，需重新扫码")
            if self.captcha_detected(page):
                raise BrowserFlowError("captcha", "抖音触发安全验证，请人工在浏览器中处理一次")
            upload_file(page, SELECTORS["file_input"], video_path)

            # 大文件上传给足时间（executor 外层还有总超时）
            wait_progress_settled(page, SELECTORS["upload_done"], timeout_s=420)
            human_sleep(1.0, 2.0)

            # 新 UI 上传完弹"发文助手"（Hi,我是发文助手…/完成），悬浮层吞下方点击
            assistant = find_first(page, ["button:has-text('完成')"], per_timeout_ms=1500)
            if assistant is not None:
                try:
                    assistant.click(timeout=3000)
                except Exception:
                    pass
                human_sleep(0.4, 0.9)

            title_loc = wait_first(page, SELECTORS["title_input"], timeout_ms=20000)
            human_type(title_loc, title)
            human_sleep()

            desc_loc = find_first(page, SELECTORS["desc_editor"], per_timeout_ms=4000)
            if desc_loc is not None:
                caption = " ".join(
                    t if t.startswith("#") else f"#{t}" for t in hashtags
                )
                if caption:
                    desc_loc.click()
                    human_sleep(0.3, 0.7)
                    page.keyboard.type(" " + caption + " ", delay=90)

            # 自定义封面尽力而为，失败不阻断（平台默认首帧）
            try:
                cover_btn = find_first(page, SELECTORS["cover_btn"], per_timeout_ms=2500)
                if cover_btn is not None:
                    cover_btn.click()
                    human_sleep(0.8, 1.5)
                    cover_input = find_first(
                        page, SELECTORS["cover_upload_input"], per_timeout_ms=2500
                    )
                    if cover_input is not None:
                        cover_input.set_input_files(cover_path)
                        human_sleep(1.0, 2.0)
                        confirm = find_first(
                            page, ["text=确定", "button:has-text('保存')"], per_timeout_ms=2000
                        )
                        if confirm is not None:
                            confirm.click()
            except Exception:
                pass

            # 自主声明（2026-12 新 UI 必填项之一）：AI 生成内容选带"AI"的选项；
            # 选项是懒渲染的（点开面板才在 DOM 里），找不到就 Esc 收面板——
            # 留着展开的面板会吞掉发布按钮的点击。
            try:
                declare = find_first(page, ["text=请选择自主声明"], per_timeout_ms=1500)
                if declare is not None:
                    declare.click(timeout=4000)
                    human_sleep(0.5, 1.0)
                    opt = find_first(
                        page,
                        [
                            "li:has-text('AI')",
                            "[role='option']:has-text('AI')",
                            "[class*='option']:has-text('AI')",
                            "text=AI生成",
                        ],
                        per_timeout_ms=2000,
                    )
                    if opt is not None:
                        opt.click(timeout=4000)
                    else:
                        page.keyboard.press("Escape")
                    human_sleep(0.3, 0.7)
            except Exception:
                pass

            click_first(page, SELECTORS["publish_btn"], timeout_ms=15000)
            self._wait_publish_result(page)

            video_id, video_url = self._latest_video(ctx, title)
            outcome = PublishOutcome(video_id=video_id, video_url=video_url)
            if not video_url and not video_id:
                dump_failure(page, self.job_dir, "publish_landing")
            return outcome
        except BrowserFlowError as exc:
            if exc.screenshot is None and self.job_dir is not None:
                rel_png, rel_html = dump_failure(page, self.job_dir, "publish")
                exc.screenshot, exc.page_dump = rel_png, rel_html
            raise
        finally:
            page.close()

    def _wait_publish_result(self, page: Any) -> None:
        """点发布后的确认轮询。2026-12-10 实跑双重定罪：
        ① 新版抖音点"发布"会弹"自主声明"二次确认层，不选不确认真正不落架——
          旧判据含 textarea 兜底，而表单正文本身就是 textarea，点击瞬间即误判成功，
          记录被标 published 但作品根本没出现（本次靠用户人工点了声明层才发出）。
        ② 因此这里：成功信号只认 toast 文案或跳转管理页；声明层出现则自动选
          含"AI/人工智能"的选项并确认；结构不认识就留截图报 selector_drift（不盲目重试）。
        """
        import time as _time

        from app.services.browser.helpers import dump_failure

        deadline = _time.monotonic() + 90
        declared = False
        while _time.monotonic() < deadline:
            if has_any(page, SELECTORS["publish_success"], per_timeout_ms=600):
                return
            if "/content/manage" in page.url:
                return
            dialog = find_first(page, ["[role='dialog']", "div[class*='modal']"], per_timeout_ms=600)
            if dialog is not None:
                try:
                    dtext = dialog.inner_text(timeout=3000)
                except Exception:
                    dtext = ""
                if "声明" in dtext and not declared:
                    try:
                        opt = find_first(
                            dialog,
                            [
                                "li:has-text('AI')",
                                "[role='option']:has-text('AI')",
                                ":text('AI生成')",
                                ":text('人工智能')",
                            ],
                            per_timeout_ms=2500,
                        )
                        if opt is not None:
                            opt.click(timeout=4000)
                            human_sleep(0.4, 0.9)
                        ok = find_first(
                            dialog,
                            ["button:has-text('确定')", "button:has-text('确认')", "button:has-text('完成')"],
                            per_timeout_ms=2000,
                        )
                        if ok is not None:
                            ok.click(timeout=4000)
                            declared = True
                            continue
                    except Exception:
                        pass
                    if not declared:
                        if self.job_dir is not None:
                            dump_failure(page, self.job_dir, "declare_dialog")
                        raise BrowserFlowError(
                            "selector_drift",
                            "自主声明确认层出现但选项/按钮未能识别，截图已存 declare_dialog.png",
                        )
            _time.sleep(1.0)
        if self.job_dir is not None:
            dump_failure(page, self.job_dir, "publish_landing_timeout")
        raise BrowserFlowError(
            "selector_drift", "点击发布后 90s 无成功信号且无已知弹窗，截图已存，待适配"
        )

    # ---------- 内容管理数据源 ----------

    def _open_manage_page(self, ctx: Any, sink: list) -> Any:
        """打开内容管理页并把 work_list 接口的 aweme_list 追加进 sink。

        2026-12-10 dump 定罪：新版管理页 0 个 <a>（JS 导航），
        video_card_link/DOM 行解析双双失效，改为直吃列表接口 JSON：
        每项含 aweme_id / desc·item_title / create_time / statistics{play,digg,comment,share}。
        """
        page = ctx.new_page()

        def on_resp(resp: Any) -> None:
            try:
                if "work_list" not in resp.url or resp.status != 200:
                    return
                items = (resp.json() or {}).get("aweme_list") or []
            except Exception:
                return
            if items:
                sink.extend(items)

        page.on("response", on_resp)
        return page

    def _latest_video(self, ctx: Any, title: str = "") -> tuple[str, str]:
        """发布落地：优先标题匹配 work_list 最新项；接口缓存滞后则重刷轮询 40s。

        必须验标题——刚点完发布就抓列表时，新作品可能还没进接口结果，
        盲目取"最新一行"会把账号里的旧视频 id 当成本次发布写进记录（假链接）。
        """
        import time as _time

        want = clean_title(title)
        rows: list[dict] = []
        page = self._open_manage_page(ctx, rows)
        try:
            deadline = _time.time() + 40
            while _time.time() < deadline:
                rows.clear()
                try:
                    page.goto(self.manage_url, wait_until="domcontentloaded")
                except Exception:
                    pass
                settle = _time.time() + 10
                while _time.time() < settle and not rows:
                    _time.sleep(0.5)
                if rows:
                    for r in rows:
                        d = clean_title(str(r.get("item_title") or r.get("desc") or ""))
                        aid = str(r.get("aweme_id") or r.get("item_id") or "")
                        if aid and want and d and (want in d or d.startswith(want[:10])):
                            return aid, f"https://www.douyin.com/video/{aid}"
                    top = max(rows, key=lambda r: int(r.get("create_time") or 0))
                    aid = str(top.get("aweme_id") or top.get("item_id") or "")
                    ct = int(top.get("create_time") or 0)
                    # 无标题可匹配时，只认"一小时内新增"的条目，避免抓旧视频假链接
                    if aid and _time.time() - ct < 3600:
                        return aid, f"https://www.douyin.com/video/{aid}"
                _time.sleep(2.0)
            return "", ""
        finally:
            page.close()

    # ---------- 回采 ----------
    def collect_dm_stats(self, ctx: Any) -> dict[str, Any] | None:
        """抖音私信会话列表走 IM 长连接（探针实证），HTTP 侧只有未读总数可用。"""
        page = ctx.new_page()
        try:
            with page.expect_response(
                lambda resp: "user_message/unread_count" in resp.url and resp.status == 200,
                timeout=20000,
            ) as info:
                page.goto(
                    "https://creator.douyin.com/creator-micro/interaction/message",
                    wait_until="domcontentloaded",
                )
            body = info.value.json()
            return {
                "kind": "unread",
                "value": int(body.get("total_count") or body.get("count") or 0),
            }
        except Exception:
            return None
        finally:
            page.close()

    def collect_metrics(self, ctx: Any) -> list[MetricsRow]:
        """首选 work_list 接口（statistics 列全量）；接口没吃到再退旧 DOM 解析。"""
        import time as _time

        check = self.logged_in(ctx)
        if not check.logged_in:
            raise BrowserFlowError("login_expired", f"抖音登录态失效：{check.reason or '未知原因'}")

        rows_api: list[dict] = []
        page = self._open_manage_page(ctx, rows_api)
        out: list[MetricsRow] = []
        try:
            page.goto(self.manage_url, wait_until="domcontentloaded")
            settle = _time.time() + 12
            while _time.time() < settle and not rows_api:
                _time.sleep(0.4)
                # 2026-12-11 实跑教训：同步 Playwright 只在 API 调用期间派发 response
                # 事件，裸 sleep 永远收不到——用 title() 把事件队列转起来
                try:
                    page.title()
                except Exception:
                    break
        finally:
            page.close()
        for r in rows_api[:50]:
            st = r.get("statistics") or {}
            out.append(
                MetricsRow(
                    platform_video_id=str(r.get("aweme_id") or r.get("item_id") or ""),
                    title=clean_title(str(r.get("item_title") or r.get("desc") or ""))[:200],
                    views=int(st.get("play_count") or 0),
                    likes=int(st.get("digg_count") or 0),
                    comments=int(st.get("comment_count") or 0),
                    shares=int(st.get("share_count") or 0),
                )
            )
        if out:
            return out

        page = ctx.new_page()
        rows: list[MetricsRow] = []
        try:
            page.goto(self.manage_url, wait_until="domcontentloaded")
            human_sleep(2.5, 4.0)
            items = page.locator("div[class*='table-row'], tr[class*='row']").all()
            for item in items[:50]:
                try:
                    link = item.locator("a[href*='/video/']").first
                    try:
                        href = link.get_attribute("href") or ""
                    except Exception:
                        continue
                    if not href:
                        continue
                    text = item.inner_text()
                    numbers = [to_number(m) for m in re.findall(
                        r"[\d.,]+\s*(?:万|w)?", text.split("\n", 1)[-1]
                    )]
                    m = _AWEME_ID_RE.search(href)
                    rows.append(
                        MetricsRow(
                            platform_video_id=m.group(1) if m else "",
                            title=clean_title(text.split("\n", 1)[0])[:200],
                            # 管理页列顺序：播放/点赞/评论/分享（与后台表头一致）
                            views=numbers[0] if len(numbers) > 0 else 0,
                            likes=numbers[1] if len(numbers) > 1 else 0,
                            comments=numbers[2] if len(numbers) > 2 else 0,
                            shares=numbers[3] if len(numbers) > 3 else 0,
                        )
                    )
                except Exception:
                    continue
            return rows
        finally:
            page.close()
