# 牙科经营者内参 · AI 内容中台 V1

面向口腔诊所老板和管理者的单人运营工作台。第一版包含选题池、牙科行业媒体对标研究、AI 初稿、来源与事实核查、人工审核、公众号 HTML/Markdown 导出、每日两篇调度和运营报告。

## 快速启动（Windows）

1. 安装 Python 3.10 或更新版本（建议 3.12）。
2. 双击 `启动.bat`。首次启动会建立虚拟环境、安装依赖并创建 `.env`。
3. 浏览器访问 <http://127.0.0.1:8000>。
4. 默认 `AI_MODE=mock`、`SEARCH_MODE=mock`，不调用外部模型或搜索服务。进入“对标研究”可运行 Mock 演示；演示结果会明确标记为模拟资料，不能用作真实来源。

也可先运行 `初始化环境.bat` 安装环境，再运行 `启动.bat`。Swagger 接口文档位于 <http://127.0.0.1:8000/docs>。

数据库默认保存在项目 `data/content_hub.db`，首次启动会自动建表并放入四条示例选题。请定期备份 `data/`。

## 对标研究与联网检索

在“对标研究”页面可启动牙科行业媒体和公开公众号检索，形成研究卡片后每次手动研究自动生成最多两篇待审核文章。系统每天仍自动起稿最多两篇；手动批次、手动生成选题和研究卡片单篇起稿都不占自动名额。每个命题分两路检索：先限定“好的牙”“医涯”等牙科行业媒体/公众号分析同行报道，再进行不设域名限制的全网补充搜索，用于核验事实和扩展背景；全网来源不会计入同行报道密度。卡片与来源记录会标明“对标媒体”或“全网补充”。公众号文章的搜索覆盖取决于搜索引擎收录情况，系统不会绕过登录、验证码或付费墙，也不会抓取整篇文章。结果只保存标题、链接、发布时间和短摘要；发布前需打开原文核实。标注出处不等于获得转载或改编许可。

