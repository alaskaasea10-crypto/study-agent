# 学伴 Study Agent

面向大学生的主动服务型学习 AI Agent。它不是等待提问的聊天机器人，而是持续读取考试倒计时、学习计划、学习备忘录和用户反馈，在合适的时间给出当前最值得完成的一项行动，并根据执行结果重新规划。

## 一句话创新点

学伴通过“状态感知、优先级决策、行动执行、反馈调整、记忆更新”的闭环，把静态学习计划变成会随学生状态持续变化的主动学习服务。

## 核心价值

大学生通常不是缺少学习资料，而是难以持续回答三个问题：现在先做什么、时间不够时怎么调整、今天的卡点如何影响明天。学伴将这些判断集中到同一个 Agent 决策闭环中：

- 根据课程、考试日期和每日时间生成分阶段学习计划。
- 结合昨日未完成任务、高频薄弱点和当前教材选择唯一优先行动。
- 接收“已完成”“时间不够”“仍有困难”等反馈并立即调整。
- 将调整同步到学习计划、记忆中心和下一条主动提醒。
- 在早上、午餐、下午、晚餐和晚上按大学生日常节奏提供服务。

## Agent 执行架构

```mermaid
flowchart LR
    A[用户画像与考试倒计时] --> E[共享优先级决策器]
    B[学习计划与教材章节] --> E
    C[学习备忘录与薄弱点] --> E
    D[当前时间与行动反馈] --> E
    E --> F[今日唯一行动]
    F --> G[完成 / 时间不足 / 仍有困难]
    G --> H[更新计划、记忆与提醒]
    H --> E
```

共享决策器会比较以下候选信号，并让学习计划、今日行动和主动提醒读取同一结果：

1. 用户刚刚提交的困难或时间反馈。
2. 昨日设定的最高优先级任务。
3. 昨日未完成任务和具体卡点。
4. 连续积压任务和高频薄弱点。
5. 用户画像中的自评薄弱点。
6. 今日计划和当前教材章节。

## 主要功能

### 今日行动

首页只突出当前最重要的一项任务。用户反馈后，Agent 会推进下一项、压缩为 15-25 分钟版本，或切换为基础补强任务。

### 学习计划

根据考试倒计时自动划分基础巩固、专题突破、冲刺复盘和考前轻量复盘。不同学科使用不同任务策略，并支持逐日编辑。

### 学习备忘录

记录今日完成任务、未完成任务和薄弱项。这些内容会成为第二天计划和主动提醒的直接依据。

### 记忆中心

展示学习画像、薄弱点排行、最近记录和近 7 天趋势，包括核心行动完成率、延期任务、Agent 主动调整次数和连续记录天数。

### 主动提醒

按照大学生日常时间轴生成早上学习、午餐午休、下午学习、晚餐休息和晚上复盘提醒。休息时段不会安排高强度任务。

### 教材中心

支持本地教材目录、Open Library 公开图书元数据和用户上传的 TXT 教材目录。系统只读取公开元数据或章节目录，不下载受版权保护的教材正文。

## 项目结构

```text
.
├── app.py                         # 唯一 Streamlit 入口
├── study_agent/
│   ├── agents/
│   │   ├── planner.py             # 分阶段学习计划
│   │   ├── priority_engine.py     # 共享学习优先级决策器
│   │   ├── summary_agent.py       # 学习备忘录
│   │   └── today_action.py        # 今日行动与反馈闭环
│   ├── api/llm_client.py          # OpenAI 兼容模型接口
│   ├── memory/                    # 会话记忆、画像和趋势统计
│   ├── scheduler/                 # 主动提醒时间轴
│   ├── textbook/                  # 教材目录与 Open Library
│   ├── dictionary/                # 在线词典与生词复习服务
│   ├── prompts/                   # 模型提示模板
│   └── utils/                     # 时间与结构化数据工具
├── data/
│   ├── memory.example.json        # 脱敏演示种子
│   └── textbook_catalog.json      # 离线教材目录
├── tests/                         # 自动化测试
├── tools/smoke_check.py           # 核心流程检查
├── requirements.txt
├── requirements-dev.txt
└── runtime.txt
```

## 本地运行

推荐使用 Python 3.11。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
streamlit run app.py
```

浏览器打开 `http://localhost:8501`。

## 模型配置

项目采用“远程模型增强 + 本地规则兜底”的混合方式。没有 API Key 时，计划、决策、记忆和提醒仍可完整运行；配置 OpenAI 兼容接口后，可增强学习计划的语言生成。

```bash
cp .env.example .env
```

可配置：

```text
OPENAI_API_KEY=
OPENAI_BASE_URL=https://api.openai.com/v1
STUDY_AGENT_MODEL=gpt-4.1-mini
```

不要把 `.env` 或任何真实密钥提交到 GitHub。

## 测试

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q tests
python tools/smoke_check.py
```

当前自动化测试覆盖计划递进、学科任务差异、备忘录联动、共享优先级决策、反馈调整、提醒时间轴、教材匹配和在线数据失败兜底。

## Streamlit Cloud 部署

1. 将仓库推送到 GitHub。
2. 在 Streamlit Community Cloud 中创建应用。
3. Main file path 设置为 `app.py`。
4. Python 版本由 `runtime.txt` 指定为 3.11。
5. 如需远程模型，在 Cloud Secrets 中配置环境变量，不要写入源码。

每个访问会话会创建独立的临时记忆文件，并从 `data/memory.example.json` 初始化，避免公开 Demo 中不同访问者互相看到学习记录。

## 数据与隐私

- GitHub 只提交脱敏演示数据，不提交真实学习记录。
- `.env`、本地记忆文件和 Streamlit Secrets 均已加入忽略规则。
- Open Library 仅用于查询公开图书元数据。
- 用户上传功能只读取 TXT 章节目录，不解析教材全文。
- 当前比赛 Demo 使用会话级临时存储；正式产品需要接入账号体系和持久化云存储。

## HarmonyOS 复赛落地规划

初赛版本使用 Streamlit 验证 Agent 的决策、记忆和反馈闭环。若进入复赛，计划将核心服务封装为小艺 Agent/Skill，并结合 HarmonyOS 通知、日历、实况窗和跨设备接续能力，实现手机端记录、平板端执行和多设备主动提醒。该规划不影响当前 Web Demo 的运行。

## 当前边界

- 主动提醒目前在应用内按时间上下文生成，尚未调用系统级推送。
- 公开 Demo 的会话记忆不会作为正式账号数据长期保存。
- 外部图书和词典服务不可用时会友好降级，核心学习闭环不依赖外部网络。

## 比赛材料

初赛提交项和发布前检查记录在 [docs/competition_submission_checklist.md](docs/competition_submission_checklist.md)。
