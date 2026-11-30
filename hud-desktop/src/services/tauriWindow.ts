function isTauriEnv(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

export async function toggleAlwaysOnTop(enabled: boolean): Promise<boolean> {
  if (!isTauriEnv()) return enabled;
  try {
    const { getCurrentWindow } = await import("@tauri-apps/api/window");
    await getCurrentWindow().setAlwaysOnTop(enabled);
    return enabled;
  } catch {
    return enabled;
  }
}

export async function minimizeHudWindow(): Promise<void> {
  if (!isTauriEnv()) return;
  try {
    const { getCurrentWindow } = await import("@tauri-apps/api/window");
    await getCurrentWindow().minimize();
  } catch {
    // No-op outside Tauri
  }
}

export async function closeHudWindow(): Promise<void> {
  if (!isTauriEnv()) return;
  try {
    const { getCurrentWindow } = await import("@tauri-apps/api/window");
    await getCurrentWindow().close();
  } catch {
    // No-op outside Tauri
  }
}
