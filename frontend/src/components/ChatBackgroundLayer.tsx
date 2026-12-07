import { useAuth } from "@/context/AuthContext";
import { useChatBackground } from "@/lib/chatBackground";

// Liegt hinter dem Chat (Elternelement: relative + isolate), fängt keine Klicks ab.
export function ChatBackgroundLayer() {
  const { user } = useAuth();
  const bg = useChatBackground(user?.id);
  if (!bg) return null;
  return (
    <div
      aria-hidden
      data-testid="chat-background"
      className="pointer-events-none absolute inset-0 -z-10 bg-cover bg-center bg-no-repeat"
      style={{ backgroundImage: `url("${bg.src}")`, opacity: bg.opacity / 100 }}
    />
  );
}
