import { useEffect, useState } from "react";
import { AdminPage } from "./pages/AdminPage";
import { ChatPage } from "./pages/ChatPage";

export function App() {
  const [path, setPath] = useState(() => window.location.pathname);

  useEffect(() => {
    const onPopState = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = (nextPath: string) => {
    if (nextPath !== window.location.pathname) {
      window.history.pushState({}, "", nextPath);
      setPath(nextPath);
    }
  };

  if (path.startsWith("/admin")) {
    return <AdminPage onNavigate={navigate} />;
  }
  return <ChatPage onNavigate={navigate} />;
}

export default App;
