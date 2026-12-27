
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

const EVALUATION_TOKEN_KEY = "twiggy.evaluation.token";

let evaluationTokenRequest = null;


// ============================================================
// GENERAL API HELPERS
// ============================================================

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

    throw new Error(
      typeof message === "string" ? message : JSON.stringify(message)
    );
  }

  sessionStorage.setItem(EVALUATION_TOKEN_KEY, data.token);
  return data.token;
}


function getEvaluationToken() {
  requireApiBaseUrl();

  const existingToken = sessionStorage.getItem(EVALUATION_TOKEN_KEY);

  if (existingToken) {
    return Promise.resolve(existingToken);
  }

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
      typeof errorMessage === "string"
        ? errorMessage
        : JSON.stringify(errorMessage)
    );
  }

  return data;
}


// ============================================================
// GENIE CHAT
// ============================================================

export async function sendChatMessage(message, conversationId = null) {
  const response = await authorizedFetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      conversation_id: conversationId,
      message,
    }),
  });

  return readResponse(response, "Unable to contact Genie.");
}


// ============================================================
// RESTAURANTS AND MENUS
// ============================================================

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


// ============================================================
// INDIVIDUAL CART
// ============================================================

export async function addDishToCart(dishId, quantity = 1) {
  const response = await authorizedFetch("/api/cart/items", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      dish_id: dishId,
      quantity,
      replace_cart: false,
    }),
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


// ============================================================
// USER PROFILE AND ORDER HISTORY
// ============================================================

async function authenticatedGet(endpoint, fallbackMessage) {
  const response = await authorizedFetch(endpoint);
  return readResponse(response, fallbackMessage);
}


export async function fetchProfile() {
  return authenticatedGet("/api/profile", "Unable to load your profile.");
}


export async function updateProfile(updates) {
  const response = await authorizedFetch("/api/profile", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(updates),
  });

  return readResponse(response, "Unable to update your profile.");
}


export async function fetchOrders() {
  const data = await authenticatedGet("/api/orders", "Unable to load your orders.");

  if (!Array.isArray(data)) {
    throw new Error("Unexpected order history received from the server.");
  }

  return data;
}


// ============================================================
// INDIVIDUAL CHECKOUT
// ============================================================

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


// ============================================================
// HOST MODE — SESSION STORAGE
// ============================================================

function groupGuestTokenKey(groupId) {
  return `twiggy.group.${groupId}.access_token`;
}


function groupGuestInviteSessionKey(inviteToken) {
  return `twiggy.group.invite.${inviteToken}.session`;
}


export function getSavedGroupGuestSession(inviteToken) {
  if (!inviteToken) return null;

  try {
    const saved = JSON.parse(
      sessionStorage.getItem(groupGuestInviteSessionKey(inviteToken)) || "null"
    );

    if (!saved?.group_id) return null;

    const token = sessionStorage.getItem(
      groupGuestTokenKey(saved.group_id)
    );

    if (!token) return null;

    if (saved.expires_at) {
  const expiry = saved.expires_at;

  // SQLite timestamps without timezone information are UTC.
  const hasTimezone = /(?:Z|[+-]\d{2}:\d{2})$/i.test(expiry);

  const expiryTimestamp = Date.parse(
    hasTimezone ? expiry : `${expiry}Z`
  );

  if (
    Number.isFinite(expiryTimestamp) &&
    expiryTimestamp <= Date.now()
  ) {
    clearGroupGuestSession(saved.group_id, inviteToken);
    return null;
  }
}

    return saved;
  } catch {
    return null;
  }
}


export function clearGroupGuestSession(groupId, inviteToken) {
  if (groupId) {
    sessionStorage.removeItem(groupGuestTokenKey(groupId));
  }

  if (inviteToken) {
    sessionStorage.removeItem(groupGuestInviteSessionKey(inviteToken));
  }
}


// ============================================================
// HOST MODE — GROUP CREATION AND JOINING
// ============================================================

export async function createGroupSession({
  restaurantId,
  hostPin,
  maxGuests = 20,
  expiresInMinutes = 240,
}) {
  const response = await authorizedFetch("/api/groups", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      restaurant_id: restaurantId,
      host_pin: hostPin,
      max_guests: maxGuests,
      expires_in_minutes: expiresInMinutes,
    }),
  });

  return readResponse(response, "Unable to create the group.");
}


// Guests join using the invitation token.
// This request does not use the host's authorization token.

