import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles/main.css";

// Без React.StrictMode: в dev-режиме он намеренно монтирует компоненты дважды
// подряд, чтобы ловить побочные эффекты — но LiveKitRoom интерпретирует это
// как реальное подключение+отключение ("Client initiated disconnect") и может
// застрять в состоянии ошибки. Для видео-звонков это ложное срабатывание того
// не стоит.
ReactDOM.createRoot(document.getElementById("root")!).render(<App />);
