// Tiny hash router: #/, #/sessions, #/sessions/<id>, #/tickets, #/logs, #/drills.
// Hash routes need no server rewrites, so FastAPI's static mount serves every screen.
import { useEffect, useState } from "react";

const current = () => window.location.hash.slice(1) || "/";

export function useHashRoute(): string {
  const [path, setPath] = useState(current);
  useEffect(() => {
    const onChange = () => setPath(current());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return path;
}

export function href(path: string): string {
  return `#${path}`;
}