export async function joinGroupSession({
  inviteToken,
  displayName,
  diet,
  allergens = [],
}) {
  requireApiBaseUrl();

  const response = await fetch(`${API_BASE_URL}/api/groups/join`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      invite_token: inviteToken,
      display_name: displayName,
      diet,
      allergens,
    }),
  });

  const data = await readResponse(
    response,
    "Unable to join the group."
  );

  if (
    typeof data.group_id !== "string" ||
    typeof data.access_token !== "string" ||
    !data.access_token
  ) {
    throw new Error("The server returned an invalid guest session.");
  }

  // Store the guest token separately from the host token.
  sessionStorage.setItem(
    groupGuestTokenKey(data.group_id),
    data.access_token
  );

  // Remove the raw token from the object returned to the UI.
  const guestSession = { ...data };
  delete guestSession.access_token;

  // Store the invitation-to-session mapping for URL refresh restoration.
  sessionStorage.setItem(
    groupGuestInviteSessionKey(inviteToken),
    JSON.stringify(guestSession)
  );

  return guestSession;
}


export function buildGroupInviteUrl(invitePath) {
  if (typeof invitePath !== "string" || !invitePath.trim()) {
    throw new Error("Invalid group invitation path.");
  }

  const path = invitePath.startsWith("/")
    ? invitePath
    : `/${invitePath}`;

  return `${window.location.origin}${path}`;
}


// ============================================================
// HOST MODE — GUEST AUTHENTICATION
// ============================================================

async function groupGuestFetch(groupId, endpoint, options = {}) {
  requireApiBaseUrl();

  const token = sessionStorage.getItem(
    groupGuestTokenKey(groupId)
  );

  if (!token) {
    throw new Error(
      "Guest session not found. Please join the group again using its invitation link."
    );
  }

  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${token}`);

  return fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers,
  });
}


// ============================================================
// HOST MODE — GUEST MENU AND CART
// ============================================================

export async function fetchGroupGuestMenu(groupId) {
  const response = await groupGuestFetch(
    groupId,
    `/api/groups/${encodeURIComponent(groupId)}/menu`
  );

  return readResponse(response, "Unable to load the group menu.");
}


export async function fetchGroupGuestCart(groupId) {
  const response = await groupGuestFetch(
    groupId,
    `/api/groups/${encodeURIComponent(groupId)}/cart`
  );

  return readResponse(response, "Unable to load your group cart.");
}


export async function addGroupGuestCartItem(
  groupId,
  dishId,
  quantity = 1
) {
  const response = await groupGuestFetch(
    groupId,
    `/api/groups/${encodeURIComponent(groupId)}/cart/items`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dish_id: dishId,
        quantity,
      }),
    }
  );

  return readResponse(response, "Unable to add this dish.");
}


export async function updateGroupGuestCartItem(
  groupId,
  dishId,
  quantity
) {
  const response = await groupGuestFetch(
    groupId,
    `/api/groups/${encodeURIComponent(groupId)}/cart/items/${encodeURIComponent(dishId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quantity }),
    }
  );

  return readResponse(response, "Unable to update your group cart.");
}


// ============================================================
// HOST MODE — HOST DASHBOARD AND CART
// ============================================================

export async function fetchGroupHostCart(groupId) {
  const response = await authorizedFetch(
    `/api/groups/${encodeURIComponent(groupId)}/host-cart`
  );

  return readResponse(response, "Unable to load the group dashboard.");
}


export async function addGroupHostCartItem(
  groupId,
  dishId,
  quantity = 1
) {
  const response = await authorizedFetch(
    `/api/groups/${encodeURIComponent(groupId)}/host/cart/items`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dish_id: dishId,
        quantity,
      }),
    }
  );

  return readResponse(response, "Unable to add your group item.");
}


export async function updateGroupHostCartItem(
  groupId,
  dishId,
  quantity
) {
  const response = await authorizedFetch(
    `/api/groups/${encodeURIComponent(groupId)}/host/cart/items/${encodeURIComponent(dishId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quantity }),
    }
  );

  return readResponse(response, "Unable to update your group cart.");
}


// ============================================================
// HOST MODE — GROUP CHECKOUT
// ============================================================

export async function previewGroupOrder(groupId, maxTotal = null) {
  const response = await authorizedFetch(
    `/api/groups/${encodeURIComponent(groupId)}/checkout/preview`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(
        maxTotal == null ? {} : { max_total: maxTotal }
      ),
    }
  );

  return readResponse(response, "Unable to preview the group order.");
}


export async function approveGroupOrderHighValue(
  groupId,
  confirmationId
) {
  const response = await authorizedFetch(
    `/api/groups/${encodeURIComponent(groupId)}/checkout/approve-high-value`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        confirmation_id: confirmationId,
      }),
    }
  );

  return readResponse(response, "Unable to approve the group order.");
}


export async function placeGroupOrder(
  groupId,
  confirmationId,
  hostPin
) {
  const response = await authorizedFetch(
    `/api/groups/${encodeURIComponent(groupId)}/checkout/place`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        confirmation_id: confirmationId,
        host_pin: hostPin,
      }),
    }
  );

  return readResponse(response, "Unable to place the group order.");
}
