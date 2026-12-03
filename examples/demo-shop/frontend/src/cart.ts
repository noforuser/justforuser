export interface CartItem {
  price: number;
  quantity: number;
}

// Frontend re-implementation of backend pricing.calculate_total (cross-language twin).
export function cartTotal(items: CartItem[]): number {
  let subtotal = 0;
  for (const item of items) {
    if (item.quantity <= 0) {
      continue;
    }
    subtotal += item.price * item.quantity;
  }
  let discount = 0;
  if (subtotal > 500) {
    discount = subtotal * 0.1;
  }
  const taxRate = parseFloat("0.18");
  return Math.round((subtotal - discount) * (1 + taxRate) * 100) / 100;
}