联网检索首期使用 Tavily。先在服务商控制台创建密钥，再将 `.env.example` 复制为 `.env`，填写 `SEARCH_API_KEY` 并设置 `SEARCH_MODE=tavily`，重启服务。两个候选命题各进行一次对标媒体搜索和一次全网搜索，整轮最多 4 次 Basic 搜索、每次最多 10 条结果，并缓存相同查询 24 小时；`SEARCH_MONTHLY_CREDIT_LIMIT` 是本地调用上限。Tavily 当前免费计划列出每月 1,000 个 API credits（无需信用卡），按量价格为 $0.008/credit；Basic 搜索每次 1 credit。请以[官方价格页](https://www.tavily.com/pricing)和账户用量页面为准。

搜索失败、缺少密钥或检索结果不足时，后台会显示失败/检索不足，不会冒充最新资讯；运营者可手动补充公开来源，再从研究卡片生成。公众号文章是否收录、摘要长度和发布时间字段由搜索引擎决定，无法保证完整覆盖。研究起稿不会自动发布公众号。

## 启用 OpenAI 兼容接口

编辑项目根目录 `.env`：

```dotenv
AI_MODE=openai
AI_BASE_URL=https://你的服务地址/v1
AI_API_KEY=你的密钥
AI_MODEL=你的模型名
```

重启服务后，新生成的文章会调用 `POST {AI_BASE_URL}/chat/completions`。模型费用按服务商计价；先用小批量验证。API 密钥仅保存在本机 `.env`，不要提交到代码仓库。已有文章不会自动重写。

## 内容工作流

1. 在选题管理中新增选题，写清栏目与文章角度。
2. 从选题生成初稿，或在总览中运行“生成今日两篇”。定时任务每天按 `.env` 的时区和时间处理两条优先选题。
3. 在文章审核中修改标题、摘要、正文，并补充可访问的来源链接、发布机构、日期和核查备注。
4. 人工核对引用、数字、政策时效和专业判断后，将事实核查状态标为“已核实”。
5. 审核通过后下载 HTML 或 Markdown 文件，再人工导入微信公众号后台。
6. 公众号后台发布后，可从运营报告查看生产与审核数据；阅读、分享等数据暂时由运营者手工回填/汇总。

**Mock 文章只展示选题、研究卡片与来源元数据，不是文章初稿。** 真实文章生成需在 `.env` 设置 `AI_MODE=openai` 并配置可用的模型密钥。生成规则集中在 `app/prompts/content_writer_skill.md`：先筛选材料相关性，再按证据选择结构，正文保留读者需要的内容，不把研究卡片字段和编辑清单贴进稿件。模型还会回传实际采用的来源编号，系统只把这些来源挂到文章，减少人工剔除无关链接。即使使用真实模型，也要由人核查来源和专业结论。

## 公众号接入边界

本版本没有调用微信公众号草稿或发布接口。未认证账号的能力与认证状态、账号类型及平台权限有关，不能假设草稿箱 API 可用。当前的 HTML 导出供运营者人工复制/导入。完成认证并确认公众号后台实际权限后，再单独适配官方草稿接口和素材上传流程；任何 API 适配仍保留人工审核闸门。

## 配置项

| 变量 | 默认值 | 用途 |
|---|---|---|
| `AI_MODE` | `mock` | `mock` 或 `openai` |
| `AI_BASE_URL` | `https://api.openai.com/v1` | OpenAI 兼容服务根地址 |
| `AI_API_KEY` | 空 | 模型密钥 |
| `AI_MODEL` | `gpt-4o-mini` | 日常快模型（检索分析、To C 快写、合规复核等） |
| `AI_MODEL_PRO` | 空 | 可选强模型（To B 深度长文与定向返修；留空自动沿用 `AI_MODEL`） |
| `DEFAULT_WRITING_STYLE` | `industry_deep` | 默认商业文体（`industry_deep` / `clinic_math` / `decision_pitfalls` / `policy_digest`） |
| `DEFAULT_LAYOUT_THEME` | `dental_teal` | 默认排版主题（`dental_teal` / `biz_obsidian` / `editorial_minimal`） |
| `IMAGE_API_ENABLED` | `false` | 是否启用外部 AI 生图（OpenAI 兼容 `/images/generations`） |
| `IMAGE_API_BASE_URL` / `IMAGE_API_KEY` / `IMAGE_MODEL` / `IMAGE_SIZE` | 见 `.env.example` | 外部生图接口配置；关闭时使用内置零费用本地信息卡 |
| `SEARCH_MODE` | `mock` | `mock` 演示或 `tavily` 联网检索 |
| `SEARCH_PROVIDER` | `tavily` | 搜索服务标识，便于后续替换 |
| `SEARCH_API_URL` | Tavily 搜索地址 | 搜索 API 地址 |
| `SEARCH_API_KEY` | 空 | 搜索服务密钥 |
| `SEARCH_TIMEOUT_SECONDS` | `35` | 搜索 API 超时时间（秒） |
| `SEARCH_MAX_RESULTS` | `8` | 每次查询最多保留的结果条数（程序上限 10） |
| `SEARCH_MAX_QUERIES_PER_RUN` | `4` | 每次研究任务的查询上限 |
| `SEARCH_MONTHLY_CREDIT_LIMIT` | `200` | 本地月度搜索额度上限 |
| `SEARCH_WINDOW_DAYS` | `30` | 近期搜索日期范围 |
| `WECHAT_ENABLED` | `false` | 是否启用公众号草稿箱 API（需已微信认证账号 + IP 白名单） |
| `WECHAT_APP_ID` / `WECHAT_APP_SECRET` | 空 | 公众号接口凭证 |
| `WECHAT_AUTHOR` | `牙科经营者内参` | 草稿默认作者 |
| `WECHAT_DEFAULT_THUMB_MEDIA_ID` | 空 | 草稿封面图永久素材 ID |
| `DATABASE_URL` | `sqlite:///./data/content_hub.db` | SQLAlchemy 数据库连接 |
| `SCHEDULER_ENABLED` | `true` | 是否启用每日调度 |
| `DAILY_RUN_HOUR` / `DAILY_RUN_MINUTE` | `7` / `0` | 每日运行时间 |
| `TIMEZONE` | `Asia/Shanghai` | 调度时区 |

## 测试

```powershell
py -m pip install -r requirements.txt
py -m pytest -q
```

## 目录结构

```text
app/                 FastAPI、SQLite 模型、AI 服务和静态管理页
  static/            中文 Web 管理后台
tests/               审核流程、导出和报告测试
docs/                部署与数据说明
data/                SQLite 数据库（运行时生成，不纳入版本管理）
.env.example         配置模板
启动.bat             Windows 一键启动
Dockerfile           Linux 容器镜像
docker-compose.yml   Linux 单机部署示例
```

后续扩展资源库、社群、登录权限、多账号和发布接口时，建议先增加迁移工具与备份策略，再评估将 SQLite 迁移至 PostgreSQL。
