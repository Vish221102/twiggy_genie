import { useCallback, useEffect, useState } from "react";

import {
  joinGroupSession,
  getSavedGroupGuestSession,
  clearGroupGuestSession,
  fetchGroupGuestMenu,
  fetchGroupGuestCart,
  addGroupGuestCartItem,
  updateGroupGuestCartItem,
} from "./api";

import "./GuestGroupPage.css";

const ALLERGEN_OPTIONS = [
  "peanut",
  "tree_nut",
  "dairy",
  "egg",
  "soy",
  "gluten",
  "shellfish",
  "sesame",
];

export default function GuestGroupPage({ inviteToken }) {
  const [initialSession] = useState(
    () => getSavedGroupGuestSession(inviteToken)
  );

  const [session, setSession] = useState(initialSession);
  const [menu, setMenu] = useState([]);
  const [cart, setCart] = useState(null);

  const [displayName, setDisplayName] = useState("");
  const [diet, setDiet] = useState("veg");
  const [allergens, setAllergens] = useState([]);

  const [loading, setLoading] = useState(Boolean(initialSession));
  const [busy, setBusy] = useState(false);
  const [addingDishId, setAddingDishId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadGuestData = useCallback(async (groupId) => {
    const [menuData, cartData] = await Promise.all([
      fetchGroupGuestMenu(groupId),
      fetchGroupGuestCart(groupId),
    ]);

    return { menuData, cartData };
  }, []);

  // Restore the guest session when the invitation URL is refreshed.
  useEffect(() => {
    if (!initialSession) return undefined;

    let active = true;

    const restoreSession = async () => {
      try {
        const { menuData, cartData } = await loadGuestData(
          initialSession.group_id
        );

        if (active) {
          setMenu(menuData.dishes || []);
          setCart(cartData);
        }
      } catch (err) {
        if (active) {
          setError(
            `${err.message} You may need to join the group again.`
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    };

    restoreSession();

    return () => {
      active = false;
    };
  }, [initialSession, loadGuestData]);

  const handleAllergenChange = (allergen) => {
    setAllergens((previous) =>
      previous.includes(allergen)
        ? previous.filter((item) => item !== allergen)
        : [...previous, allergen]
    );
  };

  const handleJoin = async (event) => {
    event.preventDefault();

    if (!displayName.trim()) {
      setError("Please enter your name.");
      return;
    }

    setBusy(true);
    setError("");

    try {
      const result = await joinGroupSession({
        inviteToken,
        displayName: displayName.trim(),
        diet,
        allergens,
      });

      setSession(result);

      const { menuData, cartData } = await loadGuestData(
        result.group_id
      );

      setMenu(menuData.dishes || []);
      setCart(cartData);
      setNotice("You have successfully joined the group.");
    } catch (err) {
      setError(err.message || "Unable to join the group.");
    } finally {
      setBusy(false);
    }
  };

  const handleAddItem = async (dish) => {
    if (!dish.safe_for_member) return;

    setAddingDishId(dish.id);
    setError("");
    setNotice("");

    try {
      const updatedCart = await addGroupGuestCartItem(
        session.group_id,
        dish.id,
        1
      );

      setCart(updatedCart);
      setNotice(`${dish.name} added to your selections.`);
    } catch (err) {
      setError(err.message || "Unable to add this dish.");
    } finally {
      setAddingDishId(null);
    }
  };

  const handleQuantityChange = async (dishId, quantity) => {
    if (quantity < 0 || quantity > 50) return;

    setBusy(true);
    setError("");

    try {
      const updatedCart = await updateGroupGuestCartItem(
        session.group_id,
        dishId,
        quantity
      );

      setCart(updatedCart);
      setNotice("Your selections have been updated.");
    } catch (err) {
      setError(err.message || "Unable to update your selections.");
    } finally {
      setBusy(false);
    }
  };

  const handleLeave = () => {
    clearGroupGuestSession(session.group_id, inviteToken);

    setSession(null);
    setMenu([]);
    setCart(null);
    setNotice("");
    setError("");
  };

  if (loading) {
    return (
      <main className="guest-group-page">
        <p>Restoring your group session...</p>
      </main>
    );
  }

  return (
    <main className="guest-group-page">
      <header className="guest-header">
        <p className="guest-eyebrow">TWIGGY GROUP ORDER</p>
        <h1>Order together</h1>
        <p>Join your friend's group order and add your food selections.</p>
      </header>

      {error && (
        <div className="guest-alert guest-error">{error}</div>
      )}

      {notice && (
        <div className="guest-alert guest-success">{notice}</div>
      )}

      {!session ? (
        <section className="guest-card guest-join-card">
          <h2>Join your group</h2>
          <p>Tell us a little about yourself before exploring the menu.</p>

          <form onSubmit={handleJoin}>
            <label htmlFor="guest-name">Your name</label>
            <input
              id="guest-name"
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
              placeholder="Enter your name"
              maxLength={120}
              required
            />

            <label htmlFor="guest-diet">Dietary preference</label>
            <select
              id="guest-diet"
              value={diet}
              onChange={(event) => setDiet(event.target.value)}
            >
              <option value="veg">Vegetarian</option>
              <option value="jain">Jain</option>
              <option value="eggetarian">Eggetarian</option>
              <option value="nonveg">Non-vegetarian</option>
            </select>

            <fieldset className="guest-allergens">
              <legend>Select your allergens</legend>

              <div className="guest-allergen-grid">
                {ALLERGEN_OPTIONS.map((allergen) => (
                  <label key={allergen}>
                    <input
                      type="checkbox"
                      checked={allergens.includes(allergen)}
                      onChange={() => handleAllergenChange(allergen)}
                    />
                    {allergen.replace("_", " ")}
                  </label>
                ))}
              </div>
            </fieldset>

            <button
              type="submit"
              className="guest-primary-button"
              disabled={busy}
            >
              {busy ? "Joining..." : "Join group"}
            </button>
          </form>
        </section>
      ) : (
        <>
          <section className="guest-card guest-group-info">
            <div>
              <p className="guest-eyebrow">YOU'RE PARTICIPATING IN</p>
              <h2>{session.restaurant_name}</h2>
              <p>Welcome, {session.display_name}.</p>
            </div>

            <span className="guest-role">Guest</span>
          </section>

          <section className="guest-card">
            <div className="guest-section-heading">
              <div>
                <h2>Restaurant menu</h2>
                <p>Select dishes for your group order.</p>
              </div>
            </div>

            <div className="guest-menu-list">
              {menu.map((dish) => (
                <article className="guest-menu-item" key={dish.id}>
                  <div>
                    <strong>{dish.name}</strong>
                    <p>
                      {dish.veg_type}
                      {dish.jain_friendly ? " · Jain friendly" : ""}
                    </p>
                    {dish.allergens?.length > 0 && (
                      <p>Contains: {dish.allergens.join(", ")}</p>
                    )}

                    {!dish.safe_for_member && (
                      <p className="guest-blocked">
                        {dish.blocked_reason || "Not suitable for your profile"}
                      </p>
                    )}
                  </div>

                  <button
                    type="button"
                    className="guest-secondary-button"
                    disabled={
                      busy ||
                      addingDishId === dish.id ||
                      !dish.safe_for_member
                    }
                    onClick={() => handleAddItem(dish)}
                  >
                    {addingDishId === dish.id
                      ? "Adding..."
                      : dish.safe_for_member
                        ? "Add"
                        : "Unavailable"}
                  </button>
                </article>
              ))}

              {menu.length === 0 && (
                <p>No menu items are currently available.</p>
              )}
            </div>
          </section>

          <section className="guest-card">
            <h2>Your selections</h2>

            {!cart?.items?.length ? (
              <p className="guest-muted">You haven't selected anything yet.</p>
            ) : (
              <>
                {cart.items.map((item) => (
                  <div className="guest-cart-item" key={item.dish_id}>
                    <div>
                      <strong>{item.dish_name}</strong>
                      <p>{item.veg_type}</p>
                    </div>

                    <div className="guest-quantity">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          handleQuantityChange(
                            item.dish_id,
                            item.quantity - 1
                          )
                        }
                        aria-label={`Remove one ${item.dish_name}`}
                      >
                        −
                      </button>

                      <span>{item.quantity}</span>

                      <button
                        type="button"
                        disabled={busy || item.quantity >= 50}
                        onClick={() =>
                          handleQuantityChange(
                            item.dish_id,
                            item.quantity + 1
                          )
                        }
                        aria-label={`Add one ${item.dish_name}`}
                      >
                        +
                      </button>
                    </div>
                  </div>
                ))}

                <div className="guest-cart-summary">
                  <span>Total items</span>
                  <strong>{cart.total_quantity}</strong>
                </div>
              </>
            )}

            <p className="guest-privacy-note">
              Your selections are visible to the host. Only the host can
              view prices and place the combined order.
            </p>
          </section>

          <button
            type="button"
            className="guest-text-button"
            onClick={handleLeave}
          >
            Leave guest session
          </button>
        </>
      )}
    </main>
  );
}