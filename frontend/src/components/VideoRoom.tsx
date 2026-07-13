import "@livekit/components-styles";
import { GridLayout, LiveKitRoom, ParticipantTile, useTracks } from "@livekit/components-react";
import { Track } from "livekit-client";
import { useCallback, useEffect, useState } from "react";

const LIVEKIT_URL = import.meta.env.VITE_LIVEKIT_URL || "ws://localhost:7880";
const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

function VideoGrid() {
  const tracks = useTracks([Track.Source.Camera, Track.Source.Microphone]);
  return (
    <GridLayout tracks={tracks} style={{ height: "220px" }}>
      <ParticipantTile />
    </GridLayout>
  );
}

export function VideoRoom({ tableId, authToken }: { tableId: string; authToken: string }) {
  const [livekitToken, setLivekitToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  const fetchToken = useCallback(() => {
    setError(null);
    fetch(`${API_URL}/api/livekit/token/${tableId}`, {
      headers: { Authorization: `Bearer ${authToken}` },
    })
      .then(async (r) => {
        if (!r.ok) {
          const body = await r.text().catch(() => "");
          throw new Error(`Сервер ответил ${r.status}: ${body.slice(0, 200)}`);
        }
        return r.json();
      })
      .then((data) => {
        if (!data.token) throw new Error("В ответе сервера нет поля token");
        setLivekitToken(data.token);
      })
      .catch((e: Error) => {
        // Раньше ошибка здесь просто проглатывалась, и компонент вечно
        // показывал "Подключение к видео...", даже если запрос давно упал —
        // теперь видно, что именно пошло не так.
        setError(e.message || "Не удалось получить видео-токен");
      });
  }, [tableId, authToken]);

  useEffect(() => {
    fetchToken();
  }, [fetchToken, attempt]);

  if (error) {
    return (
      <div className="video-error">
        <div>Видео недоступно: {error}</div>
        <button onClick={() => setAttempt((n) => n + 1)}>Повторить попытку</button>
      </div>
    );
  }

  if (!livekitToken) return <div>Подключение к видео...</div>;

  return (
    <LiveKitRoom
      serverUrl={LIVEKIT_URL}
      token={livekitToken}
      connect
      video
      audio
      onError={(e) => {
        // "Client initiated disconnect" — штатное событие (например, сам
        // компонент размонтировался при уходе со стола), а не реальный сбой
        // соединения. Блокировать из-за него весь экран видео не нужно.
        if (e.message?.toLowerCase().includes("client initiated disconnect")) return;
        setError(`Ошибка LiveKit-соединения: ${e.message}`);
      }}
    >
      <VideoGrid />
    </LiveKitRoom>
  );
}
