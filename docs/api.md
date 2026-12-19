# 接口文档

- 交互式文档：启动后端后访问 <http://127.0.0.1:8000/docs>（Swagger UI）或 `/redoc`。
- OpenAPI JSON：`/openapi.json`。
- 统一响应信封：`{"code": 0, "message": "ok", "data": ..., "detail": null}`；分页 `data={items,total,page,page_size,total_pages}`。
- 认证：除登录与采集上报外，全部接口需 `Authorization: Bearer <token>`。
- 采集上报使用 `X-Capture-Token: <CAPTURE_API_TOKEN>`，不依赖用户令牌。

## 认证 `/api/v1/auth`
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/login` | 用户名密码登录，返回 token 与用户摘要 |
| GET | `/me` | 当前用户 |
| POST | `/change-password` | 修改密码 |

## 项目 / 环境 / 应用端
| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/projects` | 项目列表（分页/筛选/搜索）/ 新建 |
| GET/PUT/DELETE | `/projects/{id}` | 详情 / 更新 / 软删除 |
| GET/POST | `/environments` | 环境列表 / 新建（base_url、变量 JSON） |
| GET/PUT/DELETE | `/environments/{id}` | 环境详情 / 更新 / 删除 |
| GET/POST | `/environments/variables` 与 `/variables/list` | 全局变量读取（敏感值掩码）/ 写入 |
| GET/POST | `/applications` | 应用端列表 / 新建（web/android/ios/miniapp/h5/other） |
| GET | `/applications/client-profiles` | 各端型默认请求头、证书与接入说明目录 |
| GET | `/applications/client-profiles/{type}/setup` | 指定端型的代理配置、CA 信任与注意事项步骤 |
| GET/PUT/DELETE | `/applications/{id}` | 应用端详情 / 更新 / 删除 |

## 流量录制 `/api/v1/capture`
| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/sessions` | 录制会话列表 / 创建 |
| GET/PUT/DELETE | `/sessions/{id}` | 会话详情 / 更新 / 删除（运行中禁止修改删除） |
| POST | `/sessions/{id}/start` / `/stop` | 启动/停止 mitmdump 进程（需后端主机已安装） |
| GET | `/sessions/{id}/command` | 获取可在采集机手动执行的命令与环境变量（令牌脱敏） |
| GET | `/sessions/{id}/flows` | 会话实时流量 |
| GET | `/ca-cert` | CA 证书路径与各端安装说明 |
| POST | `/flows/batch` | 采集插件批量上报（X-Capture-Token，幂等） |
| GET | `/flows/batch/stats` | 会话数/运行数/流量总数 |

## 流量管理 `/api/v1/flows`
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/flows` | 分页列表，支持项目/会话/接口/方法/状态码/Host/协议/最近 N 天/关键字 |
| GET | `/flows/stats` | 总数、异常数、平均耗时、方法分布 |
| GET | `/flows/{id}` | 详情（含请求响应头体、脱敏字段、结构快照） |
| POST | `/flows/{id}/reparse` | 按当前规则重建结构快照 |
| DELETE | `/flows/{id}` | 软删除 |

## 接口资产 `/api/v1/endpoints`
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/endpoints` | 列表，支持指纹/分类/方法/Host/关键字 |
| GET | `/endpoints/stats` | 统计与分类分布 |
| GET | `/endpoints/export` / POST `/import` | JSON 导入导出（按指纹幂等） |
| GET/PUT/DELETE | `/endpoints/{id}` | 详情（参数/结构/历史流量）/ 元数据更新 / 删除 |
| POST | `/endpoints/{id}/review-path` | 人工修正动态路径模板（检测指纹冲突） |
| POST | `/endpoints/{id}/parameters/{pid}/confirm` | 人工确认必填/类型/描述 |

## 接口调试 `/api/v1/debug`
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/send` | 发送调试请求（变量替换、SSRF 校验、响应截断、审计只记元信息） |
| GET | `/history` | 调试历史 |

