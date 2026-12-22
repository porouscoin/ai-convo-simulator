const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

// Every call that touches a user's data sends their Supabase access token.
// The backend verifies it and decides who the caller is, so the browser can
// never ask for another user's data by changing an id in the URL.
function authHeaders(accessToken: string): HeadersInit {
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${accessToken}`,
  };
}

export async function fetchScenarios(category?: string): Promise<Response> {
  const url = category
    ? `${API_URL}/api/scenarios?category=${category}`
    : `${API_URL}/api/scenarios`;
  return fetch(url);
}

export async function fetchScenario(id: string): Promise<Response> {
  return fetch(`${API_URL}/api/scenarios/${id}`);
}

export async function createSession(
  body: {
    scenario_id: string;
    personality_type: string;
    difficulty: string;
    language: string;
    context: string;
    user_goal: string;
  },
  accessToken: string
): Promise<Response> {
  return fetch(`${API_URL}/api/sessions`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(body),
  });
}

export async function updateSession(
  sessionId: string,
  status: "completed" | "abandoned",
  accessToken: string
): Promise<Response> {
  return fetch(`${API_URL}/api/sessions/${sessionId}`, {
    method: "PATCH",
    headers: authHeaders(accessToken),
    body: JSON.stringify({ status }),
  });
}

export async function fetchSession(sessionId: string, accessToken: string): Promise<Response> {
  return fetch(`${API_URL}/api/sessions/${sessionId}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export async function fetchUserSessions(accessToken: string): Promise<Response> {
  return fetch(`${API_URL}/api/sessions`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export async function streamChatFetch(
  body: {
    session_id: string;
    message: string;
    conversation_history: Array<{ role: string; content: string }>;
    scenario_title: string;
    personality_type: string;
    difficulty: string;
    context: string;
    user_goal: string;
    language: "english" | "roman_urdu";
  },
  accessToken: string
): Promise<Response> {
  return fetch(`${API_URL}/api/chat`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(body),
  });
}

export async function generateFeedback(
  body: {
    session_id: string;
    conversation_history: Array<{ role: string; content: string }>;
    scenario_title: string;
    personality_type: string;
    user_goal: string;
    language: "english" | "roman_urdu";
  },
  accessToken: string
): Promise<Response> {
  return fetch(`${API_URL}/api/feedback`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(body),
  });
}

export async function fetchFeedback(sessionId: string, accessToken: string): Promise<Response> {
  return fetch(`${API_URL}/api/feedback/${sessionId}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}
