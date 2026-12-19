import http from './request'

type Params = Record<string, unknown>

export const authApi = {
  login: (data: Params) => http.post('/auth/login', data),
  me: () => http.get('/auth/me'),
  changePassword: (data: Params) => http.post('/auth/change-password', data),
}

export const projectApi = {
  list: (params: Params) => http.get('/projects', { params }),
  create: (data: Params) => http.post('/projects', data),
  update: (id: number, data: Params) => http.put(`/projects/${id}`, data),
  remove: (id: number) => http.delete(`/projects/${id}`),
}

export const envApi = {
  list: (params: Params) => http.get('/environments', { params }),
  create: (data: Params) => http.post('/environments', data),
  update: (id: number, data: Params) => http.put(`/environments/${id}`, data),
  remove: (id: number) => http.delete(`/environments/${id}`),
  variables: (params: Params) => http.get('/environments/variables/list', { params }),
  upsertVariable: (data: Params) => http.post('/environments/variables', data),
  removeVariable: (id: number) => http.delete(`/environments/variables/${id}`),
}

export const appApi = {
  list: (params: Params) => http.get('/applications', { params }),
  create: (data: Params) => http.post('/applications', data),
  update: (id: number, data: Params) => http.put(`/applications/${id}`, data),
  remove: (id: number) => http.delete(`/applications/${id}`),
  clientProfiles: () => http.get('/applications/client-profiles'),
  clientSetup: (clientType: string, proxy?: string) =>
    http.get(`/applications/client-profiles/${clientType}/setup`, { params: proxy ? { proxy } : {} }),
}

export const captureApi = {
  sessions: (params: Params) => http.get('/capture/sessions', { params }),
  createSession: (data: Params) => http.post('/capture/sessions', data),
  updateSession: (id: number, data: Params) => http.put(`/capture/sessions/${id}`, data),
  removeSession: (id: number) => http.delete(`/capture/sessions/${id}`),
  command: (id: number) => http.get(`/capture/sessions/${id}/command`),
  start: (id: number) => http.post(`/capture/sessions/${id}/start`),
  stop: (id: number) => http.post(`/capture/sessions/${id}/stop`),
  stats: () => http.get('/capture/flows/batch/stats'),
  caCert: () => http.get('/capture/ca-cert'),
}

export const flowApi = {
  list: (params: Params) => http.get('/flows', { params }),
  stats: (params: Params) => http.get('/flows/stats', { params }),
  detail: (id: number) => http.get(`/flows/${id}`),
  remove: (id: number) => http.delete(`/flows/${id}`),
  reparse: (id: number) => http.post(`/flows/${id}/reparse`),
}

export const endpointApi = {
  list: (params: Params) => http.get('/endpoints', { params }),
  stats: (params: Params) => http.get('/endpoints/stats', { params }),
  detail: (id: number) => http.get(`/endpoints/${id}`),
  update: (id: number, data: Params) => http.put(`/endpoints/${id}`, data),
  reviewPath: (id: number, data: Params) => http.post(`/endpoints/${id}/review-path`, data),
  confirmParam: (id: number, paramId: number, data: Params) =>
    http.post(`/endpoints/${id}/parameters/${paramId}/confirm`, data),
  remove: (id: number) => http.delete(`/endpoints/${id}`),
  export: (ids?: number[]) => http.get('/endpoints/export', { params: ids?.length ? { ids } : {} }),
  import: (items: unknown[]) => http.post('/endpoints/import', { items }),
}

export const debugApi = {
  send: (data: Params) => http.post('/debug/send', data),
  history: (params: Params) => http.get('/debug/history', { params }),
  endpoints: (params: Params) => http.get('/debug/endpoints', { params }),
  template: (id: number, flowId?: number) =>
    http.get(`/debug/endpoints/${id}/template`, { params: flowId ? { flow_id: flowId } : {} }),
}

export const pipelineApi = {
  overview: () => http.get('/pipelines/overview'),
  run: (data: Params) => http.post('/pipelines/run', data),
  record: (data: Params) => http.post('/pipelines/record', data),
}

