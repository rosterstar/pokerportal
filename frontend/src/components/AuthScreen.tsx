import { useState } from "react";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

export interface AuthResult {
  access_token: string;
  user_id: string;
  nickname: string;
  balance: number;
}

export function AuthScreen({ onAuthenticated }: { onAuthenticated: (r: AuthResult) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [nickname, setNickname] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit() {
    setError(null);
    if (!nickname.trim() || !password) {
      setError("Заполни никнейм и пароль");
      return;
    }
    setLoading(true);
    try {
      const endpoint = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const res = await fetch(`${API_URL}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nickname: nickname.trim(), password }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `Сервер ответил ${res.status}`);
      }
      const data: AuthResult = await res.json();
      onAuthenticated(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось выполнить запрос");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-screen">
      <h1>Poker Portal</h1>

      <div className="auth-tabs">
        <button
          className={mode === "login" ? "active" : ""}
          onClick={() => {
            setMode("login");
            setError(null);
          }}
        >
          Вход
        </button>
        <button
          className={mode === "register" ? "active" : ""}
          onClick={() => {
            setMode("register");
            setError(null);
          }}
        >
          Регистрация
        </button>
      </div>

      <input
        placeholder="Никнейм"
        value={nickname}
        onChange={(e) => setNickname(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && submit()}
      />
      <input
        placeholder="Пароль"
        type="password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && submit()}
      />

      <button onClick={submit} disabled={loading}>
        {loading ? "Подождите..." : mode === "login" ? "Войти" : "Зарегистрироваться"}
      </button>

      {error && <div className="error">{error}</div>}
    </div>
  );
}
