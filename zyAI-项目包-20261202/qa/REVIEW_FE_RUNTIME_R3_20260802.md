# TKT-AI-101-FE 三宽运行证据独立复核

## 唯一结论：REVISE

唯一缺陷：测量脚本报告`scrollWidth == clientWidth`，但原始截图仍出现材料性可见裁切；页面的`overflow-x: clip`把溢出隐藏后，数值相等不能代表内容完整可读。

- `create-375.png`：创作要求、规则/身份/知识库长名称及创建后任务正文右侧被明显切断。
- `task-partial-375.png`：任务正文、失败原因等多行在右缘截断并丢失字符。
- `task-partial-428.png`：任务正文与失败原因仍在右缘截断；390档能正常换行，证明三档表现不一致。
- 最小修订：修复create/task内部元素的`min-width`、换行或容器布局，使375/390/428三档长连续文本均完整可读；重新生成六组截图与测量。不得仅依赖`overflow-x: clip`、隐藏横向滚动或调整测量脚本。

## 已接受证据

- 报告与JSON可读取；六张截图SHA均与报告一致。
- JSON确实包含create与partial task各375/390/428三档，六组document/main数值均scroll==client、固定底栏0；partial内部溢出节点0、恢复按钮44px。
- 截图显示真实“创建矩阵日更任务”和`partial`任务#1页面，包含真实本地API返回的规则版本、身份版本、知识库revision、任务状态、失败步骤和检查点文案，不是设计原型。
- `frontend/src/api/contentMarketing.ts`不存在`/packages`接线；未提前消费PACKAGE-READ。
- `pnpm-lock.yaml` SHA=`1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C`；`uv.lock` SHA=`7FE3F3B8D5192B213E79050E796C7FF59D05DD1300AE1CDFAF45B9A28129DDAA`，与冻结值一致。
- 5173/8000当前无监听；一次性SQLite仅记录为停止状态的本地测试环境残留，不是生产数据库或生产数据。

## 独立命令

`backend/.venv/Scripts/python.exe qa/test_fe_runtime_evidence.py`

实际：`FE runtime evidence metadata: 6 screenshots and 6 measurements verified`。该命令只证明材料完整与数值一致；最终REVISE来自六张原图的人工可读性复核。
