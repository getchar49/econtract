import { useCallback, useLayoutEffect, useState } from "react";

import {
  DEFAULT_LOCAL_SETTINGS,
  getLocalSettings,
  saveLocalSettings,
  type LocalSettings,
} from "./local";

const subscribers = new Set<(settings: LocalSettings) => void>();
let globalState: LocalSettings | undefined;

function notifySubscribers(settings: LocalSettings) {
  globalState = settings;
  subscribers.forEach((callback) => callback(settings));
}

if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === "deerflow.local-settings") {
      notifySubscribers(getLocalSettings());
    }
  });
}

export function useLocalSettings(): [
  LocalSettings,
  (
    key: keyof LocalSettings,
    value: Partial<LocalSettings[keyof LocalSettings]>,
  ) => void,
] {
  const [mounted, setMounted] = useState(false);
  const [state, setState] = useState<LocalSettings>(DEFAULT_LOCAL_SETTINGS);

  useLayoutEffect(() => {
    const current = getLocalSettings();
    globalState = current;
    setState(current);
    setMounted(true);

    const handler = (newSettings: LocalSettings) => {
      setState(newSettings);
    };
    subscribers.add(handler);
    return () => {
      subscribers.delete(handler);
    };
  }, [mounted]);

  const setter = useCallback(
    (
      key: keyof LocalSettings,
      value: Partial<LocalSettings[keyof LocalSettings]>,
    ) => {
      if (!mounted) return;
      const prev = getLocalSettings();
      const newState = {
        ...prev,
        [key]: {
          ...prev[key],
          ...value,
        },
      };
      saveLocalSettings(newState);
      notifySubscribers(newState);
    },
    [mounted],
  );
  return [state, setter];
}

