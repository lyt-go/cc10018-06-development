# 海洋环境监测数据分析系统

海洋学家、监测工程师和数据分析师共同管理海洋监测站点，记录水质与生物多样性数据，分析生态环境变化趋势后按监测周期编制评估报告。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 站点登记 | `station_register` | 监测站点 | 站点编号、站点名称、所属海域 |
| 水质监测 | `water_quality` | 水质数据 | 监测站点、水温读数、盐度读数 |
| 浮游生物调查 | `plankton_survey` | 浮游生物记录 | 调查站点、网具型号、采样深度 |
| 底栖生物调查 | `benthos_survey` | 底栖生物记录 | 调查站点、底质类型、采样工具 |
| 沉积物分析 | `sediment_analysis` | 沉积物样品 | 采样站点、采样深度、粒度组成 |
| 营养盐监测 | `nutrient_monitor` | 营养盐数据 | 监测站点、硝酸盐浓度、磷酸盐浓度 |
| 赤潮预警 | `red_tide_alert` | 赤潮记录 | 发生海域、优势藻种、藻密度 |
| 海气观测 | `meteorological_obs` | 气象数据 | 观测站点、风速读数、风向数据 |
| 海流测量 | `current_measure` | 海流数据 | 测量站点、流速数据、流向数据 |
| 生物多样性评估 | `biodiversity_index` | 评估记录 | 评估区域、Shannon指数、Simpson指数 |
| 污染源排查 | `pollution_source` | 排查记录 | 排查区域、污染类型、疑似来源 |
| 栖息地制图 | `habitat_map` | 栖息地图层 | 图层名称、覆盖海域、底质类型 |
| 设备部署 | `equipment_deploy` | 设备记录 | 设备编号、设备类型、部署站点 |
| 数据校准 | `data_calibration` | 校准记录 | 仪器编号、校准项目、标准值 |
| 调查航次 | `research_voyage` | 航次档案 | 航次编号、调查海域、起止日期 |
| 模型模拟 | `model_simulation` | 模拟记录 | 模拟主题、模型类型、输入参数 |
| 评价报告 | `assessment_report` | 报告档案 | 报告标题、监测周期、评价海域 |
| 协作单位 | `cooperation_unit` | 协作档案 | 单位名称、协作内容、协作周期 |

## 底栖样方与并样复核

生物多样性评估不再只填指数：评估员挑选底栖样方记录时形成**并样确认单**，用于提交生物多样性复核。

- **归属优先**：并样先核对调查站点所属海域与采样时段，其他海域的样方一律过滤，
  即使调查工具型号和物种名相同。
- **一份覆盖面积**：同一采样点同一时段只采用一份覆盖面积；两个样方确属不同深度时才各占一份。
- **提交即受理**：`提交评估` 会校验并受理并样确认单，生成受理单
  （`/api/biodiversity_index/{id}/review-status` 可查“原组合是否已被受理”与“现在要补哪份样方”）。
- **复核门槛**：只有覆盖范围已核清（无重复范围、无待确认更正影响）的组合才能正式完成复核。
- **冻结**：已复核评估保留当时确认的面积与种数；未通过的评估收到更正时给出当次影响。
- **重选入口**：未复核的更正若指出重叠，评估员可在 `重选并复核` / `重开复核` 中继续挑选样方。
- **可还原**：每个成功复核的物种数都能由一组范围互不重复的取样证据逐样方还原。

工作台页面：`/biodiversity_review`（并样复核），也可在生物多样性评估列表行内直接操作。

底栖记录详情额外返回 `当前底质范围`、`更正后底质范围`、`更正记录`（更正前后面积/范围）和
`关联评估`（含原组合是否已受理），用于从底栖记录回到评估工作台处理更正。

新增接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/biodiversity_index/{id}/quadrat-options` | 候选样方（含已过滤样方与重叠标记） |
| GET | `/api/biodiversity_index/{id}/review-status` | 受理情况、冻结值、待补样方、更正影响、回执 |
| POST | `/api/biodiversity_index/{id}/corrections/{cid}/confirm` | 确认更正为同段范围 |
| POST | `/api/biodiversity_index/{id}/actions` | 动作 `提交评估`/`复核通过`/`申请重算`/`重开复核`/`重选并复核`/`并样复核` |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`，用于承载各模块业务逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
