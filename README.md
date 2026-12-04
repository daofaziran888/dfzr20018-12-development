# 中药材种植溯源管理平台

种植户、质检员和采购商协作管理中药材从种源选育、田间管理、采收加工到流通溯源的全链条数据，确保每批药材可追溯至具体地块与农事操作。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
| 种源管理 | `seed_source` | 种源档案 | 品种名称、种源产地、供应单位 |
| 地块台账 | `plot` | 种植地块 | 地块编号、面积亩数、土壤类型 |
| 农事记录 | `cultivation` | 农事台账 | 操作类型、操作日期、使用农资 |
| 农药施用 | `pesticide` | 施药记录 | 农药名称、稀释倍数、施用面积 |
| 施肥管理 | `fertilizer` | 施肥记录 | 肥料名称、施用量、施用方式 |
| 灌溉排涝 | `irrigation` | 灌溉记录 | 灌溉方式、用水量、灌溉时段 |
| 生长观测 | `growth` | 观测记录 | 观测日期、株高厘米、叶片数 |
| 采收记录 | `harvest` | 采收批次 | 采收日期、采收部位、鲜重公斤 |
| 产地加工 | `processing` | 加工记录 | 加工方法、加工日期、成品名称 |
| 质量检测 | `quality_test` | 检测报告 | 检测项目、检测标准、检测结果 |
| 仓储管理 | `warehouse` | 入库记录 | 批次编号、入库数量、仓储条件 |
| 溯源码 | `trace_code` | 溯源码 | 溯源码号、关联批次、生成日期 |
| 认证管理 | `certification` | 认证档案 | 认证类型、认证机构、发证日期 |
| 采购订单 | `purchase` | 订单 | 采购商、药材品种、订购数量 |
| 采购溯源查验单 | `trace_inspection` | 采购溯源查验单 | 查验单号、关联订单、关联批次、样本编号、授权采购员 |
| 溯源码换码核证 | `trace_replacement` | 换码核证单 | 换码单号、关联查验单、原溯源码、新溯源码、核证结论 |
| 提货申请 | `pickup_application` | 提货申请 | 提货单号、关联查验单、提货日期、纳入箱号、核验结论 |
| 出库发运 | `shipment` | 发运单 | 发运批次、承运单位、发运日期 |
| 退货处理 | `return_order` | 退货单 | 退货原因、退货数量、申请日期 |
| 行情监测 | `price_trend` | 行情数据 | 药材品种、市场报价、报价日期 |
| 产量年报 | `annual_output` | 年报统计 | 统计年度、总产量公斤、平均亩产 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 采购溯源查验（受控查阅）

溯源码号只承担一般公开查阅，匿名扫码只能看到对外产地与品种，**不提供
按采购单限定的明细共享**。需要按单核对样本、抽样覆盖和脱敏查验结果时，
由验货员签发采购溯源查验单；明细查阅只对单内授权的采购员、订单、批次生效。

- `GET /api/trace-inspection/scan/{code}`：匿名扫码，只返回产地与品种。
- `GET /api/trace-inspection/{查验单号}/view?role=...`：按角色返回受控投影。
  - `anonymous`：对外产地、品种；
  - `buyer&actor=采购员-甲&order=PURC-001&batch=WARE-001`：样本、查验人、
    抽样覆盖、换码关系、脱敏结果；越权采购员（如乙）返回 403；
  - `inspector&actor=验货员-何静`：完整查阅权限有效时可看完整报告和内部复核；
  - `warehouse`：仅核对批次、箱号覆盖和换码关系。
- `GET /api/trace-inspection/{查验单号}/pickup-check?order=...`：告知本次提货
  「可凭原查验办理」还是「已转重新签验」。

关键业务约束：

1. 查验单**未签发脱敏结果不能签发**，也不能跨采购员/订单/批次复用。
2. 临时报告权限撤收后，经**自己的订单**仍可核回样本编号、查验人和换码关系；
   但旧二维码/临时码只能退回公开产地与品种，不能重新取报告。
3. 已签发的脱敏结果作为后续办理证据；只要换码核证为同一只已验箱，
   临时权限撤收不影响原查验办理；换码作废/未核证、或存在重签标记则转重新签验。
4. 采购订单**下达时消费查验单**（同一事务），不能被重复使用；已开始的
   提货申请仍可查询。
5. 未经检验的同品种箱不能随本次提货/下达；下单与提货核验都会拦截。
