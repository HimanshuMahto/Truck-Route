import { useEffect, useState } from "react";

const QUERY = "(prefers-color-scheme: dark)";

export function useDark(): boolean {
  const [dark, setDark] = useState(() => window.matchMedia?.(QUERY).matches ?? false);
  useEffect(() => {
    const mq = window.matchMedia?.(QUERY);
    if (!mq) return;
    const on = (e: MediaQueryListEvent) => setDark(e.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return dark;
}

export const MAP_INK = { light: { casing: "#ffffff", selected: "#1c2227", dot: "#ffffff" }, dark: { casing: "#5d6661", selected: "#f1f3f0", dot: "#1d201f" } };
