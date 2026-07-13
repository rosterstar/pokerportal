import { useState } from "react";
import { AuthScreen, AuthResult } from "./components/AuthScreen";
import { TableLobby } from "./components/TableLobby";
import { PokerTable } from "./components/PokerTable";
import { VideoRoom } from "./components/VideoRoom";
import { useSocket } from "./hooks/useSocket";

interface AuthState {
  access_token: string;
  user_id: string;
  nickname: string;
}

export default function App() {
  const [auth, setAuth] = useState<AuthState | null>(null);

  const { connected, tableState, chatLog, error, joinTable, startHand, sendAction, sendChat } = useSocket(
    auth?.user_id ?? null,
    auth?.nickname ?? null,
  );

  function handleAuthenticated(r: AuthResult) {
    setAuth({ access_token: r.access_token, user_id: r.user_id, nickname: r.nickname });
  }

  if (!auth) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  if (!tableState) {
    return (
      <>
        <TableLobby authToken={auth.access_token} nickname={auth.nickname} onJoinTable={joinTable} />
        {!connected && <div className="hint">Подключение к серверу...</div>}
        {error && <div className="error">{error}</div>}
      </>
    );
  }

  return (
    <div className="app">
      <VideoRoom tableId={tableState.table_id} authToken={auth.access_token} />
      <PokerTable state={tableState} onStartHand={startHand} onAction={sendAction} />
      <div className="chat">
        <div className="chat-log">
          {chatLog.map((m, i) => (
            <div key={i}>
              <b>{m.nickname}:</b> {m.text}
            </div>
          ))}
        </div>
        <ChatInput onSend={sendChat} />
      </div>
      {error && <div className="error">{error}</div>}
    </div>
  );
}

function ChatInput({ onSend }: { onSend: (text: string) => void }) {
  const [text, setText] = useState("");
  return (
    <div className="chat-input">
      <input
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && text.trim()) {
            onSend(text);
            setText("");
          }
        }}
      />
    </div>
  );
}
