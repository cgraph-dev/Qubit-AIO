import "./MangaChatLoader.css";

/** Keep the indicator inside the row even at large text sizes. */
export function MangaChatLoader({
  label = "Loading conversation…",
  size = "md",
}: { label?: string; size?: "md" | "inline" }) {
  const pulse = <span className="qchat-pulse" aria-hidden="true"><i /><i /><i /></span>;
  if (size === "inline") return pulse;
  return (
    <div className="qchat-loading" role="status" data-testid="manga-chat-loader">
      {pulse}{label}
    </div>
  );
}
