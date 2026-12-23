export interface User {
  id: string;
  email: string;
  created_at: string;
}

export interface BudgetSummaryItem {
  category: string;
  limit_amount: string;
  spent: string;
  remaining: string;
  status: "SAFE" | "WARNING" | "EXCEEDED";
}

export interface Expense {
  id: string;
  title: string;
  category: string;
  amount: string;
  spent_on: string;
  created_at: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") {
        message = body.detail;
      } else if (Array.isArray(body.detail) && body.detail[0]?.msg) {
        message = body.detail[0].msg;
      }
    } catch {
      // Ignore non-JSON error bodies
    }
    throw new Error(message);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  me: () => request<User>("/api/v1/auth/me"),
  register: (email: string, password: string) =>
    request<User>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  login: (email: string, password: string) =>
    request<User>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: () => request<void>("/api/v1/auth/logout", { method: "POST" }),
  getSummary: (month: string) =>
    request<BudgetSummaryItem[]>(`/api/v1/summary?month=${encodeURIComponent(month)}`),
  createBudget: (category: string, month: string, limit_amount: string) =>
    request("/api/v1/budgets", {
      method: "POST",
      body: JSON.stringify({ category, month, limit_amount }),
    }),
  getExpenses: (month: string) =>
    request<Expense[]>(`/api/v1/expenses?month=${encodeURIComponent(month)}`),
  createExpense: (title: string, category: string, amount: string, spent_on: string) =>
    request<Expense>("/api/v1/expenses", {
      method: "POST",
      body: JSON.stringify({ title, category, amount, spent_on }),
    }),
  deleteExpense: (id: string) =>
    request<void>(`/api/v1/expenses/${id}`, { method: "DELETE" }),
};