export const caseApi = {
  list: (params: Params) => http.get('/cases', { params }),
  stats: (params: Params) => http.get('/cases/stats', { params }),
  create: (data: Params) => http.post('/cases', data),
  update: (id: number, data: Params) => http.put(`/cases/${id}`, data),
  remove: (id: number) => http.delete(`/cases/${id}`),
  detail: (id: number) => http.get(`/cases/${id}`),
  generate: (endpointId: number, clientType?: string) =>
    http.post('/cases/generate', null, { params: { endpoint_id: endpointId, ...(clientType ? { client_type: clientType } : {}) } }),
  toggle: (id: number) => http.post(`/cases/${id}/toggle`),
  confirm: (id: number) => http.post(`/cases/${id}/confirm-expectation`),
}

export const scenarioApi = {
  list: (params: Params) => http.get('/scenarios', { params }),
  create: (data: Params) => http.post('/scenarios', data),
  update: (id: number, data: Params) => http.put(`/scenarios/${id}`, data),
  remove: (id: number) => http.delete(`/scenarios/${id}`),
  detail: (id: number) => http.get(`/scenarios/${id}`),
  addStep: (id: number, data: Params) => http.post(`/scenarios/${id}/steps`, data),
  updateStep: (id: number, stepId: number, data: Params) => http.put(`/scenarios/${id}/steps/${stepId}`, data),
  removeStep: (id: number, stepId: number) => http.delete(`/scenarios/${id}/steps/${stepId}`),
}

export const suiteApi = {
  list: (params: Params) => http.get('/suites', { params }),
  create: (data: Params) => http.post('/suites', data),
  update: (id: number, data: Params) => http.put(`/suites/${id}`, data),
  remove: (id: number) => http.delete(`/suites/${id}`),
  detail: (id: number) => http.get(`/suites/${id}`),
}

export const execApi = {
  run: (data: Params) => http.post('/executions/run', data),
  list: (params: Params) => http.get('/executions', { params }),
  detail: (id: number) => http.get(`/executions/${id}`),
  logs: (id: number, params: Params) => http.get(`/executions/${id}/logs`, { params }),
  remove: (id: number) => http.delete(`/executions/${id}`),
}

export const reportApi = {
  summary: (params: Params) => http.get('/reports/summary', { params }),
  trend: (params: Params) => http.get('/reports/trend', { params }),
  failures: (params: Params) => http.get('/reports/failures', { params }),
  list: (params: Params) => http.get('/reports/executions', { params }),
  detail: (id: number) => http.get(`/reports/executions/${id}`),
  // 走 axios 拦截器携带 Bearer 令牌，避免用 window.location.href 直链下载导致 401
  // 或把令牌拼进 URL（会被浏览器历史/代理日志记录）
  download: (id: number, format: string) =>
    http.get(`/reports/executions/${id}/export`, { params: { format }, responseType: 'blob' }),
}

export const aiApi = {
  status: () => http.get('/ai/status'),
  analyze: (id: number) => http.post(`/ai/analyze-endpoint/${id}`),
  review: (id: number, data: Params) => http.post(`/ai/review-endpoint/${id}`, data),
  candidates: (id: number) => http.post(`/ai/case-candidates/${id}`),
  apply: (id: number, data: Params) => http.post(`/ai/apply-cases/${id}`, data),
  executionSummary: (id: number) => http.post(`/ai/execution-summary/${id}`),
  scenarioSuggestion: (projectId: number) => http.post(`/ai/scenario-suggestion/${projectId}`),
}

export const systemApi = {
  dashboard: () => http.get('/system/dashboard'),
  config: () => http.get('/system/config'),
  branding: () => http.get('/system/branding'),
  updateBranding: (data: Params) => http.put('/system/branding', data),
  about: () => http.get('/system/about'),
  users: (params: Params) => http.get('/system/users', { params }),
  createUser: (data: Params) => http.post('/system/users', data),
  updateUser: (id: number, data: Params) => http.put(`/system/users/${id}`, data),
  removeUser: (id: number) => http.delete(`/system/users/${id}`),
  auditLogs: (params: Params) => http.get('/system/audit-logs', { params }),
  logs: (params: Params) => http.get('/system/logs', { params }),
  purgeLogs: (days: number) => http.delete('/system/logs', { params: { days } }),
}
