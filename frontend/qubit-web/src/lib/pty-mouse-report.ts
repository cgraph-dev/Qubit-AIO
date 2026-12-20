// xterm.js SGR mouse tracking emits raw CSI reports (`\x1b[<...`) that look
// like ordinary bytes to the backend. Chat drops these reports instead of
// forwarding them into the PTY; keyboard input, paste, and resize still work.
export const SGR_MOUSE_RE = /^\x1b\[<(\d+);(\d+);(\d+)([Mm])$/;
