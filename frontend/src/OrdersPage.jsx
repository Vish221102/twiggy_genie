import { useCallback, useEffect, useState } from "react";
import { fetchOrders } from "./api";

function formatDate(value) {
  if (!value) return "Date unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";

  return date.toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function formatStatus(status) {
  return String(status || "UNKNOWN")
    .toLowerCase()
    .replaceAll("_", " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function statusClass(status) {
  return String(status || "unknown").toLowerCase().replace(/[^a-z0-9-]/g, "-");
}

export default function OrdersPage({ rupees }) {
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const data = await fetchOrders();
      setOrders(data);
    } catch (err) {
      setError(err.message || "Unable to load your orders.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let isActive = true;

    fetchOrders()
      .then((data) => {
        if (isActive) setOrders(data);
      })
      .catch((err) => {
        if (isActive) setError(err.message || "Unable to load your orders.");
      })
      .finally(() => {
        if (isActive) setLoading(false);
      });

    return () => {
      isActive = false;
    };
  }, []);

  return (
    <section className="orders-page">
      <div className="orders-heading">
        <div>
          <p className="eyebrow">YOUR ORDER HISTORY</p>
          <h1>Your Orders</h1>
          <p>Keep track of your past and current Twiggy orders.</p>
        </div>

        <button
          className="refresh-restaurants"
          type="button"
          onClick={loadOrders}
          disabled={loading}
        >
          {loading ? "Refreshing..." : "↻ Refresh"}
        </button>
      </div>

      {loading ? (
        <div className="orders-state">Loading your orders...</div>
      ) : error ? (
        <div className="orders-state orders-error">
          <p>{error}</p>
          <button type="button" className="refresh-restaurants" onClick={loadOrders}>
            Try again
          </button>
        </div>
      ) : orders.length === 0 ? (
        <div className="orders-empty">
          <div className="orders-empty-icon">🧾</div>
          <h2>No orders yet</h2>
          <p>Your placed orders will appear here. Start a conversation with Genie to discover something delicious.</p>
        </div>
      ) : (
        <div className="orders-list">
          {orders.map((order) => (
            <article className="order-card" key={order.id}>
              <div className="order-card-heading">
                <div>
                  <p className="order-reference" title={order.id}>
                    ORDER · {String(order.id).slice(0, 8).toUpperCase()}
                  </p>
                  <h2>{order.restaurant_name || order.restaurant_id}</h2>
                  <p className="order-date">{formatDate(order.created_at)}</p>
                </div>
                <span className={`order-status status-${statusClass(order.status)}`}>
                  {formatStatus(order.status)}
                </span>
              </div>

              <div className="order-item-summary">
                {(order.items || []).map((item) => (
                  <div className="order-item-row" key={`${order.id}-${item.dish_id}`}>
                    <span>{item.quantity} × {item.dish_name}</span>
                    <strong>{rupees(item.line_total)}</strong>
                  </div>
                ))}
              </div>

              <div className="order-card-footer">
                <span>{(order.items || []).length} {(order.items || []).length === 1 ? "item" : "items"}</span>
                <div>
                  <span>Total</span>
                  <strong>{rupees(order.total_amount)}</strong>
                </div>
              </div>

              <details className="order-details">
                <summary>View order details</summary>
                <div className="order-detail-grid">
                  <span>Subtotal</span>
                  <strong>{rupees(order.subtotal)}</strong>
                  <span>Delivery fee</span>
                  <strong>{rupees(order.delivery_fee)}</strong>
                  <span>Delivery address</span>
                  <strong>{order.delivery_address || "Not available"}</strong>
                  <span>Estimated delivery</span>
                  <strong>{order.eta_minutes} minutes</strong>
                </div>

                {order.status_history?.length > 0 && (
                  <div className="order-timeline">
                    <strong>Status history</strong>
                    {order.status_history.map((entry, index) => (
                      <div className="order-timeline-entry" key={`${order.id}-status-${index}`}>
                        <span>{formatStatus(entry.status)}</span>
                        <time>{formatDate(entry.at)}</time>
                      </div>
                    ))}
                  </div>
                )}
              </details>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
