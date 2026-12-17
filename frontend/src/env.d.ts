/// <reference types="vite/client" />

declare module 'vue' {
  interface ComponentCustomProperties {
    /** 全站统一时间格式化 YYYY-MM-DD HH:mm:ss */
    $fmt: (value: unknown) => string
    /** el-table-column 的 :formatter 适配 */
    $fmtCell: (row: unknown, column: unknown, value: unknown) => string
  }
}

export {}
