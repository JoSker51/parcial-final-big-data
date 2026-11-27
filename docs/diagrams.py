"""Genera docs/img/arquitectura.png y docs/img/estrella.png (matplotlib, sin dependencias externas)."""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT = os.path.join(os.path.dirname(__file__), "img")
os.makedirs(OUT, exist_ok=True)
AWS = "#FF9900"
BLUE = "#2F6DB5"
GREY = "#5F6B7A"
GREEN = "#2E8B57"


def box(ax, x, y, w, h, title, sub="", color=AWS, fs=10):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc="white", ec=color, lw=2))
    ax.text(x + w / 2, y + h * (0.64 if sub else 0.5), title, ha="center", va="center", fontsize=fs, weight="bold")
    if sub:
        ax.text(x + w / 2, y + h * 0.3, sub, ha="center", va="center", fontsize=fs - 2.5, color=GREY)


def arrow(ax, p, q, label="", color="#333", style="-|>", ls="-", lx=0, ly=0.12):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=14, color=color, lw=1.6, ls=ls))
    if label:
        ax.text((p[0] + q[0]) / 2 + lx, (p[1] + q[1]) / 2 + ly, label, ha="center", fontsize=7.8, color=color)


def architecture():
    fig, ax = plt.subplots(figsize=(13, 7.6))
    ax.set_xlim(0, 13)
    ax.set_ylim(0, 7.6)
    ax.axis("off")
    # EC2 container
    ax.add_patch(FancyBboxPatch((0.2, 2.6), 5.4, 4.3, boxstyle="round,pad=0.02,rounding_size=0.1",
                                fc="#FFF7EC", ec=AWS, lw=1.2, ls="--"))
    ax.text(1.75, 6.65, "EC2 t3.small · Elastic IP · LabInstanceProfile", fontsize=9, color=AWS, weight="bold")
    box(ax, 0.5, 5.2, 2.4, 1.1, "API FastAPI", "búsqueda · reserva · cancelación", BLUE)
    box(ax, 3.1, 5.2, 2.3, 1.1, "Publicador", "cola en memoria → PutRecords", BLUE)
    box(ax, 0.5, 2.9, 2.4, 1.3, "PostgreSQL 15", "flight · reservation\nlive_event · checkpoint", BLUE)
    box(ax, 3.1, 2.9, 2.3, 1.3, "Consumidor", "1 lector del shard\n(systemd)", BLUE)
    box(ax, 6.4, 4.9, 2.0, 1.5, "Kinesis", "1 shard aprovisionado\n24 h · sin EFO")
    box(ax, 6.4, 1.6, 2.0, 1.4, "S3 landing zone", "raw/events/*.json.gz")
    box(ax, 9.2, 1.6, 1.8, 1.4, "Athena (CTAS)", "ETL micro-lotes\nworkgroup ≤ 1 GB")
    box(ax, 9.2, 4.2, 1.8, 1.4, "S3 star/", "Parquet\nfact_search por mes")
    box(ax, 11.3, 4.2, 1.5, 1.4, "Glue Data\nCatalog", "5 tablas")
    box(ax, 11.3, 1.6, 1.5, 1.4, "Analistas /\nharness", "SQL en Athena", GREEN)
    ax.text(0.5, 7.3, "Usuarios / harness", fontsize=9, color=GREEN, weight="bold")
    arrow(ax, (1.2, 7.2), (1.2, 6.32), "HTTP :8000", GREEN, lx=0.55, ly=0.05)
    arrow(ax, (2.9, 5.75), (3.1, 5.75))
    arrow(ax, (5.4, 5.75), (6.4, 5.75), "eventos (async)", lx=0)
    arrow(ax, (1.7, 5.2), (1.7, 4.2), "reserva con FOR UPDATE", BLUE, lx=0.85, ly=0)
    arrow(ax, (6.9, 4.9), (4.6, 4.2), "GetRecords 1/s", lx=0.9, ly=-0.25)
    arrow(ax, (3.1, 3.5), (2.9, 3.5))
    ax.text(2.85, 2.65, "live_event (camino rápido, segundos)", fontsize=7.8, color=BLUE, ha="right")
    arrow(ax, (4.6, 2.9), (6.4, 2.2), "lote gzip cada 60 s", lx=-0.6, ly=-0.45)
    arrow(ax, (8.4, 2.3), (9.2, 2.3))
    arrow(ax, (10.1, 3.0), (10.1, 4.2), "CTAS", lx=0.35, ly=0)
    arrow(ax, (11.0, 4.9), (11.3, 4.9))
    arrow(ax, (11.0, 2.3), (11.3, 2.3), style="<|-")
    ax.plot([2.0, 2.0, 10.1], [2.6, 1.0, 1.0], ls="--", color=GREY, lw=1.6)
    arrow(ax, (10.1, 1.0), (10.1, 1.6), color=GREY, ls="--")
    ax.text(5.5, 1.1, "POST /admin/refresh-star (timer cada 10 min o el harness) lanza los CTAS", fontsize=8, color=GREY)
    ax.text(3.0, 0.3, "Camino analítico (minutos): eventos → S3 → deduplicar, fecha por event_ts, as-of join SCD2 → Parquet",
            fontsize=9, color=GREY)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "arquitectura.png"), dpi=170)
    plt.close(fig)


