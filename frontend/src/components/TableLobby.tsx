import { useEffect, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

interface TableSummary {
  id: string;
  name: string;
  small_blind: number;
  big_blind: number;
  max_seats: number;
  seated_count: number;
}

export function TableLobby({
  authToken,
  nickname,
  onJoinTable,
}: {
  authToken: string;
  nickname: string;
  onJoinTable: (tableId: string) => void;
}) {
  const [tables, setTables] = useState<TableSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [showCreateForm, setShowCreateForm] = useState(false);
  const [name, setName] = useState("Домашний стол");
  const [smallBlind, setSmallBlind] = useState(25);
  const [bigBlind, setBigBlind] = useState(50);
  const [maxSeats, setMaxSeats] = useState(6);
  const [creating, setCreating] = useState(false);

  const [manualId, setManualId] = useState("");

  async function loadTables() {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_URL}/api/tables`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (!res.ok) throw new Error(`Сервер ответил ${res.status}`);
      setTables(await res.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось загрузить список столов");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTables();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function createTable() {
    setError(null);
    setCreating(true);
    try {
      const res = await fetch(`${API_URL}/api/tables`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
        body: JSON.stringify({ name, small_blind: smallBlind, big_blind: bigBlind, max_seats: maxSeats }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `Сервер ответил ${res.status}`);
      }
      const table: TableSummary = await res.json();
      onJoinTable(table.id); // сразу заходим за только что созданный стол
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось создать стол");
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="lobby">
      <h2>Привет, {nickname}!</h2>

      <div className="lobby-tables">
        <div className="lobby-header">
          <h3>Доступные столы</h3>
          <button onClick={loadTables} disabled={loading}>
            Обновить
          </button>
        </div>

        {loading && <div className="empty-hint">Загрузка...</div>}
        {!loading && tables.length === 0 && (
          <div className="empty-hint">Столов пока нет — создай первый ниже.</div>
        )}

        {tables.map((t) => (
          <div key={t.id} className="table-row">
            <div>
              <div className="table-name">{t.name}</div>
              <div className="table-meta">
                Блайнды {t.small_blind}/{t.big_blind} · {t.seated_count}/{t.max_seats} игроков
              </div>
            </div>
            <button onClick={() => onJoinTable(t.id)}>Присоединиться</button>
          </div>
        ))}
      </div>

      <div className="lobby-create">
        <button onClick={() => setShowCreateForm((v) => !v)}>
          {showCreateForm ? "Отменить" : "+ Создать стол"}
        </button>

        {showCreateForm && (
          <div className="create-form">
            <input placeholder="Название стола" value={name} onChange={(e) => setName(e.target.value)} />
            <div className="create-form-row">
              <label>
                SB
                <input
                  type="number"
                  min={1}
                  value={smallBlind}
                  onChange={(e) => setSmallBlind(Number(e.target.value))}
                />
              </label>
              <label>
                BB
                <input
                  type="number"
                  min={2}
                  value={bigBlind}
                  onChange={(e) => setBigBlind(Number(e.target.value))}
                />
              </label>
              <label>
                Мест
                <input
                  type="number"
                  min={2}
                  max={9}
                  value={maxSeats}
                  onChange={(e) => setMaxSeats(Number(e.target.value))}
                />
              </label>
            </div>
            <button onClick={createTable} disabled={creating || !name.trim()}>
              {creating ? "Создаём..." : "Создать и войти за стол"}
            </button>
          </div>
        )}
      </div>

      <details className="lobby-manual">
        <summary>Есть ID стола от друга?</summary>
        <div className="manual-join">
          <input placeholder="ID стола" value={manualId} onChange={(e) => setManualId(e.target.value)} />
          <button onClick={() => manualId.trim() && onJoinTable(manualId.trim())}>Присоединиться</button>
        </div>
      </details>

      {error && <div className="error">{error}</div>}
    </div>
  );
}
