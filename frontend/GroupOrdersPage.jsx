import { useCallback, useEffect, useState } from "react";

import {
  fetchRestaurants,
  fetchRestaurantMenu,
  createGroupSession,
  buildGroupInviteUrl,
  fetchGroupHostCart,
  addGroupHostCartItem,
  previewGroupOrder,
  approveGroupOrderHighValue,
  placeGroupOrder,
} from "./api";

import "./GroupOrdersPage.css";

const ACTIVE_GROUP_KEY = "twiggy.host.active_group";

function readSavedGroup() {
  try {
    return JSON.parse(sessionStorage.getItem(ACTIVE_GROUP_KEY) || "null");
  } catch {
    return null;
  }
}

export default function GroupOrdersPage({ city }) {
  const [restaurants, setRestaurants] = useState([]);
  const [restaurantId, setRestaurantId] = useState("");
  const [restaurantsLoading, setRestaurantsLoading] = useState(true);

  const [hostPin, setHostPin] = useState("");
  const [maxGuests, setMaxGuests] = useState(10);
  const [creating, setCreating] = useState(false);

  const [activeGroup, setActiveGroup] = useState(readSavedGroup);
  const [hostCart, setHostCart] = useState(null);
  const [groupMenu, setGroupMenu] = useState([]);

  const [preview, setPreview] = useState(null);
  const [checkoutPin, setCheckoutPin] = useState("");
  const [highValueApproved, setHighValueApproved] = useState(false);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [orderSuccess, setOrderSuccess] = useState(null);

  const rupees = (amount) =>
    `₹${Number(amount || 0).toLocaleString("en-IN")}`;

  const refreshHostCart = useCallback(async (groupId) => {
    if (!groupId) return null;

    return fetchGroupHostCart(groupId);
  }, []);

  // Load restaurants and restore the current host group, if available.
  useEffect(() => {
    let active = true;

    fetchRestaurants()
      .then((data) => {
        if (!active) return;

        setRestaurants(data);
        setRestaurantId(data.find((r) => r.is_open)?.id || "");
      })
      .catch((err) => {
        if (active) setError(err.message || "Unable to load restaurants.");
      })
      .finally(() => {
        if (active) setRestaurantsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [refreshHostCart, city]);

  // Refresh participant selections periodically.
  useEffect(() => {
    if (!activeGroup?.id) return undefined;

    let active = true;

    const loadHostCart = async () => {
      try {
        const data = await refreshHostCart(activeGroup.id);

        if (active) {
          setHostCart(data);
        }
      } catch (err) {
        if (active) {
          setError(err.message || "Unable to refresh the group cart.");
        }
      }
    };

    loadHostCart();

    const interval = window.setInterval(loadHostCart, 5000);

    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [activeGroup?.id, refreshHostCart]);

  // Load the host's price-visible menu for their own contributions.
  useEffect(() => {
    if (!hostCart?.restaurant_id) return;

    let active = true;

    fetchRestaurantMenu(hostCart.restaurant_id)
      .then((data) => {
        if (active) setGroupMenu(data.dishes || []);
      })
      .catch((err) => {
        if (active) setError(err.message || "Unable to load the menu.");
      });

    return () => {
      active = false;
    };
  }, [hostCart?.restaurant_id]);

  const handleCreateGroup = async (event) => {
    event.preventDefault();

    if (!restaurantId || !/^\d{4}$/.test(hostPin)) {
      setError("Select a restaurant and enter a valid four-digit PIN.");
      return;
    }

    setCreating(true);
    setError("");
    setNotice("");

    try {
      const result = await createGroupSession({
        restaurantId,
        hostPin,
        maxGuests: Number(maxGuests),
        expiresInMinutes: 240,
      });

      const inviteUrl = buildGroupInviteUrl(result.invite_path);

      const group = {
        id: result.id,
        restaurantId: result.restaurant_id,
        restaurantName: result.restaurant_name,
        inviteUrl,
      };

      sessionStorage.setItem(ACTIVE_GROUP_KEY, JSON.stringify(group));

      setActiveGroup(group);
      setHostPin("");
      setPreview(null);
      setOrderSuccess(null);

      const cartData = await refreshHostCart(result.id);
      setHostCart(cartData);

      setNotice("Your group has been created. Share the invitation link with your friends.");
    } catch (err) {
      setError(err.message || "Unable to create the group.");
    } finally {
      setCreating(false);
    }
  };

  const handleCopyInvite = async () => {
    if (!activeGroup?.inviteUrl) return;

    try {
      await navigator.clipboard.writeText(activeGroup.inviteUrl);
      setNotice("Invitation link copied.");
    } catch {
      window.prompt("Copy this invitation link:", activeGroup.inviteUrl);
    }
  };

  const handleAddHostItem = async (dish) => {
    if (!dish.safe_for_user) return;

    setLoading(true);
    setError("");
    setPreview(null);
    setHighValueApproved(false);

    try {
      await addGroupHostCartItem(activeGroup.id, dish.id, 1);
      const cartData = await refreshHostCart(activeGroup.id);
      setHostCart(cartData);
      setNotice(`${dish.name} added to the group order.`);
    } catch (err) {
      setError(err.message || "Unable to add the dish.");
    } finally {
      setLoading(false);
    }
  };

  const handlePreview = async () => {
    setLoading(true);
    setError("");
    setPreview(null);
    setHighValueApproved(false);
    setCheckoutPin("");
    setOrderSuccess(null);

    try {
      const result = await previewGroupOrder(activeGroup.id);
      setPreview(result);
    } catch (err) {
      setError(err.message || "Unable to preview the group order.");
    } finally {
      setLoading(false);
    }
  };

  const handleHighValueApproval = async () => {
    if (!preview) return;

    setLoading(true);
    setError("");

    try {
      await approveGroupOrderHighValue(
        activeGroup.id,
        preview.confirmation_id
      );

      setHighValueApproved(true);
      setNotice("High-value approval recorded.");
    } catch (err) {
      setError(err.message || "Unable to approve this order.");
    } finally {
      setLoading(false);
    }
  };

  const handlePlaceOrder = async (event) => {
    event.preventDefault();

    if (!preview || !/^\d{4}$/.test(checkoutPin)) {
      setError("Enter your four-digit Host PIN.");
      return;
    }

    if (
      preview.requires_high_value_confirm &&
      !highValueApproved
    ) {
      setError("Additional high-value approval is required.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const order = await placeGroupOrder(
        activeGroup.id,
        preview.confirmation_id,
        checkoutPin
      );

      setOrderSuccess(order);
      setPreview(null);
      setCheckoutPin("");
      setHighValueApproved(false);

      const cartData = await refreshHostCart(activeGroup.id);
      setHostCart(cartData);

      setNotice("Your combined group order has been placed.");
    } catch (err) {
      setError(err.message || "Unable to place the group order.");
    } finally {
      setLoading(false);
    }
  };

  const handleStartNewGroup = () => {
    sessionStorage.removeItem(ACTIVE_GROUP_KEY);

    setActiveGroup(null);
    setHostCart(null);
    setGroupMenu([]);
    setPreview(null);
    setOrderSuccess(null);
    setError("");
    setNotice("");
  };

  return (
    <section className="group-orders-page">
      <div className="group-page-heading">
        <div>
          <p className="group-eyebrow">TWIGGY HOST MODE</p>
          <h1>Group Orders</h1>
          <p>
            Bring everyone's food choices together in one order.
          </p>
        </div>
        <span className="group-heading-icon">👥</span>
      </div>

      {error && <div className="group-alert group-alert-error">{error}</div>}
      {notice && <div className="group-alert group-alert-success">{notice}</div>}

      {!activeGroup ? (
        <section className="group-card group-create-card">
          <h2>Create a group order</h2>
          <p>
            Choose a restaurant, set your private Host PIN and invite your friends.
          </p>

          <form onSubmit={handleCreateGroup}>
            <label htmlFor="group-restaurant">Select restaurant</label>

            <select
              id="group-restaurant"
              value={restaurantId}
              onChange={(event) => setRestaurantId(event.target.value)}
              disabled={restaurantsLoading || creating}
              required
            >
              <option value="">
                {restaurantsLoading ? "Loading restaurants..." : "Choose a restaurant"}
              </option>

              {restaurants
                .filter((restaurant) => restaurant.is_open)
                .map((restaurant) => (
                  <option key={restaurant.id} value={restaurant.id}>
                    {restaurant.name} · {restaurant.cuisine}
                  </option>
                ))}
            </select>

            <label htmlFor="group-max-guests">Maximum guests</label>
            <select
              id="group-max-guests"
              value={maxGuests}
              onChange={(event) => setMaxGuests(Number(event.target.value))}
              disabled={creating}
            >
              {[2, 5, 10, 15, 20, 30, 50].map((number) => (
                <option key={number} value={number}>
                  {number} guests
                </option>
              ))}
            </select>

            <label htmlFor="group-host-pin">Create your private 4-digit Host PIN</label>
            <input
              id="group-host-pin"
              type="password"
              inputMode="numeric"
              autoComplete="new-password"
              maxLength={4}
              pattern="[0-9]{4}"
              placeholder="Enter four digits"
              value={hostPin}
              onChange={(event) =>
                setHostPin(event.target.value.replace(/\D/g, "").slice(0, 4))
              }
              disabled={creating}
              required
            />

            <p className="group-form-hint">
              You'll need this PIN every time you place a group order.
              Keep it private.
            </p>

            <button
              className="group-primary-button"
              type="submit"
              disabled={creating || restaurantsLoading || !restaurantId}
            >
              {creating ? "Creating group..." : "Create group"}
            </button>
          </form>
        </section>
      ) : (
        <>
          <section className="group-card group-invite-card">
            <div>
              <p className="group-eyebrow">YOUR ACTIVE GROUP</p>
              <h2>{activeGroup.restaurantName}</h2>
              <p>Share this link with friends so they can join.</p>
            </div>

            <div className="group-invite-link">
              <input
                value={activeGroup.inviteUrl}
                readOnly
                aria-label="Group invitation link"
              />
              <button
                type="button"
                className="group-primary-button"
                onClick={handleCopyInvite}
              >
                Copy link
              </button>
            </div>
          </section>

          <section className="group-card">
            <div className="group-section-heading">
              <div>
                <h2>Everyone's selections</h2>
                <p>Updates automatically while your group is open.</p>
              </div>
              <span className="group-live-indicator">● Live</span>
            </div>

            {!hostCart ? (
              <p className="group-muted">Loading group selections...</p>
            ) : (
              <>
                {hostCart.members.map((member) => (
                  <div className="group-member-card" key={member.member_id}>
                    <div className="group-member-heading">
                      <strong>{member.display_name}</strong>
                      <span>{member.role === "HOST" ? "Host" : "Guest"}</span>
                    </div>

                    {member.items.length === 0 ? (
                      <p className="group-muted">No items selected yet.</p>
                    ) : (
                      member.items.map((item) => (
                        <div
                          className="group-order-line"
                          key={`${member.member_id}-${item.dish_id}`}
                        >
                          <div>
                            <strong>{item.dish_name}</strong>
                            <p>
                              {item.quantity} × {rupees(item.unit_price)}
                            </p>
                          </div>
                          <strong>{rupees(item.line_total)}</strong>
                        </div>
                      ))
                    )}

                    <div className="group-member-subtotal">
                      <span>Participant subtotal</span>
                      <strong>{rupees(member.subtotal)}</strong>
                    </div>
                  </div>
                ))}

                <div className="group-total-row">
                  <span>Combined food subtotal</span>
                  <strong>{rupees(hostCart.subtotal)}</strong>
                </div>

                <div className="group-total-row">
                  <span>Total quantity</span>
                  <strong>{hostCart.total_quantity}</strong>
                </div>
              </>
            )}
          </section>

          {hostCart?.status === "OPEN" && (
            <>
              <section className="group-card">
                <div className="group-section-heading">
                  <div>
                    <h2>Add your own items</h2>
                    <p>As the host, you can contribute to the group cart too.</p>
                  </div>
                </div>

                <div className="group-menu-list">
                  {groupMenu.map((dish) => (
                    <div className="group-menu-item" key={dish.id}>
                      <div>
                        <strong>{dish.name}</strong>
                        <p>
                          {rupees(dish.price)} · {dish.veg_type}
                        </p>
                        {!dish.safe_for_user && (
                          <p className="group-dish-blocked">
                            {dish.blocked_reason || "Unavailable for your profile"}
                          </p>
                        )}
                      </div>

                      <button
                        type="button"
                        className="group-secondary-button"
                        disabled={loading || !dish.safe_for_user}
                        onClick={() => handleAddHostItem(dish)}
                      >
                        Add
                      </button>
                    </div>
                  ))}
                </div>
              </section>

              <section className="group-card group-checkout-card">
                <h2>Ready to check out?</h2>
                <p>
                  Review everyone's selections before placing one combined order.
                  Delivery will go to your saved address.
                </p>

                {!preview ? (
                  <button
                    type="button"
                    className="group-primary-button"
                    disabled={
                      loading ||
                      !hostCart ||
                      hostCart.total_quantity === 0
                    }
                    onClick={handlePreview}
                  >
                    {loading ? "Preparing preview..." : "Review group order"}
                  </button>
                ) : (
                  <>
                    <div className="group-preview-details">
                      <p>
                        <span>Restaurant</span>
                        <strong>{preview.restaurant_name}</strong>
                      </p>
                      <p>
                        <span>Delivery address</span>
                        <strong>{preview.delivery_address}</strong>
                      </p>

                      {preview.items.map((item) => (
                        <p key={item.dish_id}>
                          <span>{item.dish_name} × {item.quantity}</span>
                          <strong>{rupees(item.line_total)}</strong>
                        </p>
                      ))}

                      <p>
                        <span>Subtotal</span>
                        <strong>{rupees(preview.subtotal)}</strong>
                      </p>
                      <p>
                        <span>Delivery fee</span>
                        <strong>{rupees(preview.delivery_fee)}</strong>
                      </p>
                      <p className="group-preview-total">
                        <span>Final total</span>
                        <strong>{rupees(preview.total_amount)}</strong>
                      </p>
                    </div>

                    {preview.requires_high_value_confirm && (
                      <div className="group-approval">
                        <p>
                          This order exceeds ₹2,000. Additional approval is required.
                        </p>

                        {highValueApproved ? (
                          <p className="group-approval-success">
                            ✓ High-value approval recorded.
                          </p>
                        ) : (
                          <button
                            type="button"
                            className="group-secondary-button"
                            onClick={handleHighValueApproval}
                            disabled={loading}
                          >
                            Approve high-value order
                          </button>
                        )}
                      </div>
                    )}

                    <form onSubmit={handlePlaceOrder}>
                      <label htmlFor="group-checkout-pin">
                        Enter your Host PIN
                      </label>
                      <input
                        id="group-checkout-pin"
                        type="password"
                        inputMode="numeric"
                        autoComplete="off"
                        maxLength={4}
                        pattern="[0-9]{4}"
                        placeholder="Four-digit PIN"
                        value={checkoutPin}
                        onChange={(event) =>
                          setCheckoutPin(
                            event.target.value.replace(/\D/g, "").slice(0, 4)
                          )
                        }
                        required
                      />

                      <button
                        type="submit"
                        className="group-primary-button"
                        disabled={
                          loading ||
                          (preview.requires_high_value_confirm &&
                            !highValueApproved)
                        }
                      >
                        {loading ? "Placing order..." : "Place group order"}
                      </button>
                    </form>

                    <button
                      type="button"
                      className="group-text-button"
                      disabled={loading}
                      onClick={() => {
                        setPreview(null);
                        setCheckoutPin("");
                        setHighValueApproved(false);
                      }}
                    >
                      Cancel preview
                    </button>
                  </>
                )}
              </section>
            </>
          )}

          {hostCart?.status === "PLACED" && (
            <section className="group-card group-placed-card">
              <h2>Group order placed</h2>
              <p>This group has completed checkout. No more changes are allowed.</p>
              {orderSuccess && <strong>Order ID: {orderSuccess.id}</strong>}
            </section>
          )}

          <button
            type="button"
            className="group-text-button"
            onClick={handleStartNewGroup}
          >
            Start another group
          </button>
        </>
      )}

      {orderSuccess && (
        <section className="group-card group-placed-card">
          <h2>Order successfully placed!</h2>
          <p>Order ID: <strong>{orderSuccess.id}</strong></p>
          <p>Total: <strong>{rupees(orderSuccess.total_amount)}</strong></p>
          <p>Delivery estimate: {orderSuccess.eta_minutes} minutes</p>
        </section>
      )}
    </section>
  );
}