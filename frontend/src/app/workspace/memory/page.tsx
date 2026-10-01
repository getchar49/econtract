import type { Metadata } from "next";

import { BotMemoryViewer } from "@/components/workspace/bot-memory-viewer";

export const metadata: Metadata = {
  title: "Bot Memory Viewer | DeerFlow",
  description:
    "Inspect and explore the persisted memory for any bot by entering its ID.",
};

export default function MemoryViewerPage() {
  return (
    <div className="flex h-full flex-col overflow-y-auto">
      <BotMemoryViewer />
    </div>
  );
}
