import { useEffect, useState } from "react";
import { getHealth } from "../shared/api/health";

export function App() {
  const [status, setStatus] = useState("Проверка соединения");
  useEffect(() => {
    const controller = new AbortController();
    getHealth(controller.signal)
      .then(ok => { if (!controller.signal.aborted) setStatus(ok ? "Сервер доступен" : "Сервер недоступен"); })
      .catch(() => { if (!controller.signal.aborted) setStatus("Сервер недоступен"); });
    return () => controller.abort();
  }, []);
  return (
    <main>
      <p className="eyebrow">CENSORLY / FOUNDATION</p>
      <h1>Цензурка</h1>
      <p>Основа проекта. Игровые механики появятся на следующих этапах.</p>
      <p role="status">{status}</p>
    </main>
  );
}
