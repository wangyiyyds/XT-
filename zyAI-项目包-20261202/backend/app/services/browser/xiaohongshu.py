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
    upload_file,
    wait_first,
    wait_progress_settled,
)
from app.services.browser.stealth import human_sleep, human_type

# 小红书特点：登录页 QR 60s 过期（需点"更新二维码"）；发布链路可能弹滑块——
# 检测到即 abort（captcha），绝不自动拖动（自动过滑块是升风控行为，账号比功能值钱）。
SELECTORS = {
    # 2026-12-09 登录页只读探针实锤：默认是"短信登录"卡片，页面无"扫码登录"文字/role=tab；
    # 切换入口=卡片右上角的小二维码图标（class 含 qrcode/code-img 的装饰元素）。
    "qr_toggle": [
        "div[class*='qrcode' i]:not(canvas):not(img)",
        "i[class*='qrcode' i]",
        "span[class*='qrcode' i]",
        "svg[class*='qrcode' i]",
        "[class*='code-img']",
        "[class*='switch' i][class*='qr' i]",
    ],
    "qr_elements": [
        "img.qrcode",
        "img[class*='qrcode' i]",
        "div[class*='qrcode'] img",
        "div[class*='qrcode'] canvas",
        "img[alt*='二维码']",
        "canvas",
    ],
    "qr_expired_mask": ["text=已失效", "text=过期", "text=刷新二维码"],
    "qr_refresh_btn": ["text=更新二维码", "text=刷新二维码", "text=点击刷新"],
    "scanned_hint": ["text=已扫描", "text=请在手机确认", "text=扫码成功"],
    "captcha": [
        "div[class*='verify' i]",
        "div[id*='captcha' i]",
        "text=拖动滑块",
        "text=安全验证",
        "text=请输入验证码",
    ],
    # 2026-12-09 实跑 dump 定罪：上传控件是 input.upload-input，accept 为扩展名列表
    # （不含 "video" 子串！旧 accept*='video' 永不命中），编辑区根节点 #creator-publish-dom。
    "file_input": [
        "input.upload-input",
        "div.upload-container input[type='file']",
        "input[type='file']",
    ],
    # 编辑器就绪的最强判据=提交按钮出现（只存在于编辑视图；空上传态没有它）。
    # 注意 #creator-publish-dom 在空态 dump 里也存在，不能当编辑器判据。
    "upload_done": [
        "xhs-publish-btn",
        "button:text-is('发布')",
    ],
    "title_input": [
        "input[placeholder*='标题']",
        "textarea[placeholder*='标题']",
    ],
    "desc_editor": [
        "div.tiptap",
        "div[contenteditable='true'][role='textbox']",
    ],
    "publish_btn": [
        "xhs-publish-btn",
        "button:text-is('发布')",
        "#creator-publish-dom button:has-text('发布')",
    ],
    "publish_success": ["text=发布成功", "text=内容审核中", "div[class*='success-toast']"],
    "avatar_entry": ["img[class*='avatar']", "div[class*='user'] img"],
    "nickname": ["div[class*='name']", "span[class*='username']"],
    "note_link": ["a[href*='/explore/']", "a[href*='xhslink']"],
    "login_probe": "https://creator.xiaohongshu.com/creator/home",
    # 探针实证 2026-12-11：/new/note-manager 已是死路由（goto 空白 body、0 接口），
    # 作品数据改从「数据中心 → 内容分析」的 note/analyze/list 吃（侧栏 内容 > 内容分析 进入）
    "analyze_url": "https://creator.xiaohongshu.com/statistics/data-analysis",
    "manage_url": "https://creator.xiaohongshu.com/new/note-manager",
    "publish_url": "https://creator.xiaohongshu.com/publish/publish?source=official",
}

_NOTE_ID_RE = re.compile(r"/explore/([0-9a-f]+)")


