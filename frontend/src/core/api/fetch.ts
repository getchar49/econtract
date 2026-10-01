import { getLocalSettings } from "../settings/local";

export function getBotId(): string {
  const settings = getLocalSettings();
  return (settings.context?.bot_id as string) || "12341234";
}

export async function fetchWithBotId(
  input: RequestInfo | URL,
  init?: RequestInit,
): Promise<Response> {
  const headers = new Headers(init?.headers);
  headers.set("X-Bot-Id", getBotId());

  return fetch(input, {
    ...init,
    headers,
  });
}
