const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;
const API_TOKEN = import.meta.env.VITE_API_TOKEN;

export async function sendChatMessage(message, conversationId = null) {
  if (!API_BASE_URL || !API_TOKEN) {
    throw new Error("API configuration is missing. Check frontend/.env.local");
  }

  const response = await fetch(`${API_BASE_URL}/api/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${API_TOKEN}`,
    },
    body: JSON.stringify({
      conversation_id: conversationId,
      message,
    }),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || data.error || "Unable to contact Genie.");
  }

  return data;
}

export async function fetchRestaurants() {
  if (!API_BASE_URL || !API_TOKEN) {
    throw new Error("API configuration is missing. Check frontend/.env.local");
  }

  const response = await fetch(`${API_BASE_URL}/api/restaurants?limit=20`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${API_TOKEN}`,
    },
  });

  const data = await response.json();

  if (!response.ok) {
    const errorMessage =
      data?.detail ||
      data?.error?.message ||
      data?.error ||
      "Unable to load restaurants.";

    throw new Error(
      typeof errorMessage === "string"
        ? errorMessage
        : JSON.stringify(errorMessage)
    );
  }

  if (!Array.isArray(data)) {
    throw new Error("Unexpected restaurant data received from the server.");
  }

  return data;
}
export async function fetchRestaurantMenu(restaurantId) {
  if (!API_BASE_URL || !API_TOKEN) {
    throw new Error("API configuration is missing. Check frontend/.env.local");
  }

  const response = await fetch(
    `${API_BASE_URL}/api/restaurants/${restaurantId}/menu`,
    {
      method: "GET",
      headers: {
        Authorization: `Bearer ${API_TOKEN}`,
      },
    }
  );

  const data = await response.json();

  if (!response.ok) {
    const errorMessage =
      data?.detail ||
      data?.error?.message ||
      data?.error ||
      "Unable to load the restaurant menu.";

    throw new Error(
      typeof errorMessage === "string"
        ? errorMessage
        : JSON.stringify(errorMessage)
    );
  }

  return data;
}
export async function addDishToCart(dishId, quantity = 1) {
  const response = await fetch(`${API_BASE_URL}/api/cart/items`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${API_TOKEN}`,
    },
    body: JSON.stringify({
      dish_id: dishId,
      quantity,
      replace_cart: false,
    }),
  });

  const data = await response.json();

  if (!response.ok) {
    const errorMessage =
      data?.detail ||
      data?.error?.message ||
      data?.error ||
      "Unable to add this dish to your cart.";

    throw new Error(
      typeof errorMessage === "string"
        ? errorMessage
        : JSON.stringify(errorMessage)
    );
  }

  return data;
}

export async function fetchCart() {
  const response = await fetch(`${API_BASE_URL}/api/cart`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${API_TOKEN}`,
    },
  });

  const data = await response.json();

  if (!response.ok) {
    const errorMessage =
      data?.detail ||
      data?.error?.message ||
      data?.error ||
      "Unable to load your cart.";

    throw new Error(
      typeof errorMessage === "string"
        ? errorMessage
        : JSON.stringify(errorMessage)
    );
  }

  return data;
}

export async function updateCartItem(dishId, quantity) {
  const response = await fetch(
    `${API_BASE_URL}/api/cart/items/${encodeURIComponent(dishId)}`,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${API_TOKEN}`,
      },
      body: JSON.stringify({ quantity }),
    }
  );

  const data = await response.json();

  if (!response.ok) {
    const errorMessage =
      data?.detail ||
      data?.error?.message ||
      data?.error ||
      "Unable to update your cart.";

    throw new Error(
      typeof errorMessage === "string"
        ? errorMessage
        : JSON.stringify(errorMessage)
    );
  }

  return data;
}


async function authenticatedGet(endpoint, fallbackMessage) {
  if (!API_BASE_URL || !API_TOKEN) {
    throw new Error("API configuration is missing. Check frontend/.env.local");
  }

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    method: "GET",
    headers: { Authorization: `Bearer ${API_TOKEN}` },
  });
  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const errorMessage = data?.detail || data?.error?.message || data?.error || fallbackMessage;
    throw new Error(
      typeof errorMessage === "string" ? errorMessage : JSON.stringify(errorMessage)
    );
  }

  return data;
}

// Load the profile belonging to the Bearer token configured for this frontend.
export async function fetchProfile() {
  return authenticatedGet("/api/profile", "Unable to load your profile.");
}

// The backend filters this list to the authenticated user's orders.
export async function fetchOrders() {
  const data = await authenticatedGet("/api/orders", "Unable to load your orders.");
  if (!Array.isArray(data)) {
    throw new Error("Unexpected order history received from the server.");
  }
  return data;
}

async function orderRequest(endpoint, payload) {
  if (!API_BASE_URL || !API_TOKEN) {
    throw new Error("API configuration is missing. Check frontend/.env.local");
  }

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${API_TOKEN}`,
    },
    body: JSON.stringify(payload),
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const errorMessage =
      data?.detail ||
      data?.error?.message ||
      data?.error ||
      "Checkout request failed.";

    throw new Error(
      typeof errorMessage === "string"
        ? errorMessage
        : JSON.stringify(errorMessage)
    );
  }

  return data;
}

// Generate an order preview
export async function previewOrder() {
  return orderRequest("/api/orders/preview", {});
}

// Record explicit approval for an order above ₹2,000
export async function approveHighValueOrder(confirmationId) {
  return orderRequest("/api/orders/approve-high-value", {
    confirmation_id: confirmationId,
  });
}

// Place the order using the preview confirmation ID
export async function placeOrder(confirmationId) {
  return orderRequest("/api/orders/place", {
    confirmation_id: confirmationId,
  });
}
