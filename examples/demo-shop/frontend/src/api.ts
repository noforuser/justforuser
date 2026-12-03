const API = import.meta.env.VITE_API_URL;

export interface User {
  id: number;
  email: string;
  full_name: string;
}

export async function fetchUser(id: number): Promise<User> {
  const res = await fetch(`${API}/api/users/${id}`);
  return res.json();
}

export async function fetchOrders() {
  const res = await fetch(`${API}/api/orders`);
  return res.json();
}

export async function createOrder(userId: number, items: unknown[]) {
  const res = await fetch(`${API}/api/orders`, {
    method: "POST",
    body: JSON.stringify({ user_id: userId, items }),
  });
  return res.json();
}

// Backend has no DELETE route for this -> justforuser should flag it.
export async function cancelOrder(id: number) {
  await fetch(`${API}/api/orders/${id}`, { method: "DELETE" });
}
