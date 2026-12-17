/** 全站统一的时间显示：YYYY-MM-DD HH:mm:ss。
 *
 * 后端序列化的是 UTC naive datetime（如 2026-12-16T16:44:31.302337），
 * 这里只做字符串规范化，不做时区换算，避免显示值与数据库值差 8 小时。
 */
const pad = (n: number) => String(n).padStart(2, '0')

export function formatDateTime(value: unknown): string {
  if (value === null || value === undefined || value === '') return '-'
  if (typeof value === 'number' || /^\d{10,13}$/.test(String(value))) {
    const n = Number(value)
    const d = new Date(n < 1e11 ? n * 1000 : n)
    if (!Number.isNaN(d.getTime())) {
      return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ` +
        `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
    }
  }
  const text = String(value).trim().replace('T', ' ')
  const matched = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?/)
  if (matched) {
    return `${matched[1]}-${pad(Number(matched[2]))}-${pad(Number(matched[3]))} ` +
      `${pad(Number(matched[4]))}:${matched[5]}:${matched[6] || '00'}`
  }
  const parsed = new Date(text)
  if (!Number.isNaN(parsed.getTime())) {
    return `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())} ` +
      `${pad(parsed.getHours())}:${pad(parsed.getMinutes())}:${pad(parsed.getSeconds())}`
  }
  return text
}

/** el-table-column 的 :formatter 适配 */
export function fmtCell(_row: unknown, _col: unknown, value: unknown): string {
  return formatDateTime(value)
}

export default formatDateTime
