import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type BudgetSummaryItem, type Expense, type User } from "./api";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Auth form
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  // Dashboard state
  const [month, setMonth] = useState("2026-12");
  const [summary, setSummary] = useState<BudgetSummaryItem[]>([]);
  const [expenses, setExpenses] = useState<Expense[]>([]);

  // Budget form
  const [budgetCat, setBudgetCat] = useState("");
  const [budgetLimit, setBudgetLimit] = useState("");

  // Expense form
  const [expTitle, setExpTitle] = useState("");
  const [expCat, setExpCat] = useState("");
  const [expAmount, setExpAmount] = useState("");
  const [expDate, setExpDate] = useState("2026-12-23");

  const loadDashboard = useCallback(async (selectedMonth: string) => {
    setError(null);
    try {
      const [sumData, expData] = await Promise.all([
        api.getSummary(selectedMonth),
        api.getExpenses(selectedMonth),
      ]);
      setSummary(sumData);
      setExpenses(expData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load data");
    }
  }, []);

  useEffect(() => {
    api
      .me()
      .then((u) => setUser(u))
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (user) {
      loadDashboard(month);
    }
  }, [user, month, loadDashboard]);

  async function handleAuth(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const u =
        mode === "login"
          ? await api.login(email, password)
          : await api.register(email, password);
      setUser(u);
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Auth failed");
    }
  }

  async function handleLogout() {
    await api.logout();
    setUser(null);
    setSummary([]);
    setExpenses([]);
  }

  async function handleAddBudget(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.createBudget(budgetCat, month, budgetLimit);
      setBudgetCat("");
      setBudgetLimit("");
      await loadDashboard(month);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add budget");
    }
  }

  async function handleAddExpense(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.createExpense(expTitle, expCat, expAmount, expDate);
      setExpTitle("");
      setExpCat("");
      setExpAmount("");
      await loadDashboard(month);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add expense");
    }
  }

  async function handleDeleteExpense(id: string) {
    setError(null);
    try {
      await api.deleteExpense(id);
      await loadDashboard(month);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete expense");
    }
  }

  if (loading) {
    return <div className="container">Loading SpendLedger...</div>;
  }

  if (!user) {
    return (
      <div className="container" style={{ maxWidth: 420 }}>
        <div className="card">
          <h2>SpendLedger — {mode === "login" ? "Login" : "Register"}</h2>
          {error && <div className="error">{error}</div>}
          <form onSubmit={handleAuth}>
            <input
              type="email"
              placeholder="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
            <input
              type="password"
              placeholder="Password (min 8 chars)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={8}
              required
            />
            <button type="submit">
              {mode === "login" ? "Log In" : "Create Account"}
            </button>
          </form>
          <p style={{ marginTop: "1rem" }}>
            <button
              className="secondary"
              type="button"
              onClick={() => {
                setError(null);
                setMode(mode === "login" ? "register" : "login");
              }}
            >
              {mode === "login"
                ? "Need an account? Register"
                : "Have an account? Login"}
            </button>
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="container">
      <div className="card row between">
        <div>
          <strong>SpendLedger</strong> — {user.email}
        </div>
        <div className="row">
          <label>
            Month:{" "}
            <input
              type="month"
              value={month}
              onChange={(e) => setMonth(e.target.value)}
            />
          </label>
          <button className="secondary" onClick={handleLogout}>
            Logout
          </button>
        </div>
      </div>

      {error && <div className="error">{error}</div>}

      <div className="card">
        <h3>Monthly Budget Guard ({month})</h3>
        {summary.length === 0 ? (
          <p>No budgets set for {month} yet.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Category</th>
                <th>Limit</th>
                <th>Spent</th>
                <th>Remaining</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {summary.map((item) => (
                <tr key={item.category}>
                  <td>{item.category}</td>
                  <td>₹{item.limit_amount}</td>
                  <td>₹{item.spent}</td>
                  <td>₹{item.remaining}</td>
                  <td>
                    <span className={`badge ${item.status}`}>{item.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Set Monthly Budget</h3>
          <form onSubmit={handleAddBudget}>
            <input
              placeholder="Category (e.g. Food)"
              value={budgetCat}
              onChange={(e) => setBudgetCat(e.target.value)}
              required
            />
            <input
              type="number"
              step="0.01"
              min="0.01"
              placeholder="Monthly Limit (₹)"
              value={budgetLimit}
              onChange={(e) => setBudgetLimit(e.target.value)}
              required
            />
            <button type="submit">Add Budget</button>
          </form>
        </div>

        <div className="card">
          <h3>Add Expense</h3>
          <form onSubmit={handleAddExpense}>
            <input
              placeholder="Title (e.g. Lunch)"
              value={expTitle}
              onChange={(e) => setExpTitle(e.target.value)}
              required
            />
            <input
              placeholder="Category (e.g. Food)"
              value={expCat}
              onChange={(e) => setExpCat(e.target.value)}
              required
            />
            <input
              type="number"
              step="0.01"
              min="0.01"
              placeholder="Amount (₹)"
              value={expAmount}
              onChange={(e) => setExpAmount(e.target.value)}
              required
            />
            <input
              type="date"
              value={expDate}
              onChange={(e) => setExpDate(e.target.value)}
              required
            />
            <button type="submit">Add Expense</button>
          </form>
        </div>
      </div>

      <div className="card">
        <h3>Expenses ({month})</h3>
        {expenses.length === 0 ? (
          <p>No expenses recorded for {month}.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Title</th>
                <th>Category</th>
                <th>Amount</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {expenses.map((exp) => (
                <tr key={exp.id}>
                  <td>{exp.spent_on}</td>
                  <td>{exp.title}</td>
                  <td>{exp.category}</td>
                  <td>₹{exp.amount}</td>
                  <td>
                    <button
                      className="danger"
                      onClick={() => handleDeleteExpense(exp.id)}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}