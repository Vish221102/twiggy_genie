import { useState, useEffect, useCallback, useRef } from "react";

import GuestGroupPage from "./GuestGroupPage";

import {
  sendChatMessage,
  fetchRestaurants,
  fetchRestaurantMenu,
  addDishToCart,
  fetchCart,
  updateCartItem,
  previewOrder,
  approveHighValueOrder,
  placeOrder,
  fetchProfile,
  updateProfile,
} from "./api";

import OrdersPage from "./OrdersPage";
import GroupOrdersPage from "./GroupOrdersPage";

import "./App.css";

const suggestions = [
  "Find vegetarian food",
  "Something spicy",
  "Dinner under ₹300",
  "Surprise me!",
];

const CHAT_SESSION_KEY = "twiggy.genie.chat.session.v1";

function loadSavedChat() {
  try {
    const saved = JSON.parse(
      sessionStorage.getItem(CHAT_SESSION_KEY) || "null"
    );

    if (!saved || !Array.isArray(saved.messages)) {
      return { conversationId: null, messages: [] };
    }

    return {
      conversationId: saved.conversationId || null,
      messages: saved.messages,
    };
  } catch {
    return { conversationId: null, messages: [] };
  }
}

function MainApp() {
  const [activeView, setActiveView] = useState("chat");
  const [profile, setProfile] = useState(null);
  const [profileLoading, setProfileLoading] = useState(true);
  const [profileError, setProfileError] = useState("");
  const [cityUpdating, setCityUpdating] = useState(false);
  const [cityUpdateError, setCityUpdateError] = useState("");
  const [message, setMessage] = useState("");
  const [initialChat] = useState(loadSavedChat);

  const [messages, setMessages] = useState(initialChat.messages);
  const [conversationId, setConversationId] = useState(
    initialChat.conversationId
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [restaurants, setRestaurants] = useState([]);
  const [restaurantsLoading, setRestaurantsLoading] = useState(true);
  const [restaurantError, setRestaurantError] = useState("");
  const [restaurantCity, setRestaurantCity] = useState("");

  const [selectedRestaurant, setSelectedRestaurant] = useState(null);
  const [menuItems, setMenuItems] = useState([]);
  const [menuLoading, setMenuLoading] = useState(false);
  const [menuError, setMenuError] = useState("");

  const [cart, setCart] = useState(null);
  const [cartLoading, setCartLoading] = useState(true);
  const [addingDishId, setAddingDishId] = useState(null);
  const [updatingCartDishId, setUpdatingCartDishId] = useState(null);
  const [cartError, setCartError] = useState("");
  const [cartMinimized, setCartMinimized] = useState(false);

  // Checkout state
  const [checkoutPreview, setCheckoutPreview] = useState(null);
  const [checkoutLoading, setCheckoutLoading] = useState(false);
  const [checkoutError, setCheckoutError] = useState("");

  const [approvalLoading, setApprovalLoading] = useState(false);
  const [highValueApproved, setHighValueApproved] = useState(false);

  const [placingOrder, setPlacingOrder] = useState(false);
  const [orderSuccess, setOrderSuccess] = useState(null);

  const checkoutPanelRef = useRef(null);
  const latestChatMessageRef = useRef(null);
  const chatContentRef = useRef(null);
  const shouldAutoScrollRef = useRef(true);
  const previousChatScrollTopRef = useRef(0);
  const menuSectionRef = useRef(null);

  const handleChatScroll = useCallback(() => {
    const container = chatContentRef.current;
    if (!container) return;

    const latestMessage = latestChatMessageRef.current;
    const containerRect = container.getBoundingClientRect();
    const latestMessageRect = latestMessage?.getBoundingClientRect();

    const latestMessageIsVisible =
      latestMessageRect &&
      latestMessageRect.bottom >= containerRect.top &&
      latestMessageRect.bottom <= containerRect.bottom + 140;

    if (latestMessageIsVisible) {
      shouldAutoScrollRef.current = true;
    } else if (container.scrollTop < previousChatScrollTopRef.current) {
      // The user is reading older content; pause automatic scrolling.
      shouldAutoScrollRef.current = false;
    }

    previousChatScrollTopRef.current = container.scrollTop;
  }, []);

  useEffect(() => {
    try {
      if (!conversationId && messages.length === 0) {
        sessionStorage.removeItem(CHAT_SESSION_KEY);
        return;
      }

      sessionStorage.setItem(
        CHAT_SESSION_KEY,
        JSON.stringify({ conversationId, messages })
      );
    } catch {
      // Chat remains usable if browser storage is unavailable.
    }
  }, [conversationId, messages]);

  useEffect(() => {
    if (checkoutPreview) {
      checkoutPanelRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
    }
  }, [checkoutPreview]);

  useEffect(() => {
    if (!shouldAutoScrollRef.current) return;

    latestChatMessageRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "end",
    });
  }, [messages, loading]);

  useEffect(() => {
    if (selectedRestaurant && !menuLoading) {
      menuSectionRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    }
  }, [selectedRestaurant, menuLoading, menuItems.length, menuError]);

  const loadRestaurants = useCallback(async () => {
    setRestaurantsLoading(true);
    setRestaurantError("");

    try {
      const data = await fetchRestaurants();
      setRestaurants(data);
      setRestaurantCity(data[0]?.city || "");
    } catch (err) {
      setRestaurantError(err.message || "Unable to load restaurants.");
    } finally {
      setRestaurantsLoading(false);
    }
  }, []);

  const loadCart = useCallback(async () => {
    setCartLoading(true);

    try {
      const data = await fetchCart();
      setCart(data);
      setCartError("");
    } catch (err) {
      setCartError(err.message || "Unable to load your cart.");
    } finally {
      setCartLoading(false);
    }
  }, []);

  const refreshCartAfterChat = useCallback(async () => {
    try {
      const data = await fetchCart();
      setCart(data);
      setCartError("");
    } catch (err) {
      setCartError(err.message || "Unable to refresh your cart.");
    }
  }, []);

  const handleCityChange = async (event) => {
    const city = event.target.value;
    if (!city || city === profile?.city || cityUpdating) return;

    setCityUpdating(true);
    setCityUpdateError("");

    try {
      const updatedProfile = await updateProfile({ city });
      setProfile(updatedProfile);

      setSelectedRestaurant(null);
      setMenuItems([]);
      setMenuError("");
      setCheckoutPreview(null);
      setCheckoutError("");
      setOrderSuccess(null);
      setMessages([]);
      setConversationId(null);


      await Promise.all([loadRestaurants(), loadCart()]);
      setRestaurantCity(city);
    } catch (err) {
      setCityUpdateError(err.message || "Unable to change your city.");
    } finally {
      setCityUpdating(false);
    }
  };

  useEffect(() => {
    let isActive = true;

    fetchProfile()
      .then((data) => {
        if (isActive) setProfile(data);
      })
      .catch((err) => {
        if (isActive) {
          setProfile(null);
          setProfileError(err.message || "Unable to load your profile.");
        }
      })
      .finally(() => {
        if (isActive) setProfileLoading(false);
      });

    Promise.resolve().then(() => {
      if (isActive) {
        loadRestaurants();
        loadCart();
      }
    });

    return () => {
      isActive = false;
    };
  }, [loadRestaurants, loadCart]);

  const handleRestaurantSelect = async (restaurant) => {
    setSelectedRestaurant(restaurant);
    setMenuItems([]);
    setMenuError("");
    setMenuLoading(true);

    try {
      const data = await fetchRestaurantMenu(restaurant.id);
      setSelectedRestaurant(data.restaurant || restaurant);
      setMenuItems(data.dishes || []);
    } catch (err) {
      setMenuError(err.message || "Unable to load the restaurant menu.");
    } finally {
      setMenuLoading(false);
    }
  };

  const handleAddToCart = async (dish) => {
    if (!dish.safe_for_user) {
      setCartError(
        dish.blocked_reason ||
          "This dish is not available for your dietary profile."
      );
      return;
    }

    setAddingDishId(dish.id);
    setCartError("");

    try {
      const updatedCart = await addDishToCart(dish.id, 1);
      setCart(updatedCart);
    } catch (err) {
      setCartError(err.message || "Unable to add this dish.");
    } finally {
      setAddingDishId(null);
    }
  };

  const handleCartQuantityChange = async (dishId, newQuantity) => {
    if (newQuantity < 0 || newQuantity > 50) return;

    setUpdatingCartDishId(dishId);
    setCartError("");

    try {
      const updatedCart = await updateCartItem(dishId, newQuantity);
      setCart(updatedCart);
    } catch (err) {
      setCartError(err.message || "Unable to update cart quantity.");
    } finally {
      setUpdatingCartDishId(null);
    }
  };

  const handleCheckoutPreview = async () => {
    setCheckoutLoading(true);
    setCheckoutError("");
    setCheckoutPreview(null);
    setHighValueApproved(false);
    setOrderSuccess(null);

    try {
      const preview = await previewOrder();
      setCheckoutPreview(preview);
    } catch (err) {
      setCheckoutError(err.message || "Unable to preview your order.");
    } finally {
      setCheckoutLoading(false);
    }
  };

  const handleHighValueApproval = async () => {
    if (!checkoutPreview?.requires_high_value_confirm) return;

    setApprovalLoading(true);
    setCheckoutError("");

    try {
      await approveHighValueOrder(checkoutPreview.confirmation_id);
      setHighValueApproved(true);
    } catch (err) {
      setCheckoutError(err.message || "Unable to approve this order.");
    } finally {
      setApprovalLoading(false);
    }
  };

  const handlePlaceOrder = async () => {
    if (!checkoutPreview || placingOrder) return;

    if (
      checkoutPreview.requires_high_value_confirm &&
      !highValueApproved
    ) {
      setCheckoutError("Please approve this high-value order first.");
      return;
    }

    setPlacingOrder(true);
    setCheckoutError("");

    try {
      const order = await placeOrder(checkoutPreview.confirmation_id);

      setOrderSuccess(order);
      setCheckoutPreview(null);
      setHighValueApproved(false);
      setCartMinimized(false);

      await loadCart();
    } catch (err) {
      setCheckoutError(
        err.message || "Unable to place your order. Please review your cart."
      );
    } finally {
      setPlacingOrder(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    const userMessage = message.trim();
    if (!userMessage || loading) return;

    setMessage("");
    setError("");

    // A newly submitted prompt should bring the new exchange into view.
    shouldAutoScrollRef.current = true;
    setMessages((prev) => [...prev, { role: "user", content: userMessage }]);

    setLoading(true);

    try {
      const data = await sendChatMessage(userMessage, conversationId);

      setConversationId(data.conversation_id);

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.response,
          toolCalls: data.tool_calls || [],
          usage: data.usage,
        },
      ]);

      const cartMutationTools = [
        "add_to_cart",
        "update_cart_item",
        "clear_cart",
        "place_order",
      ];

      const cartWasChanged = (data.tool_calls || []).some(
        (tool) =>
          tool.status === "success" &&
          cartMutationTools.includes(tool.name)
      );

      if (cartWasChanged) {
        await refreshCartAfterChat();
      }
    } catch (err) {
      setError(err.message || "Something went wrong. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const startNewChat = () => {
    setActiveView("chat");
    setMessages([]);
    setConversationId(null);
    setError("");
    setMessage("");
  };

  const rupees = (amount) =>
    `₹${Number(amount || 0).toLocaleString("en-IN")}`;
  const profileName = profile?.name?.trim() ||
    (profileLoading ? "Loading profile..." : "Profile unavailable");
  const profileInitial = profile?.name?.trim()?.charAt(0)?.toUpperCase() ||
    (profileLoading ? "…" : "?");

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-icon">🌿</span>
          <span>
            twiggy<span className="brand-highlight">.</span>
          </span>
        </div>

        <button className="new-chat" onClick={startNewChat}>
          ＋ New chat
        </button>

        <div className="sidebar-section">
          <p className="sidebar-label">MENU</p>
          <button
            className={`nav-item ${activeView === "chat" ? "active" : ""}`}
            type="button"
            onClick={() => setActiveView("chat")}
          >
            ✦ &nbsp; Genie Chat
          </button>
          <button
            className={`nav-item ${activeView === "orders" ? "active" : ""}`}
            type="button"
            onClick={() => setActiveView("orders")}
          >
            ◷ &nbsp; Your Orders
          </button>
          <button
            className={`nav-item ${activeView === "groups" ? "active" : ""}`}
            type="button"
            onClick={() => setActiveView("groups")}
          >
            👥 &nbsp; Group Orders
          </button>
        </div>

      </aside>

      <main className="main-area">
        <header className="topbar">
          <div>
            <span className="topbar-title">
              {activeView === "orders"
                ? "Your Orders"
                : activeView === "groups"
                  ? "Group Orders"
                  : "Genie Assistant"}
            </span>
            {activeView === "chat" && (
              <span className="online-status">
                ● {loading ? "Thinking..." : "Ready to help"}
              </span>
            )}
          </div>

          <div className="topbar-right">
            <label className="location" title="Choose your delivery city">
              <span aria-hidden="true">📍</span>
              <select
                aria-label="Delivery city"
                value={profile?.city || "Bengaluru"}
                onChange={handleCityChange}
                disabled={profileLoading || !profile || cityUpdating}
                style={{
                  border: "1px solid #dce4d9",
                  borderRadius: 8,
                  padding: "5px 7px",
                  background: "white",
                  color: "inherit",
                  font: "inherit",
                  cursor: cityUpdating ? "wait" : "pointer",
                  maxWidth: 135,
                }}
              >
                {[
                  "Bengaluru",
                  "Delhi",
                  "Mumbai",
                  "Chennai",
                  "Hyderabad",
                  "Pune",
                ].map((city) => (
                  <option key={city} value={city}>
                    {city}
                  </option>
                ))}
              </select>
            </label>
            {cityUpdating && <span style={{ fontSize: 11 }}>Updating city…</span>}
            {cityUpdateError && (
              <span
                role="alert"
                title={cityUpdateError}
                style={{ color: "#b42318", fontSize: 11, maxWidth: 220 }}
              >
                {cityUpdateError}
              </span>
            )}

            <div
              className="topbar-account"
              title={profileError || profile?.email || ""}
            >
              <div className="profile-avatar">{profileInitial}</div>
              <div className="topbar-account-copy">
                <strong>{profileName}</strong>
                <span>
                  {profile?.email ||
                    (profileLoading ? "Loading account..." : "Check API authentication")}
                </span>
              </div>
            </div>
          </div>
        </header>

        <div
          className={`content-layout ${
            activeView === "groups" ? "group-orders-layout" : ""
          }`}
        >
          {activeView === "groups" ? (
            <GroupOrdersPage city={profile?.city} />
          ) : activeView === "orders" ? (
            <OrdersPage rupees={rupees} />
          ) : (
            <>
          <section className="chat-section">
            <div
              className="chat-content"
              ref={chatContentRef}
              onScroll={handleChatScroll}
            >
              {messages.length === 0 ? (
                <>
                  <div className="welcome-icon">🥗</div>

                  <p className="eyebrow">YOUR PERSONAL FOOD ASSISTANT</p>

                  <h1>
                    Good food starts
                    <br />
                    with a conversation.
                  </h1>

                  <p className="welcome-description">
                    Hello! I'm Genie. Tell me what you're craving, and I'll help
                    you discover your next favourite meal.
                  </p>

                  <div className="suggestions">
                    <p>GET STARTED WITH</p>

                    <div className="suggestion-list">
                      {suggestions.map((item) => (
                        <button
                          key={item}
                          className="suggestion"
                          onClick={() => setMessage(item)}
                        >
                          {item} <span>↗</span>
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="assistant-message">
                    <div className="assistant-avatar">✦</div>
                    <div className="message-bubble">
                      <strong>Genie</strong>
                      <p>
                        I can help you find restaurants, explore menus, respect
                        your dietary preferences and place orders. What would you
                        like today?
                      </p>
                    </div>
                  </div>
                </>
              ) : (
                <div className="conversation">
                  {messages.map((item, index) => (
                    <div
                      key={index}
                      ref={index === messages.length - 1 && !loading ? latestChatMessageRef : null}
                      className={`chat-message ${item.role}`}
                    >
                      <div className="assistant-avatar">
                        {item.role === "assistant" ? "✦" : "G"}
                      </div>

                      <div className="message-bubble">
                        <strong>
                          {item.role === "assistant" ? "Genie" : "You"}
                        </strong>

                        <p>{item.content}</p>

                        {item.toolCalls?.length > 0 && (
                          <div className="tool-list">
                            <strong>⚙ Tool activity</strong>

                            {item.toolCalls.map((tool, toolIndex) => (
                              <details key={toolIndex} className="tool-item">
                                <summary>
                                  {tool.name || tool.tool || "Tool call"}
                                  {tool.status ? ` · ${tool.status}` : ""}
                                </summary>
                                <pre>{JSON.stringify(tool, null, 2)}</pre>
                              </details>
                            ))}
                          </div>
                        )}

                        {item.usage && (
                          <p className="usage-info">
                            Tokens used: {item.usage.total_tokens ?? "N/A"}
                          </p>
                        )}
                      </div>
                    </div>
                  ))}

                  {loading && (
                    <div
                      ref={latestChatMessageRef}
                      className="chat-message assistant"
                    >
                      <div className="assistant-avatar">✦</div>
                      <div className="message-bubble">
                        <strong>Genie</strong>
                        <p>Thinking about your request...</p>
                      </div>
                    </div>
                  )}
                </div>
              )}

              <section className="restaurant-explorer">
                <div className="restaurant-heading">
                  <div>
                    <h2>Restaurants near you</h2>
                    <p>
                      {restaurantCity
                        ? `Discover delicious food in ${restaurantCity}`
                        : "Discover places to eat"}
                    </p>
                  </div>

                  <button
                    className="refresh-restaurants"
                    onClick={loadRestaurants}
                    disabled={restaurantsLoading}
                  >
                    ↻ Refresh
                  </button>
                </div>

                {restaurantsLoading ? (
                  <p className="restaurant-message">Finding restaurants...</p>
                ) : restaurantError ? (
                  <div className="restaurant-message restaurant-error">
                    <p>{restaurantError}</p>
                    <button onClick={loadRestaurants}>Try again</button>
                  </div>
                ) : restaurants.length === 0 ? (
                  <p className="restaurant-message">
                    No restaurants found in your city.
                  </p>
                ) : (
                  <div className="restaurant-grid">
                    {restaurants.map((restaurant) => (
                      <article
                        className={`restaurant-card ${
                          selectedRestaurant?.id === restaurant.id
                            ? "selected"
                            : ""
                        }`}
                        key={restaurant.id}
                      >
                        <div className="restaurant-card-top">
                          <div>
                            <h3>{restaurant.name}</h3>
                            <p>
                              {restaurant.cuisine} · {restaurant.city}
                            </p>
                          </div>

                          <span
                            className={`restaurant-status ${
                              restaurant.is_open ? "open" : "closed"
                            }`}
                          >
                            {restaurant.is_open ? "Open" : "Closed"}
                          </span>
                        </div>

                        <p className="restaurant-description">
                          {restaurant.description}
                        </p>

                        <div className="restaurant-details">
                          <span>★ {Number(restaurant.rating).toFixed(1)}</span>
                          <span>◷ {restaurant.eta_minutes} min</span>
                          <span>
                            {Number(restaurant.distance_km).toFixed(1)} km
                          </span>
                        </div>

                        <button
                          className="view-menu-button"
                          onClick={() => handleRestaurantSelect(restaurant)}
                        >
                          View menu →
                        </button>
                      </article>
                    ))}
                  </div>
                )}
              </section>

              {selectedRestaurant && (
                <section ref={menuSectionRef} className="menu-explorer">
                  <div className="menu-section-heading">
                    <span className="menu-section-eyebrow">
                      NOW VIEWING MENU
                    </span>

                    <h2>{selectedRestaurant.name}</h2>

                    <p>
                      {selectedRestaurant.cuisine}
                      {selectedRestaurant.city
                        ? ` · ${selectedRestaurant.city}`
                        : ""}
                    </p>
                  </div>

                  {menuLoading ? (
                    <p className="restaurant-message">Loading menu...</p>
                  ) : menuError ? (
                    <div className="restaurant-message restaurant-error">
                      {menuError}
                    </div>
                  ) : menuItems.length === 0 ? (
                    <p className="restaurant-message">No menu items found.</p>
                  ) : (
                    <div className="menu-grid">
                      {menuItems.map((dish) => (
                        <article className="dish-card" key={dish.id}>
                          <div className="dish-card-top">
                            <h3>{dish.name}</h3>
                            <strong>{rupees(dish.price)}</strong>
                          </div>

                          <p>
                            {dish.veg_type}
                            {dish.jain_friendly ? " · Jain friendly" : ""}
                          </p>

                          <p>
                            🌶 Spice level: {dish.spice_level}/5
                            {" · "}◷ {dish.prep_minutes} min
                          </p>

                          {dish.allergens?.length > 0 && (
                            <p>Allergens: {dish.allergens.join(", ")}</p>
                          )}

                          {!dish.safe_for_user && (
                            <p className="restaurant-error">
                              {dish.blocked_reason ||
                                "Not suitable for your profile"}
                            </p>
                          )}

                          <button
                            className="add-to-cart-button"
                            disabled={
                              !dish.safe_for_user || addingDishId === dish.id
                            }
                            onClick={() => handleAddToCart(dish)}
                          >
                            {addingDishId === dish.id
                              ? "Adding..."
                              : dish.safe_for_user
                                ? "＋ Add to cart"
                                : "Unavailable"}
                          </button>
                        </article>
                      ))}
                    </div>
                  )}
                </section>
              )}

              {checkoutError && (
                <div className="error-message">{checkoutError}</div>
              )}

              {orderSuccess && (
                <section className="checkout-success">
                  <div className="success-icon">✓</div>
                  <h2>Your order has been placed!</h2>
                  <p>Your delicious meal is on its way.</p>

                  <div className="checkout-success-details">
                    <p>
                      Order ID: <strong>{orderSuccess.id}</strong>
                    </p>
                    <p>
                      Restaurant: <strong>{orderSuccess.restaurant_name}</strong>
                    </p>
                    <p>
                      Total paid:{" "}
                      <strong>{rupees(orderSuccess.total_amount)}</strong>
                    </p>
                    <p>
                      Estimated delivery:{" "}
                      <strong>{orderSuccess.eta_minutes} minutes</strong>
                    </p>
                    <p>
                      Status: <strong>{orderSuccess.status}</strong>
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={() => setOrderSuccess(null)}
                    className="checkout-secondary-button"
                  >
                    Continue exploring
                  </button>
                </section>
              )}

              {checkoutPreview && (
                <section ref={checkoutPanelRef} className="checkout-panel">
                  <div className="checkout-panel-heading">
                    <div>
                      <p className="eyebrow">ALMOST THERE</p>
                      <h2>Review your order</h2>
                      <p>{checkoutPreview.restaurant_name}</p>
                    </div>
                    <span className="checkout-clock">🛍️</span>
                  </div>

                  <div className="checkout-items">
                    {checkoutPreview.items.map((item) => (
                      <div className="checkout-item" key={item.dish_id}>
                        <div>
                          <strong>{item.dish_name}</strong>
                          <p>
                            {item.quantity} × {rupees(item.unit_price)}
                          </p>
                        </div>
                        <strong>{rupees(item.line_total)}</strong>
                      </div>
                    ))}
                  </div>

                  <div className="checkout-delivery-details">
                    <p>
                      <strong>Delivery address</strong>
                    </p>
                    <p>{checkoutPreview.delivery_address}</p>
                    <p>
                      Estimated delivery:{" "}
                      <strong>{checkoutPreview.eta_minutes} minutes</strong>
                    </p>
                  </div>

                  <div className="checkout-totals">
                    <div>
                      <span>Subtotal</span>
                      <strong>{rupees(checkoutPreview.subtotal)}</strong>
                    </div>
                    <div>
                      <span>Delivery fee</span>
                      <strong>{rupees(checkoutPreview.delivery_fee)}</strong>
                    </div>
                    <div className="checkout-grand-total">
                      <span>Final total</span>
                      <strong>{rupees(checkoutPreview.total_amount)}</strong>
                    </div>
                  </div>

                  {checkoutPreview.requires_high_value_confirm && (
                    <div className="high-value-approval">
                      <h3>Additional approval required</h3>
                      <p>
                        Your order exceeds ₹2,000. Please explicitly approve
                        this amount before placing the order.
                      </p>

                      {highValueApproved ? (
                        <p className="approval-success">
                          ✓ High-value order approved.
                        </p>
                      ) : (
                        <button
                          type="button"
                          className="checkout-approve-button"
                          onClick={handleHighValueApproval}
                          disabled={approvalLoading}
                        >
                          {approvalLoading
                            ? "Recording approval..."
                            : `Approve order of ${rupees(checkoutPreview.total_amount)}`}
                        </button>
                      )}
                    </div>
                  )}

                  <button
                    type="button"
                    className="checkout-confirm-button"
                    onClick={handlePlaceOrder}
                    disabled={
                      placingOrder ||
                      (checkoutPreview.requires_high_value_confirm &&
                        !highValueApproved)
                    }
                  >
                    {placingOrder
                      ? "Placing your order..."
                      : "Confirm and place order"}
                  </button>

                  <button
                    type="button"
                    className="checkout-secondary-button"
                    disabled={placingOrder}
                    onClick={() => {
                      setCheckoutPreview(null);
                      setCheckoutError("");
                      setHighValueApproved(false);
                    }}
                  >
                    Back to cart
                  </button>
                </section>
              )}

              {error && <div className="error-message">{error}</div>}
            </div>

            <div className="composer-area">
              <form className="composer" onSubmit={handleSubmit}>
                <input
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  placeholder="Ask Genie what you'd like to eat..."
                  disabled={loading}
                />

                <button
                  type="submit"
                  disabled={loading || !message.trim()}
                  aria-label="Send message"
                >
                  ↑
                </button>
              </form>

              <p className="composer-caption">
                Genie can make mistakes. Check your order before confirming.
              </p>
            </div>
          </section>

          <aside
            className={`cart-section ${
              cartMinimized ? "cart-section-minimized" : ""
            }`}
          >
            {cartMinimized ? (
              <button
                className="cart-minimized-bar"
                type="button"
                onClick={() => setCartMinimized(false)}
                aria-label="Expand cart"
              >
                <span>🛍️ Your cart · {cart?.item_count ?? 0} items</span>
                <strong>{rupees(cart?.total_amount)}</strong>
                <span className="cart-expand-label">▲ Expand</span>
              </button>
            ) : (
              <>
                <div className="cart-heading">
                  <div>
                    <h2>Your cart</h2>
                    <p>Your food selections</p>
                  </div>

                  <div className="cart-heading-actions">
                    <span className="cart-count">{cart?.item_count ?? 0}</span>

                    <button
                      className="cart-collapse-button"
                      type="button"
                      onClick={() => setCartMinimized(true)}
                      aria-label="Minimize cart"
                      title="Minimize cart"
                    >
                      −
                    </button>
                  </div>
                </div>

                {cartLoading ? (
                  <p>Loading cart...</p>
                ) : cart?.items?.length > 0 ? (
                  <div className="cart-items">
                    {cart.items.map((item) => (
                      <div className="cart-item" key={item.dish_id}>
                        <div className="cart-item-info">
                          <strong>{item.dish_name}</strong>
                          <p>{rupees(item.unit_price)} each</p>

                          <div className="quantity-controls">
                            <button
                              type="button"
                              onClick={() =>
                                handleCartQuantityChange(
                                  item.dish_id,
                                  item.quantity - 1
                                )
                              }
                              disabled={updatingCartDishId === item.dish_id}
                              aria-label={`Decrease ${item.dish_name} quantity`}
                            >
                              −
                            </button>

                            <span>
                              {updatingCartDishId === item.dish_id
                                ? "..."
                                : item.quantity}
                            </span>

                            <button
                              type="button"
                              onClick={() =>
                                handleCartQuantityChange(
                                  item.dish_id,
                                  item.quantity + 1
                                )
                              }
                              disabled={
                                updatingCartDishId === item.dish_id ||
                                item.quantity >= 50
                              }
                              aria-label={`Increase ${item.dish_name} quantity`}
                            >
                              +
                            </button>
                          </div>
                        </div>

                        <strong>{rupees(item.line_total)}</strong>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="empty-cart">
                    <div className="empty-cart-icon">🛍️</div>
                    <h3>Your cart is empty</h3>
                    <p>
                      Your delicious discoveries will appear here. Explore a
                      menu to add something you love!
                    </p>
                  </div>
                )}

                {cartError && <div className="error-message">{cartError}</div>}

                <div className="cart-summary">
                  <div className="summary-row">
                    <span>Subtotal</span>
                    <strong>{rupees(cart?.subtotal)}</strong>
                  </div>

                  <div className="summary-row">
                    <span>Delivery</span>
                    <strong>{rupees(cart?.delivery_fee)}</strong>
                  </div>

                  <div className="summary-total">
                    <span>Total</span>
                    <strong>{rupees(cart?.total_amount)}</strong>
                  </div>

                  <button
                    className="checkout-button"
                    type="button"
                    onClick={handleCheckoutPreview}
                    disabled={!cart?.items?.length || checkoutLoading}
                  >
                    {checkoutLoading
                      ? "Preparing order..."
                      : "Proceed to checkout"}
                  </button>
                </div>
              </>
            )}
          </aside>
            </>
          )}
        </div>
      </main>
    </div>
  );
}

function App() {
  const match = window.location.pathname.match(
    /^\/group\/([^/]+)\/?$/
  );

  if (match) {
    let inviteToken;

    try {
      inviteToken = decodeURIComponent(match[1]);
    } catch {
      return <main>Invalid group invitation link.</main>;
    }

    return <GuestGroupPage inviteToken={inviteToken} />;
  }

  return <MainApp />;
}

export default App;