class XiaohongshuPublisher(BrowserPublisher):
    platform = "xiaohongshu"
    login_url = "https://creator.xiaohongshu.com/login"
    upload_url = SELECTORS["publish_url"]
    manage_url = SELECTORS["manage_url"]
    flow_version = 1

    def open_login_page(self, page: Any) -> None:
        page.goto(self.login_url, wait_until="domcontentloaded")
        human_sleep(0.8, 1.6)
        # 默认=短信登录卡片；点右上角小二维码图标切出扫码面板。
        # 面板已出现二维码（capture_qr 探得到）就不用再切。
        if self.capture_qr(page) is None:
            toggle = find_first(page, SELECTORS["qr_toggle"], per_timeout_ms=2500)
            if toggle is not None:
                try:
                    toggle.click(timeout=4000)
                except PlaywrightTimeoutError:
                    toggle.evaluate("el => el.click()")
                human_sleep(1.2, 2.0)
                # 可能要点"同意隐私"后才出码
                agree = find_first(
                    page, ["text=同意", "button:has-text('同意')"], per_timeout_ms=1500
                )
                if agree is not None and self.capture_qr(page) is None:
                    try:
                        agree.click(timeout=3000)
                    except PlaywrightTimeoutError:
                        pass
                    human_sleep(0.8, 1.4)

    def capture_qr(self, page: Any) -> bytes | None:
        loc = find_first(page, SELECTORS["qr_elements"], per_timeout_ms=1200)
        if loc is None:
            return None
        try:
            return loc.screenshot()
        except Exception:
            return None

    def refresh_qr_if_expired(self, page: Any) -> None:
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
        names = {c["name"] for c in ctx.cookies("https://www.xiaohongshu.com")}
        if "web_session" not in names:
            return LoginCheck(False, "no_web_session")
        page = ctx.new_page()
        try:
            page.goto(SELECTORS["login_probe"], wait_until="domcontentloaded", timeout=30000)
            human_sleep(2.0, 3.0)
            if "/login" in page.url:
                return LoginCheck(False, "redirected_to_login")
            # 判据与抖音同修：未重定向=有效，页面元素只做软佐证（2026-12-09）
            if has_any(
                page, SELECTORS["avatar_entry"] + ["text=内容管理", "text=首页"],
                per_timeout_ms=1500,
            ):
                return LoginCheck(True)
            return LoginCheck(True, "url_probe_ok_home_soft_miss")
        finally:
            page.close()

    def profile_info(self, ctx: Any) -> ProfileInfo:
        page = ctx.new_page()
        try:
            page.goto(SELECTORS["login_probe"], wait_until="domcontentloaded")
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

    # 运营弹窗（2026-12-09 实跑撞上"视频可以PK封面啦"），会挡住判据轮询，动作前主动关掉
    MODAL_DISMISS = [
        "button:has-text('我知道了')",
        "div[class*='modal'] button:has-text('知道了')",
        "[class*='dialog'] [class*='close'] svg",
        "[class*='modal'] [class*='close'] svg",
        "[aria-label='关闭']",
    ]

    def _dismiss_modals(self, page: Any, rounds: int = 3) -> None:
        for _ in range(rounds):
            btn = find_first(page, self.MODAL_DISMISS, per_timeout_ms=700)
            if btn is None:
                return
            try:
                btn.click(timeout=2500)
            except Exception:
                try:
                    btn.evaluate("el => el.click()")
                except Exception:
                    return
            human_sleep(0.4, 0.9)

    def _click_publish_button(self, page: Any) -> None:
        """提交发布：小红书底部是自定义元素 <xhs-publish-btn submit-text="发布" save-text="暂存离开">，
        两个按钮渲染在其 shadow DOM 里（光 DOM dump 只有空 host）。

        踩坑史：
        - 2026-12-09：对 host 直接 click() 落在"暂存离开/发布"空隙 → 改成 host 盒子
          水平 80%/垂直 50% 坐标真鼠标点击（当时按钮靠右布局）。
        - 2026-12-10：实跑截图（browser-jobs/publish-3/screenshots/publish.png）显示
          两按钮改为**水平居中**、host 盒子上方还包着话题建议行——按比例猜点直接
          脱靶，页面纹丝不动，90s 成功判据超时误报 upload_timeout。
        结论（08:41 CDP 探针实测定罪：shadowRoot=closed）：不再猜坐标，逐层精确制导——
        ① open shadow 时 JS 量内层真按钮盒子；② Playwright 穿透选择器；
        ③ CDP pierce 进 closed shadow 拿真 BUTTON 的盒子（当前小红书实际走这层，
           且校验期按钮 disabled，须等启用）；④ 实测比例 60.6%/50% 仅作最后兜底。
        """
        host = wait_first(page, ["xhs-publish-btn"], timeout_ms=15000)
        try:
            host.scroll_into_view_if_needed()
        except Exception:
            pass
        human_sleep(0.3, 0.7)

        # ① open shadow：JS 在 shadowRoot 内按 submit-text 找到真按钮，
        #    用其视口坐标打真鼠标事件（比 JS btn.click() 更接近人工、更难被检测）
        try:
            pt = host.evaluate(
                """el => {
                    const r = el.shadowRoot;
                    if (!r) return null;
                    const want = (el.getAttribute('submit-text') || '发布').trim();
                    const btn = [...r.querySelectorAll('button,[role="button"]')]
                        .find(n => (n.textContent || '').trim() === want);
                    if (!btn) return null;
                    const b = btn.getBoundingClientRect();
                    if (!b.width || !b.height) return null;
                    return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
                }"""
            )
            if pt:
                page.mouse.move(pt["x"], pt["y"], steps=5)
                human_sleep(0.1, 0.3)
                page.mouse.click(pt["x"], pt["y"])
                return
        except Exception:
            pass

        # ② Playwright 选择器本身可穿透 open shadow：文本精确等于"发布"的按钮
        try:
            btn = host.locator("button:text-is('发布'), [role='button']:text-is('发布')").first
            if btn.count() > 0:
                btn.click(timeout=8000, delay=120)
                return
        except PlaywrightTimeoutError:
            pass
        except Exception:
            pass

        # ③ CDP 穿透 closed shadow（2026-12-10 实测定罪：小红书 shadowRoot=closed，
        #    ①②必空；host 盒 680px 宽，真红按钮中心实测在 60.6% 处，旧 80% 猜点
        #    偏出按钮 90+px——"点了没反应"其实是根本没点到。CDP getDocument
        #    (pierce=True) 能拿到 closed shadow 内 BUTTON 的 outerHTML 与盒子，
        #    且按钮在表单校验期会 disabled（submit-disabled="true"），须等启用再点。）
        pt = self._cdp_submit_point(page, want=(host.get_attribute("submit-text") or "发布"))
        if pt is not None:
            page.mouse.move(pt[0], pt[1], steps=5)
            human_sleep(0.1, 0.3)
            page.mouse.click(pt[0], pt[1])
            return

        # ④ 最后兜底：CDP 也拿不到时按实测比例猜（60.6%/50%），再退化为 host 点击
        try:
            box = host.bounding_box()
            if box and box["width"] > 60 and box["height"] > 20:
                target_x = box["x"] + box["width"] * 0.606
                target_y = box["y"] + box["height"] * 0.50
                page.mouse.move(target_x, target_y, steps=5)
                human_sleep(0.1, 0.3)
                page.mouse.click(target_x, target_y)
                return
            host.click(timeout=8000, delay=120)
        except PlaywrightTimeoutError:
            host.evaluate("el => el.click && el.click()")

    @staticmethod
    def _cdp_submit_point(page: Any, want: str, wait_s: float = 30.0) -> "tuple[float, float] | None":
        """CDP pierce 进 closed shadow，找文本恰为 want 且已启用的 BUTTON，返回视口中心。

        表单校验未过时按钮带 disabled——此时点了也白点，轮询等它启用；
        超时仍禁用返回 None（交给上层兜底 + 90s 成功判据自然报错）。
        """
        try:
            cdp = page.context.new_cdp_session(page)
        except Exception:
            return None
        try:
            deadline = time.time() + wait_s
            while time.time() < deadline:
                try:
                    doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
                except Exception:
                    return None

                def walk(node):
                    if node.get("nodeType") == 1:
                        yield node
                    for child in (node.get("children") or []) + (node.get("shadowRoots") or []):
                        yield from walk(child)

                host = next(
                    (n for n in walk(doc["root"]) if n.get("nodeName", "").lower() == "xhs-publish-btn"),
                    None,
                )
                if host is None:
                    return None
                for n in walk(host):
                    if n.get("nodeName") != "BUTTON":
                        continue
                    bid = n.get("backendNodeId")
                    try:
                        html = cdp.send("DOM.getOuterHTML", {"backendNodeId": bid})["outerHTML"]
                    except Exception:
                        continue
                    if re.sub(r"<[^>]*>", "", html).strip() != want:
                        continue
                    if "disabled" in html:
                        break  # 表单还没校验完：外层等待重试
                    try:
                        q = cdp.send("DOM.getBoxModel", {"backendNodeId": bid})["model"]["content"]
                    except Exception:
                        continue
                    return (q[0] + q[4]) / 2, (q[1] + q[5]) / 2
                time.sleep(1.0)
            return None
        finally:
            try:
                cdp.detach()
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
            if "/login" in page.url:
                raise BrowserFlowError("login_expired", "小红书登录态已失效，需重新扫码")
            if self.captcha_detected(page):
                raise BrowserFlowError("captcha", "小红书触发滑块/安全验证，请人工发布一次或稍后再试")
            self._dismiss_modals(page)
            # 发布页默认可能就在"上传视频"，也可能停在别的 tab（写文字）。
            # 先探测上传控件：已在页上就不碰 tab（2026-12-09 实跑教训：tab 本身 active，
            # 页面上还有同名重叠节点，普通 click 命中检测 30s 超时）。
            if find_first(page, SELECTORS["file_input"], per_timeout_ms=2500, state="attached") is None:
                tab = find_first(
                    page,
                    [
                        "div.creator-tab:has-text('上传视频')",
                        "div[role='tab']:has-text('视频')",
                        "text=上传视频",
                    ],
                    per_timeout_ms=4000,
                )
                if tab is not None:
                    try:
                        tab.click(timeout=6000)
                    except PlaywrightTimeoutError:
                        tab.evaluate("el => el.click()")  # 被遮/重叠时 JS 直点，绕开命中检测
                human_sleep(1.0, 2.0)
            upload_file(page, SELECTORS["file_input"], video_path)
            wait_progress_settled(page, SELECTORS["upload_done"], timeout_s=420)
            human_sleep(1.5, 2.5)
            if self.captcha_detected(page):
                raise BrowserFlowError("captcha", "小红书发布过程弹安全验证，请人工处理")
            # 上传后常弹运营浮层（PK封面等），整页遮罩会吞掉后续所有点击——先关
            self._dismiss_modals(page)

            title_loc = wait_first(page, SELECTORS["title_input"], timeout_ms=20000)
            human_type(title_loc, title[:40])  # 小红书标题硬限 40 字
            human_sleep()
            caption = " ".join(t if t.startswith("#") else f"#{t}" for t in hashtags)
            desc = find_first(page, SELECTORS["desc_editor"], per_timeout_ms=3000)
            if desc is not None:
                desc.click()
                human_sleep(0.3, 0.6)
                if title and desc == title_loc:
                    pass
                body = caption
                page.keyboard.type(body + " " if body else "", delay=90)

            # 自定义封面：小红书在上传组件上"选择封面"
            try:
                cover_btn = find_first(page, ["text=选择封面", "text=更换封面"], per_timeout_ms=2500)
                if cover_btn is not None:
                    cover_btn.click()
                    human_sleep(0.8, 1.4)
                    cin = find_first(page, ["input[type='file']"], per_timeout_ms=2000)
                    if cin is not None:
                        cin.set_input_files(cover_path)
                        ok = find_first(page, ["text=保存", "text=确定"], per_timeout_ms=2000)
                        if ok is not None:
                            ok.click()
            except Exception:
                pass

            self._dismiss_modals(page)
            self._click_publish_button(page)
            # 成功判据（2026-12-09 实跑修正）：toast 闪现极快、左侧导航叫"笔记管理"而非
            # "内容管理"；发布成功后发布页会重置回空上传态——
            # 因此"成功文案出现"或"编辑区根节点消失（页面重置）"任一成立即认定已提交。
            success_deadline = time.time() + 90
            confirmed = False
            while time.time() < success_deadline:
                if has_any(page, SELECTORS["publish_success"], per_timeout_ms=600):
                    confirmed = True
                    break
                # 提交后也可能先弹运营窗：关掉再继续判（否则遮罩让按钮"看起来"还在）
                if has_any(page, self.MODAL_DISMISS, per_timeout_ms=400):
                    self._dismiss_modals(page)
                    continue
                # 提交按钮消失 = 编辑视图被重置 = 已提交（比等 toast 稳）
                if find_first(page, SELECTORS["upload_done"], per_timeout_ms=800) is None:
                    confirmed = True
                    break
                time.sleep(2.0)
            if not confirmed:
                raise BrowserFlowError(
                    "upload_timeout", "点击发布后 90s 内未见成功迹象，请到笔记管理人工核对"
                )
            video_id, video_url = self._latest_note(ctx)
            if not video_url and self.job_dir is not None:
                dump_failure(page, self.job_dir, "publish_landing")
            return PublishOutcome(video_id=video_id, video_url=video_url)
        except BrowserFlowError as exc:
            if exc.screenshot is None and self.job_dir is not None:
                rel_png, rel_html = dump_failure(page, self.job_dir, "publish")
                exc.screenshot, exc.page_dump = rel_png, rel_html
            raise
        finally:
            page.close()

    def _latest_note(self, ctx: Any) -> tuple[str, str]:
        page = ctx.new_page()
        try:
            page.goto(self.manage_url, wait_until="domcontentloaded")
            human_sleep(2.5, 4.0)
            link = find_first(page, SELECTORS["note_link"], per_timeout_ms=10000)
            if link is None:
                return "", ""
            href = link.get_attribute("href") or ""
            m = _NOTE_ID_RE.search(href)
            return (m.group(1) if m else "", href)
        finally:
            page.close()

    def collect_dm_stats(self, ctx: Any) -> dict[str, Any] | None:
        """探针实证：通知页会调 api/im/web/v3/chats，data.chats 每项带 last_msg_time，
        data.total 为会话总数——近30天活跃会话数可精确统计。"""
        page = ctx.new_page()
        try:
            with page.expect_response(
                lambda resp: "im/web/v3/chats" in resp.url and resp.status == 200,
                timeout=25000,
            ) as info:
                page.goto("https://www.xiaohongshu.com/notification", wait_until="domcontentloaded")
            data = (info.value.json() or {}).get("data") or {}
            chats = data.get("chats") or []
            cutoff_ms = int(time.time() * 1000) - 30 * 86400 * 1000
            active = sum(1 for c in chats if int(c.get("last_msg_time") or 0) >= cutoff_ms)
            return {
                "kind": "chats_30d",
                "value": active,
                "total_chats": int(data.get("total") or len(chats)),
            }
        except Exception:
            return None
        finally:
            page.close()

    def _open_analyze_page(self, ctx: Any, sink: list) -> Any:
        """打开「数据中心 → 内容分析」页，把 note/analyze/list 的 note_infos 追加进 sink。

        探针实证 2026-12-11（.local/diag/works-deep-xiaohongshu.json）：
        GET /api/galaxy/creator/datacenter/note/analyze/list
            ?post_begin_time=&post_end_time=&type=0&page_size=10&page_num=1
        → data.note_infos[] 每项含 id / title / read_count / like_count / fav_count /
          comment_count / share_count / post_time / audit_status，data.total 为总篇数。
        页面默认给近 30 天窗口，与 collect.FRESH_DAYS 口径一致；page_size=10 时超出的旧笔记
        要靠页面翻页才会再发一次请求（同 page 多轮响应都收得进 sink）。
        """
        page = ctx.new_page()

        def on_resp(resp: Any) -> None:
            try:
                if "note/analyze/list" not in resp.url or resp.status != 200:
                    return
                items = ((resp.json() or {}).get("data") or {}).get("note_infos") or []
            except Exception:  # noqa: BLE001
                return
            if items:
                sink.extend(items)

        page.on("response", on_resp)
        return page

    def collect_metrics(self, ctx: Any) -> list[MetricsRow]:
        check = self.logged_in(ctx)
        if not check.logged_in:
            raise BrowserFlowError("login_expired", f"小红书登录态失效：{check.reason or '未知原因'}")

        # 首选接口截获（2026-12-11 实测该分支：旧 DOM 路径 9.7s 采到 0 行却报 success）
        rows_api: list[dict] = []
        page = self._open_analyze_page(ctx, rows_api)
        out: list[MetricsRow] = []
        try:
            page.goto(SELECTORS["analyze_url"], wait_until="domcontentloaded")
            settle = time.time() + 14
            while time.time() < settle and not rows_api:
                time.sleep(0.4)
                # 同步 Playwright 只在 API 调用期间派发 response 事件，裸 sleep 收不到
                try:
                    page.title()
                except Exception:  # noqa: BLE001
                    break
        finally:
            page.close()
        for r in rows_api[:50]:
            out.append(
                MetricsRow(
                    platform_video_id=str(r.get("id") or ""),
                    title=clean_title(str(r.get("title") or ""))[:200],
                    views=int(r.get("read_count") or 0),
                    likes=int(r.get("like_count") or 0),
                    comments=int(r.get("comment_count") or 0),
                    shares=int(r.get("share_count") or 0),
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
            cards = page.locator("div[class*='note-item'], div[class*='content-row'], table tr").all()
            for card in cards[:50]:
                try:
                    text = card.inner_text()
                    numbers = [to_number(n) for n in re.findall(r"[\d.,]+\s*(?:万|w)?", text)]
                    href = ""
                    link = card.locator("a[href*='/explore/']").first
                    try:
                        href = link.get_attribute("href") or ""
                    except Exception:
                        pass
                    m = _NOTE_ID_RE.search(href)
                    rows.append(
                        MetricsRow(
                            platform_video_id=m.group(1) if m else "",
                            title=clean_title(text.split("\n", 1)[0])[:200],
                            # 内容管理列顺序：浏览/点赞/收藏/评论（小红书无独立分享列）
                            views=numbers[0] if numbers else 0,
                            likes=numbers[1] if len(numbers) > 1 else 0,
                            comments=numbers[3] if len(numbers) > 3 else 0,
                            shares=0,
                        )
                    )
                except Exception:
                    continue
            if not rows:
                # 0 行必须报错（对齐 kuaishou.py:404）：以前直接 return [] 会让 collect 报
                # success、last_collect_error 留空、前端 last_synced_at 不前进——静默失败。
                # 2026-12-11 实测该分支在 active+登录有效账号上稳定命中 0 行。
                raise BrowserFlowError(
                    "selector_drift",
                    "小红书未取到笔记数据（note/analyze/list 接口与笔记管理 DOM 双双空手，页面结构可能变化）",
                )
            return rows
        finally:
            page.close()
