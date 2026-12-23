// 冻结区。调后端的唯一入口：类型由后端接口自动生成（npm run gen:api），写错字段名会直接报错。
//
//   import { api, unwrap } from '@/platform/api'
//   const runs = await unwrap(api.GET('/api/runs', { params: { query: { q: 'AB-1210' } } }))
//
// 出错时 unwrap 会抛 ApiError（message 是后端返回的中文说明），并自动弹出提示。
import createClient, { type Middleware } from 'openapi-fetch'
import { ElMessage } from 'element-plus'

import type { components, paths } from '@/api/schema'

export type Schemas = components['schemas']

export class ApiError extends Error {
  readonly status: number
  readonly requestId: string

  constructor(message: string, status: number, requestId = '') {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.requestId = requestId
  }
}

const unauthorized: Middleware = {
  onResponse({ response }) {
    if (response.status === 401 && import.meta.env.PROD) {
      window.location.href = `https://qima.win/?next=${encodeURIComponent(window.location.href)}`
    }
    return response
  },
}

export const api = createClient<paths>({ baseUrl: '' })
api.use(unauthorized)

type ApiResult<T> = { data?: T; error?: unknown; response: Response }

/** 取出数据；出错时弹提示并抛 ApiError。quiet: true 不弹提示（自己处理错误时用）。 */
export async function unwrap<T>(request: Promise<ApiResult<T>>, options: { quiet?: boolean } = {}): Promise<T> {
  let result: ApiResult<T>
  try {
    result = await request
  } catch {
    const error = new ApiError('连不上服务器，请检查网络', 0)
    if (!options.quiet) ElMessage.error(error.message)
    throw error
  }
  if (result.data !== undefined && result.response.ok) {
    return result.data
  }
  const body = (result.error ?? {}) as { error?: string; request_id?: string }
  const error = new ApiError(
    body.error ?? `请求失败（HTTP ${result.response.status}）`,
    result.response.status,
    body.request_id ?? '',
  )
  if (!options.quiet) ElMessage.error(error.message)
  throw error
}
