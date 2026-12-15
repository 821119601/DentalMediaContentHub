# API 与数据模型

接口前缀为 `/api`，交互式说明由 FastAPI 自动提供在 `/docs`。当前版本是本机单用户后台，没有登录或公网访问控制。

## 接口清单

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/health` | 健康状态、AI/搜索模式、搜索密钥状态和本地额度 |
| GET / POST | `/api/topics` | 列出 / 新建选题 |
| DELETE | `/api/topics/{id}` | 删除未关联文章的选题 |
| POST | `/api/ai/generate` | 生成未关联研究卡片的人工选题稿，标记为 manual |
| POST | `/api/research/runs` | 手动启动研究任务，每次自动起最多两篇待审核稿，不占每日自动名额 |
| GET | `/api/research/runs` | 最近研究任务及其卡片 |
| GET | `/api/research/cards` | 研究卡片与关联检索结果 |
| GET | `/api/research/cards/{id}` | 研究卡片详情 |
| POST | `/api/research/cards/{id}/generate` | 基于研究卡片和已选择材料生成文章 |
| PATCH | `/api/research/results/{id}` | 标记相关、不相关、重复、需核实或手动补充 |
| POST | `/api/research/cards/{id}/sources` | 手动补充公开来源 |
| GET / POST | `/api/research/sources` | 查看 / 添加牙科行业媒体来源名单 |
| PATCH | `/api/research/sources/{id}` | 修改来源启用状态、域名和别名 |
| GET | `/api/articles` | 文章列表，可用 `?status=待审核` 过滤 |
| GET | `/api/articles/{id}` | 文章、来源和审核记录详情 |
| PATCH | `/api/articles/{id}` | 修改标题、摘要和 Markdown 正文 |
| POST | `/api/articles/{id}/sources` | 添加文章来源记录 |
| PATCH | `/api/articles/{id}/fact-check` | 更新事实核查状态 |
| POST | `/api/articles/{id}/review` | 批准、退回或撤回批准 |
| GET | `/api/articles/{id}/export.md` | 下载 Markdown 排版稿 |
| GET | `/api/articles/{id}/export.html` | 下载公众号风格 HTML |
| POST | `/api/jobs/daily/run` | 手动触发每日自动任务；当天最多自动生成两篇，并返回实际状态和详情 |
| GET | `/api/jobs` | 最近 20 次定时任务记录 |
| GET | `/api/reports/operations` | 内容生产、搜索额度和审核运营报告 |

## V3.3 系统配置与热榜（新增）

| 方法 | 路径 | 作用 |
|---|---|---|
| GET / PUT | `/api/config` | 读取/保存运行时配置（AI 多供应商、生图、Tavily、热榜）。保存后立即生效并持久化到 `app_settings` 表，优先级高于 `.env`；密钥只写不读，GET 返回 `*_set`/`*_tail` 掩码 |
| POST | `/api/config/models` | 按 Base URL（可选 Key）调用上游 `/models` 拉取可用模型列表 |
| POST | `/api/config/providers/adopt-current` | 把当前生效 AI 配置收编为一张供应商卡片（密钥服务端复制） |
| POST | `/api/config/providers/{id}/activate` | 启用某供应商：其 Base URL/Key/模型写入生效字段并切到 openai 模式 |
| GET | `/api/hotlist/status` | 热榜旁路配置状态 |
| POST | `/api/hotlist/sync?source=` | 拉取热榜并灌入选题池（状态「热点待选」，不占每日自动名额） |
| POST | `/api/articles/{id}/visuals/plan` | 本地配图卡计划 + AI 封面提示词（含模板/母题/关键词） |
| GET | `/api/articles/{id}/preview?theme=` | 手机端排版预览，返回 `flavor` 版式风味（classic/magazine/terminal/zen） |

主题系统：内置 3 主题 + `app/themes/*.json` 30 主题（元素级内联样式，启动时加载）。容器暗色底的主题标记 `dark:true` 并在列表沉底；版式骨架由 `flavor` 决定。

## 主要数据表

- `topics`：标题、栏目、切入角度、目标读者、评分、选题状态。
- `articles`：标题、摘要、Markdown、审核与核查状态、模型模式、`research_card_id`、`research_mode` 和 `generation_origin`（`daily_auto` / `manual_batch` / `manual`）。
- `sources`：文章来源标题、URL、发布机构、日期、核查备注和核验状态。
- `reviews`：审核动作、审核人、备注和时间。
- `job_runs`：每日任务运行状态、详情和时间。
- `source_registry`：可配置的牙科媒体名称、域名、账号别名和启用状态。
- `research_runs`：服务商、任务类型、每条查询词及状态、结果数、额度、状态和错误详情。
- `research_results`：搜索结果元数据、短摘要、去重 URL、来源范围（对标媒体/全网补充）、筛选状态和运营备注。
- `research_cards`：候选标题、为什么现在关注、同行覆盖、差异化角度、原创价值和核查提醒。
- `research_card_results`：研究卡片与多条搜索结果的关联。

文章通过 `topic_id` 与选题关联；来源和审核历史通过 `article_id` 关联文章。研究文章通过 `research_card_id` 关联研究卡片，卡片再关联多条结果。SQLite 升级使用增量迁移：新建研究表并为 `articles` 增加研究关联字段，不删除或重建旧数据库。启动前建议备份 `data/content_hub.db`。

## 状态与发布门槛

- 选题：`待选择` → `已生成`。
- 研究结果：`相关`、`不相关`、`重复`、`需核实`、`手动补充`。
- 事实核查：`待核查`、`核查中`、`已核实`、`需修订`。
- 人工审核：`待审核`、`已批准`、`需修改`。
- 只有事实核查状态为 `已核实` 的文章可以执行“批准”。
- Mock 结果仅供流程演示；来源标记不等于获得转载或改编许可。

## 每日调度

任务在配置时区每天自动运行一次，最多自动起稿两篇。自动名额只统计 `generation_origin=daily_auto`，手动生成的文章不会占用名额。手动研究每次可自动起稿两篇，单篇研究卡片起稿和选题起稿也不受每日自动名额限制。重复触发时不重复生成；当天自动任务失败或只部分完成时，可在仍有名额时重试。Tavily 未配置密钥、搜索失败或材料不足时记录错误/检索不足，并允许运营者手动补充来源。Mock 模式完整演练流程但不会访问外部服务。

## 对标边界

每个命题先按启用的来源域名和公众号别名定向搜索对标媒体，再进行不设置域名限制的全网补充搜索。全网来源用于背景补充和事实交叉验证，不计入同行报道密度；结果通过 `source_scope` 区分为 `benchmark` 或 `web`。微信公众号 `mp.weixin.qq.com` 只有标题/摘要能匹配已配置账号别名时才会归属到对应对标媒体。搜索结果不是完整公众号索引。系统不绕过登录、验证码、付费墙或其他访问限制，不抓取整篇文章；AI 仅接收搜索结果元数据与短摘要。运营者手动补充来源时只填写短摘要或备注。
