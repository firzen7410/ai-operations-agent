export const orderStatusNames = {
  pending: '待處理',
  procured: '已採購',
  shipped: '已出貨',
  completed: '訂單已完成',
  cancelled: '已取消',
}

const formatter = new Intl.NumberFormat('zh-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

export function formatOrderMoney(amount) {
  return formatter.format(amount)
}
