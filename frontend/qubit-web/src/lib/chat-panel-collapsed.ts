const CHAT_PANEL_COLLAPSED_KEY = "qubit-chat-panel-collapsed";

export function readChatPanelCollapsed(): boolean {
  try {
    return localStorage.getItem(CHAT_PANEL_COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeChatPanelCollapsed(collapsed: boolean): void {
  try {
    localStorage.setItem(CHAT_PANEL_COLLAPSED_KEY, collapsed ? "1" : "0");
  } catch {
    /* storage unavailable: state still lives in React */
  }
}

export function toggleChatPanelCollapsed(previous: boolean): boolean {
  const next = !previous;
  writeChatPanelCollapsed(next);
  return next;
}