请求体示例：
```json
{
  "method": "POST", "url": "{{base_url}}/api/login",
  "environment_id": 1,
  "headers": {"Content-Type": "application/json"},
  "query": {"page": 1},
  "body_type": "json", "body": {"username": "u", "password": "p"},
  "timeout": 10, "verify_ssl": true
}
```

## 测试用例 / 场景 / 计划
| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/cases` | 用例列表 / 新建 |
| GET | `/cases/stats` | 统计（启用数、待确认数、类型/优先级分布） |
| GET | `/cases/design-methods` | 用例生成的测试设计方法论目录与模板清单（等价类 / 边界值两类附 `typical_points` 取点说明） |
| POST | `/cases/generate?endpoint_id=N&client_type=miniapp` | 按 10 类方法论生成最多 36 类候选用例（等价类 10 类、边界值 12 类），不满足条件的模板自动跳过；`client_type` 指定端型并注入默认请求头（预期待确认） |
| GET/PUT/DELETE | `/cases/{id}` | 详情 / 更新 / 删除 |
| POST | `/cases/{id}/toggle` / `/confirm-expectation` | 启用切换 / 确认预期 |
| GET/POST | `/scenarios` | 业务场景列表 / 新建 |
| GET/PUT/DELETE | `/scenarios/{id}` | 场景详情（含步骤）/ 更新 / 删除 |
| POST/PUT/DELETE | `/scenarios/{id}/steps[/...]` | 步骤增删改 |
| GET/POST | `/suites` | 测试计划列表 / 新建 |
| GET/PUT/DELETE | `/suites/{id}` | 计划详情 / 更新 / 删除 |

## 执行与报告
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/executions/run` | 指定用例/计划/场景 + 环境发起执行 |
| GET | `/executions` / `/executions/{id}` | 执行列表 / 详情（含逐用例结果） |
| GET | `/executions/{id}/logs` | 执行日志 |
| GET | `/reports/summary` | 资产数量、平均通过率、接口覆盖率 |
| GET | `/reports/trend` / `/failures` | 通过率趋势 / 失败接口排名 |
| GET | `/reports/executions` / `/{id}` | 报告列表 / 详情 |
| GET | `/reports/executions/{id}/export?format=html\|excel` | 导出报告文件 |

## AI 辅助 `/api/v1/ai`
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/status` | 当前提供方（离线启发式 / 外部模型） |
| POST | `/analyze-endpoint/{id}` | 分类、参数用途、测试点、关联接口（建议） |
| POST | `/review-endpoint/{id}` | 人工确认分类与参数用途后写入资产 |
| POST | `/case-candidates/{id}` | 候选用例（不落库） |
| POST | `/apply-cases/{id}` | 只写入人工勾选的候选，预期默认待确认 |
| POST | `/execution-summary/{id}` | 执行摘要（建议） |
| POST | `/scenario-suggestion/{project_id}` | 业务链路推测（建议） |

## 系统管理 `/api/v1/system`
| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/users` | 用户列表 / 新建（管理员） |
| PUT/DELETE | `/users/{id}` | 更新 / 删除（禁止删除当前账号） |
| GET | `/audit-logs` | 审计日志（管理员） |
| GET | `/logs` | 运行日志分页查询，支持 level / logger / keyword 过滤（管理员） |
| DELETE | `/logs?days=7` | 清理指定天数前的运行日志（管理员） |
| GET | `/dashboard` | 工作台聚合数据 |
| GET | `/config` | 非敏感运行配置 |

## 错误码
| HTTP | code | 含义 |
|---|---|---|
| 400 | 400 | 通用业务错误 |
| 401 | 401 | 未认证 / 令牌过期 / 采集令牌无效 |
| 403 | 403 | 角色权限不足 / SSRF 目标被拒绝 |
| 404 | 404 | 资源不存在 |
| 409 | 409 | 唯一约束冲突 / 状态冲突 |
| 422 | 422 | 参数校验失败 |
| 500/503 | 500/503 | 服务端错误 / 依赖缺失 |
