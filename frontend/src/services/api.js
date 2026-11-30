let accessToken = "";
let refreshing;
export const setToken = (token) => {
  accessToken = token;
};

async function refreshToken() {
  if (!refreshing)
    refreshing = fetch("/api/auth/refresh", {
      method: "POST",
      credentials: "include",
      headers: { "X-PAIS-CSRF": "1" },
    })
      .then(async (response) => {
        if (!response.ok) throw new Error("Please sign in to continue");
        const result = await response.json();
        setToken(result.access_token);
        return result;
      })
      .finally(() => {
        refreshing = undefined;
      });
  return refreshing;
}
export async function restoreSession() {
  return refreshToken();
}

export async function request(path, options = {}, retry = true) {
  const isForm = options.body instanceof FormData;
  const response = await fetch("/api" + path, {
    ...options,
    credentials: "include",
    headers: {
      ...(isForm ? {} : { "Content-Type": "application/json" }),
      ...(accessToken ? { Authorization: "Bearer " + accessToken } : {}),
      ...options.headers,
    },
    body: options.body && !isForm ? JSON.stringify(options.body) : options.body,
  });
  if (response.status === 401 && retry && !path.startsWith("/auth/")) {
    await refreshToken();
    return request(path, options, false);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Request failed (" + response.status + ")",
    );
  }
  return response;
}
export const api = async (path, options) =>
  (await request(path, options)).json();

export async function readEvents(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, "\n");
      let boundary;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const lines = block.split("\n");
        const event = lines
          .find((l) => l.startsWith("event:"))
          ?.slice(6)
          .trim();
        const data = lines
          .filter((l) => l.startsWith("data:"))
          .map((l) => l.slice(5).trimStart())
          .join("\n");
        if (event && data) onEvent(event, JSON.parse(data));
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
}