def table(ax, x, y, name, cols, color, w=2.9):
    lh = 0.27
    h = lh * (len(cols) + 1) + 0.1
    ax.add_patch(FancyBboxPatch((x, y - h), w, h, boxstyle="round,pad=0.02,rounding_size=0.06", fc="white", ec=color, lw=2))
    ax.add_patch(FancyBboxPatch((x, y - lh - 0.05), w, lh + 0.05, boxstyle="round,pad=0.02,rounding_size=0.06",
                                fc=color, ec=color, lw=2))
    ax.text(x + w / 2, y - lh / 2 - 0.02, name, ha="center", va="center", color="white", weight="bold", fontsize=9.5)
    for i, c in enumerate(cols):
        extra = c.startswith("+")
        ax.text(x + 0.12, y - lh * (i + 1.5) - 0.05, c.lstrip("+"), fontsize=7.6, va="center",
                color=GREY if extra else "#111", style="italic" if extra else "normal")
    return (x, y - h, w, h)


def star():
    fig, ax = plt.subplots(figsize=(13, 8.4))
    ax.set_xlim(0, 13)
    ax.set_ylim(0, 8.4)
    ax.axis("off")
    F, D = "#C0392B", BLUE
    table(ax, 0.3, 8.1, "dim_date (conformada)", ["date_key PK (yyyymmdd)", "full_date", "year · quarter · month",
          "weekday (1=lun) · weekday_name", "is_weekend", "is_holiday · holiday_name", "is_long_weekend",
          "+month_name · year_month", "+day_of_month"], D)
    table(ax, 9.6, 8.1, "dim_route (SCD2, conformada)", ["route_key PK (sustituta)", "route (clave natural)",
          "origin · destination · region", "route_category", "valid_from (incl.) · valid_to (excl.)", "is_current",
          "+version", "+miembro 0 = UNKNOWN"], D, w=3.2)
    table(ax, 9.6, 2.6, "dim_fare_class", ["fare_class_key PK", "fare_class", "+is_premium", "+0 = UNKNOWN"], D)
    table(ax, 4.9, 8.1, "fact_search", ["grano: 1 fila por búsqueda", "event_id (único)", "date_key FK · route_key FK",
          "results_count", "searches (=1)", "+event_ts · travel_date", "+days_to_travel",
          "PARTITIONED BY month (YYYY-MM)"], F, w=3.3)
    table(ax, 4.9, 3.9, "fact_booking_event", ["grano: 1 fila por evento de reserva", "event_id (único)",
          "date_key FK · route_key FK · fare_class_key FK", "reservation_id · event_type",
          "bookings · cancellations", "revenue_cents (± precio)", "+flight_id · flight_date", "+price_cents · event_ts"], F, w=3.3)
    for (p, q) in [((4.9, 7.0), (3.2, 7.0)), ((4.9, 2.9), (3.2, 6.0)), ((8.2, 7.0), (9.6, 7.0)),
                   ((8.2, 2.9), (9.6, 6.2)), ((8.2, 2.3), (9.6, 2.0))]:
        ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=12, color="#555", lw=1.3))
    ax.text(0.3, 0.35, "En cursiva: atributos añadidos más allá del contrato. Las dos tablas de hechos comparten "
            "dim_date y dim_route (dimensiones conformadas): eso permite la conversión (Q6) y los festivos (Q7).",
            fontsize=8.5, color=GREY)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "estrella.png"), dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    architecture()
    star()
    print("ok")
