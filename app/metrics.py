"""Métricas personalizadas de Prometheus para FitBook."""

from prometheus_client import Counter

fitbook_bookings_total = Counter(
    "fitbook_bookings_total",
    "Total de operaciones de reserva de clases en FitBook",
    labelnames=["action"],
)

# Inicializar series esperadas para visibilidad inmediata en /metrics
for _action in ("created", "cancelled", "rejected_full"):
    fitbook_bookings_total.labels(action=_action)
