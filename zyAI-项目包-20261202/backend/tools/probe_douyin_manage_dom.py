import re

html = open(".local/browser-jobs/publish-4/screenshots/publish_landing.html", encoding="utf-8").read()
p = html.find("看我爆改")
seg = html[max(0, p - 4000) : p + 300]

attr_pat = r"((?:item_id|itemId|aweme|vid|video_id|data-[a-z_-]+))[=]\"([^\"]{3,60})\""
print("行属性线索:", re.findall(attr_pat, seg)[:15])
print("19位数字:", re.findall(r"\b\d{17,20}\b", html)[:10])

classes = [c for c in re.findall(r'class="([^"]*)"', seg) if any(k in c for k in ("row", "cell", "content", "title", "time", "item"))]
print("相关class:", classes[:15])

# 标题元素的祖先链上有没有 id 类属性
q = html.find("2026年02月22日", p - 200, p + 2000)
print("行区间片段属性:", re.findall(attr_pat, html[p - 200 : q + 200])[:10])
