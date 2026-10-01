import { getBackendBaseURL } from "../config";
import { fetchWithBotId } from "../api/fetch";

import type { Model } from "./types";

export async function loadModels() {
  const res = await fetchWithBotId(`${getBackendBaseURL()}/api/models`);
  const { models } = (await res.json()) as { models: Model[] };
  return models;
}
