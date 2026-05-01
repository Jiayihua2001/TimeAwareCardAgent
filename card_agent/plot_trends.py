"""
plot_trends.py — Generate bonus trend plots for recommended cards

Creates matplotlib charts showing historical signup bonus trends,
with the current bonus highlighted and all-time high / average marked.

Usage:
    # Plot trends for specific cards
    python plot_trends.py "Chase Sapphire Reserve" "Capital One Venture" "Amex Platinum"

    # Called programmatically from orchestrator
    from plot_trends import plot_recommended_cards
    plot_recommended_cards(card_names, output_path="trends.png")
"""

from __future__ import annotations
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import matplotlib
matplotlib.use("Agg")  # non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import FancyBboxPatch

from historical_trends import load_trends, find_card_trend, CardTrend


# ── Color Palette ─────────────────────────────────────────────────────

COLORS = [
    "#2563EB",  # blue
    "#DC2626",  # red
    "#059669",  # green
    "#D97706",  # amber
    "#7C3AED",  # purple
    "#DB2777",  # pink
    "#0891B2",  # cyan
    "#EA580C",  # orange
]


def plot_recommended_cards(
    card_names: list[str],
    output_path: str = "trend_plots.png",
    title: str = "Signup Bonus Trends — Recommended Cards",
    trends: dict[str, CardTrend] | None = None,
) -> str | None:
    """
    Generate a multi-panel trend plot for recommended cards.

    Args:
        card_names: List of card names to plot (up to 8)
        output_path: Where to save the PNG
        title: Plot title
        trends: Pre-loaded trends (loads from file if None)

    Returns:
        Path to saved plot, or None if no data.
    """
    if trends is None:
        trends = load_trends()
    if not trends:
        print("[PlotTrends] No trend data available. Run historical_trends.py build first.")
        return None

    # Find trends for each card
    card_trends = []
    for name in card_names[:8]:
        trend = find_card_trend(name, trends)
        if trend and len(trend.data_points) >= 2:
            card_trends.append(trend)

    if not card_trends:
        print("[PlotTrends] No trend data found for any of the requested cards.")
        return None

    n_cards = len(card_trends)
    n_cols = min(n_cards, 2)
    n_rows = (n_cards + n_cols - 1) // n_cols

    fig, axes = plt.subplots(
        n_rows, n_cols,
        figsize=(7 * n_cols, 3.5 * n_rows),
        squeeze=False,
    )
    fig.suptitle(title, fontsize=14, fontweight="bold", y=1.02)

    for idx, trend in enumerate(card_trends):
        row, col = idx // n_cols, idx % n_cols
        ax = axes[row][col]
        color = COLORS[idx % len(COLORS)]

        # Parse dates and values
        dates = []
        values = []
        for dp in trend.data_points:
            try:
                dt = datetime.strptime(dp.date, "%Y-%m")
                dates.append(dt)
                values.append(dp.bonus_points)
            except ValueError:
                continue

        if not dates:
            ax.set_visible(False)
            continue

        # Plot the trend line
        ax.fill_between(dates, values, alpha=0.15, color=color, step="post")
        ax.step(dates, values, where="post", color=color, linewidth=2.0, label="Bonus")

        # Mark current value
        ax.plot(dates[-1], values[-1], "o", color=color, markersize=8, zorder=5)

        # All-time high line
        high = trend.all_time_high
        avg = trend.average_bonus
        ax.axhline(y=high, color="red", linestyle="--", linewidth=0.8, alpha=0.6)
        ax.axhline(y=avg, color="gray", linestyle=":", linewidth=0.8, alpha=0.6)

        # Labels
        ax.text(dates[-1], high * 1.02, f"High: {high:,}", fontsize=7,
                color="red", ha="right", alpha=0.8)
        ax.text(dates[-1], avg * 0.97, f"Avg: {avg:,.0f}", fontsize=7,
                color="gray", ha="right", alpha=0.8)

        # Verdict badge
        if trend.is_at_high:
            verdict = "★ AT ALL-TIME HIGH"
            badge_color = "#059669"
        elif values[-1] >= high * 0.9:
            verdict = "Near High"
            badge_color = "#D97706"
        elif values[-1] > avg:
            verdict = "Above Avg"
            badge_color = "#2563EB"
        else:
            verdict = "Below Avg — Wait"
            badge_color = "#DC2626"

        ax.text(
            0.02, 0.95, verdict, transform=ax.transAxes,
            fontsize=8, fontweight="bold", color="white",
            bbox=dict(boxstyle="round,pad=0.3", facecolor=badge_color, alpha=0.85),
            verticalalignment="top",
        )

        # Currency label
        currency = trend.data_points[-1].bonus_currency if trend.data_points else "points"
        if currency == "$":
            ylabel = "Signup Bonus ($)"
        else:
            ylabel = f"Signup Bonus ({currency})"

        # Title and formatting
        ax.set_title(f"{trend.card_name}", fontsize=10, fontweight="bold", pad=8)
        ax.set_ylabel(ylabel, fontsize=8)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=3, maxticks=8))
        plt.setp(ax.xaxis.get_majorticklabels(), rotation=30, fontsize=7)
        ax.tick_params(axis="y", labelsize=7)
        ax.grid(axis="y", alpha=0.3)
        ax.set_xlim(left=min(dates), right=max(dates))

        # Add current value annotation
        ax.annotate(
            f"Current: {values[-1]:,}",
            xy=(dates[-1], values[-1]),
            xytext=(-60, 15), textcoords="offset points",
            fontsize=8, fontweight="bold", color=color,
            arrowprops=dict(arrowstyle="->", color=color, lw=1.0),
        )

    # Hide empty subplots
    for idx in range(n_cards, n_rows * n_cols):
        row, col = idx // n_cols, idx % n_cols
        axes[row][col].set_visible(False)

    plt.tight_layout()
    fig.savefig(output_path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[PlotTrends] Saved trend plot: {output_path}")
    return output_path


# ── CLI ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python plot_trends.py <card1> <card2> ...")
        print("Example: python plot_trends.py 'Chase Sapphire Reserve' 'Capital One Venture' 'Amex Platinum'")
        sys.exit(1)

    card_names = sys.argv[1:]
    plot_recommended_cards(card_names)
