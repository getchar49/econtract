import { getBackendBaseURL } from "../config";
import type { AgentThread } from "../threads";
import { getBotId } from "../api/fetch";

export function urlOfArtifact({
  filepath,
  threadId,
  download = false,
  isMock = false,
  botId,
}: {
  filepath: string;
  threadId: string;
  download?: boolean;
  isMock?: boolean;
  botId?: string;
}) {
  const targetBotId = botId || getBotId();
  if (isMock) {
    return `${getBackendBaseURL()}/mock/api/threads/${threadId}/artifacts${filepath}${download ? "?download=true" : ""}`;
  }
  return `${getBackendBaseURL()}/api/${targetBotId}/threads/${threadId}/artifacts${filepath}${download ? "?download=true" : ""}`;
}

export function extractArtifactsFromThread(thread: AgentThread) {
  return thread.values.artifacts ?? [];
}

export function resolveArtifactURL(absolutePath: string, threadId: string, botId?: string) {
  const targetBotId = botId || getBotId();
  return `${getBackendBaseURL()}/api/${targetBotId}/threads/${threadId}/artifacts${absolutePath}`;
}
