// Camada única de comunicação com o backend (FastAPI).
// Se a porta ou host do backend mudar, é só ajustar aqui.
const BASE_URL = "http://127.0.0.1:8000";

async function request(path, options) {
  const response = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Erro ${response.status} ao chamar ${path}`);
  }

  return response.json();
}

export function listProblems() {
  return request("/problems");
}

export function getProblem(slug) {
  return request(`/problems/${slug}`);
}

export function submitProblem(slug, code) {
  return request(`/problems/${slug}/submit`, {
    method: "POST",
    body: JSON.stringify({ code }),
  });
}
