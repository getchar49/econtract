import { getBackendBaseURL } from "../config";
import { fetchWithBotId } from "../api/fetch";

import type { UserMemory } from "./types";

/**
 * Thrown when the backend returns 404 for a bot's memory file.
 */
export class MemoryNotFoundError extends Error {
  constructor(public readonly botId: string) {
    super(`No memory found for bot '${botId}'`);
    this.name = "MemoryNotFoundError";
  }
}

export async function loadMemory() {
  const memory = await fetchWithBotId(`${getBackendBaseURL()}/api/memory`);
  const json = await memory.json();
  return json as UserMemory;
}

/**
 * Fetch memory data for an explicit botId.
 * Throws MemoryNotFoundError on 404, generic Error otherwise.
 */
export async function fetchBotMemory(botId: string): Promise<UserMemory> {
  const res = await fetchWithBotId(
    `${getBackendBaseURL()}/api/memory/by-bot/${encodeURIComponent(botId)}`,
  );
  if (res.status === 404) {
    throw new MemoryNotFoundError(botId);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(
      (body as { detail?: string }).detail ?? `HTTP ${res.status}`,
    );
  }
  return res.json() as Promise<UserMemory>;
}
