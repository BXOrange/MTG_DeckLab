// Loaded before views mount so player-scoped requests never run in singleplay.
let singleplay = false;
// Keep startup usable when a configured server accepts no connections.
const RUNTIME_CONFIG_TIMEOUT_MS = 5000;

export function isSingleplay() {
  return singleplay;
}

export async function loadRuntimeConfig(serverUrl) {
  try {
    const response = await fetch(`${serverUrl}/api/runtime-config`, {
      signal: AbortSignal.timeout(RUNTIME_CONFIG_TIMEOUT_MS),
    });
    if (response.ok) singleplay = (await response.json()).singleplay === true;
  } catch {
    // Keep the connection settings accessible when the backend is unavailable.
  }
}
