const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");
const EVALUATION_TOKEN_KEY = "twiggy.evaluation.token";

let evaluationTokenRequest = null;

function requireApiBaseUrl() {
  if (!API_BASE_URL) {
    throw new Error(
      "API configuration is missing. Set VITE_API_BASE_URL for this frontend deployment."
    );
  }
}

async function createEvaluationToken() {
  requireApiBaseUrl();

  const response = await fetch(`${API_BASE_URL}/api/eval/token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      diet: "veg",
      allergens: [],
      city: "Bengaluru",
      budget: 500,
    }),
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok || typeof data.token !== "string" || !data.token) {
    const message =
      data?.detail || data?.error || "Unable to start a Twiggy evaluation session.";
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }

  sessionStorage.setItem(EVALUATION_TOKEN_KEY, data.token);
  return data.token;
}

function getEvaluationToken() {
  requireApiBaseUrl();

  const existingToken = sessionStorage.getItem(EVALUATION_TOKEN_KEY);
  if (existingToken) return Promise.resolve(existingToken);

  // Share one token-creation request when the app starts several API calls at once.
  if (!evaluationTokenRequest) {
    evaluationTokenRequest = createEvaluationToken().finally(() => {
      evaluationTokenRequest = null;
    });
  }
  return evaluationTokenRequest;
}

async function authorizedFetch(endpoint, options = {}, retryUnauthorized = true) {
  const token = await getEvaluationToken();
  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers,
  });

  // If a per-session evaluator token expires, issue a fresh one once.
  if (response.status === 401 && retryUnauthorized) {
    sessionStorage.removeItem(EVALUATION_TOKEN_KEY);
    return authorizedFetch(endpoint, options, false);
  }

  return response;
}

async function readResponse(response, fallbackMessage) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const errorMessage =
      data?.detail || data?.error?.message || data?.error || fallbackMessage;
    throw new Error(
      typeof errorMessage === "string" ? errorMessage : JSON.stringify(errorMessage)
    );
  }
  return data;
}

export async function sendChatMessage(message, conversationId = null) {
  const response = await authorizedFetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id: conversationId, message }),
  });
  return readResponse(response, "Unable to contact Genie.");
}

export async function fetchRestaurants() {
  const response = await authorizedFetch("/api/restaurants?limit=20");
  const data = await readResponse(response, "Unable to load restaurants.");
  if (!Array.isArray(data)) {
    throw new Error("Unexpected restaurant data received from the server.");
  }
  return data;
}

export async function fetchRestaurantMenu(restaurantId) {
  const response = await authorizedFetch(
    `/api/restaurants/${encodeURIComponent(restaurantId)}/menu`
  );
  return readResponse(response, "Unable to load the restaurant menu.");
}

export async function addDishToCart(dishId, quantity = 1) {
  const response = await authorizedFetch("/api/cart/items", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dish_id: dishId, quantity, replace_cart: false }),
  });
  return readResponse(response, "Unable to add this dish to your cart.");
}

export async function fetchCart() {
  const response = await authorizedFetch("/api/cart");
  return readResponse(response, "Unable to load your cart.");
}

export async function updateCartItem(dishId, quantity) {
  const response = await authorizedFetch(
    `/api/cart/items/${encodeURIComponent(dishId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quantity }),
    }
  );
  return readResponse(response, "Unable to update your cart.");
}

async function authenticatedGet(endpoint, fallbackMessage) {
  const response = await authorizedFetch(endpoint);
  return readResponse(response, fallbackMessage);
}

export async function fetchProfile() {
  return authenticatedGet("/api/profile", "Unable to load your profile.");
}

export async function fetchOrders() {
  const data = await authenticatedGet("/api/orders", "Unable to load your orders.");
  if (!Array.isArray(data)) {
    throw new Error("Unexpected order history received from the server.");
  }
  return data;
}

async function orderRequest(endpoint, payload) {
  const response = await authorizedFetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return readResponse(response, "Checkout request failed.");
}

export async function previewOrder() {
  return orderRequest("/api/orders/preview", {});
}

export async function approveHighValueOrder(confirmationId) {
  return orderRequest("/api/orders/approve-high-value", {
    confirmation_id: confirmationId,
  });
}

export async function placeOrder(confirmationId) {
  return orderRequest("/api/orders/place", {
    confirmation_id: confirmationId,
  });
}
