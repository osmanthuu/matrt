"""
app.py
Supermarket Sales Analytics Dashboard — main Streamlit entry point.

Run with:  streamlit run app.py
"""

import streamlit as st
import pandas as pd
import plotly.express as px

from data_utils import load_and_clean_data, ValidationError, get_available_optional_columns, OPTIONAL_COLUMNS
from analysis import (
    filter_by_period,
    product_summary,
    best_worst_performers,
    abc_analysis,
    abc_summary_table,
    monthly_trend,
    yearly_trend,
    top_products_per_month,
)
from basket_analysis import find_association_rules, BasketAnalysisError, MLXTEND_AVAILABLE

st.set_page_config(
    page_title="Supermarket Sales Analytics",
    page_icon="🛒",
    layout="wide",
)

# ---------------------------------------------------------------------------
# Sidebar: file upload
# ---------------------------------------------------------------------------
st.sidebar.title("🛒 Supermarket Analytics")
uploaded_file = st.sidebar.file_uploader(
    "Upload sales data (.xlsx, .xls, .csv)", type=["xlsx", "xls", "csv"]
)

with st.sidebar.expander("Required columns"):
    st.markdown(
        "- **product_name**\n- **category**\n- **date**\n- **quantity**\n- **revenue**\n\n"
        "Optional: **cost** (margins), **transaction_id** (basket analysis), **store**"
    )

if uploaded_file is None:
    st.title("🛒 Supermarket Sales Analytics")
    st.info("👈 Upload an Excel or CSV file in the sidebar to get started.")
    st.markdown(
        "This dashboard will show you:\n"
        "- Best & worst selling products (by revenue, quantity, or margin)\n"
        "- ABC classification (which products actually drive your revenue)\n"
        "- Monthly / yearly sales trends\n"
        "- Market basket analysis (which products sell well together)"
    )
    st.stop()

# ---------------------------------------------------------------------------
# Load & validate
# ---------------------------------------------------------------------------
try:
    df = load_and_clean_data(uploaded_file.getvalue(), uploaded_file.name)
except ValidationError as e:
    st.error(str(e))
    st.stop()

for w in df.attrs.get("warnings", []):
    st.sidebar.warning(w)

optional_available = get_available_optional_columns(df)

# ---------------------------------------------------------------------------
# Sidebar: filters
# ---------------------------------------------------------------------------
st.sidebar.markdown("---")
st.sidebar.subheader("Filters")

period = st.sidebar.radio("Time period", ["All time", "Yearly", "Monthly"], horizontal=False)

year_choice, month_choice = None, None
if period == "Yearly":
    years = sorted(df["year"].dropna().unique().astype(int), reverse=True)
    year_choice = st.sidebar.selectbox("Year", years)
elif period == "Monthly":
    months = sorted(df["month"].dropna().unique(), reverse=True)
    month_choice = st.sidebar.selectbox("Month", months)

if "category" in df.columns:
    categories = sorted(df["category"].dropna().unique())
    selected_categories = st.sidebar.multiselect("Category", categories, default=categories)
    df = df[df["category"].isin(selected_categories)]

if optional_available.get("store"):
    stores = sorted(df["store"].dropna().unique())
    selected_stores = st.sidebar.multiselect("Store", stores, default=stores)
    df = df[df["store"].isin(selected_stores)]

filtered_df = filter_by_period(df, period, year_choice, month_choice)

if filtered_df.empty:
    st.warning("No data matches the selected filters.")
    st.stop()

rank_by_options = ["revenue", "quantity"]
if optional_available.get("cost"):
    rank_by_options.append("profit")
rank_by = st.sidebar.selectbox("Rank best/worst by", rank_by_options)
top_n = st.sidebar.slider("How many products to show", 5, 30, 10)

# ---------------------------------------------------------------------------
# Precompute shared summary
# ---------------------------------------------------------------------------
summary = product_summary(filtered_df)

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
st.title("🛒 Supermarket Sales Analytics")

tab_overview, tab_best, tab_worst, tab_trends, tab_basket = st.tabs(
    ["📊 Overview", "🏆 Best Sellers", "📉 Worst Performers", "📈 Trends", "🧺 Basket Analysis"]
)

# --- Overview -----------------------------------------------------------
with tab_overview:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Revenue", f"{filtered_df['revenue'].sum():,.0f}")
    c2.metric("Units Sold", f"{filtered_df['quantity'].sum():,.0f}")
    c3.metric("Products", f"{filtered_df['product_name'].nunique():,}")
    if optional_available.get("cost"):
        total_profit = summary["profit"].sum()
        c4.metric("Total Profit", f"{total_profit:,.0f}")
    else:
        c4.metric("Transactions", f"{len(filtered_df):,}")

    st.subheader("ABC Classification")
    st.caption(
        "A = top 80% of revenue, B = next 15%, C = bottom 5%. "
        "Focus attention (promotions, stock priority) on A products."
    )
    abc_df = abc_analysis(summary)
    abc_tiers = abc_summary_table(abc_df)

    col_a, col_b = st.columns([1, 2])
    with col_a:
        st.dataframe(abc_tiers, use_container_width=True, hide_index=True)
    with col_b:
        fig = px.pie(abc_tiers, names="abc_class", values="total_revenue",
                     title="Revenue share by ABC class", hole=0.4)
        st.plotly_chart(fig, use_container_width=True)

    with st.expander("See full ABC-classified product list"):
        st.dataframe(
            abc_df[["product_name", "revenue", "cum_pct", "abc_class"]],
            use_container_width=True, hide_index=True,
        )

# --- Best Sellers ---------------------------------------------------------
with tab_best:
    st.subheader(f"Top {top_n} products by {rank_by}")
    top, _ = best_worst_performers(summary, n=top_n, rank_by=rank_by)
    fig = px.bar(top, x=rank_by, y="product_name", orientation="h",
                 color=rank_by, color_continuous_scale="Greens")
    fig.update_layout(yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(top, use_container_width=True, hide_index=True)

# --- Worst Performers -------------------------------------------------
with tab_worst:
    st.subheader(f"Bottom {top_n} products by {rank_by}")
    st.caption("Consider these for discontinuation, repricing, or promotional bundling.")
    _, bottom = best_worst_performers(summary, n=top_n, rank_by=rank_by)
    fig = px.bar(bottom, x=rank_by, y="product_name", orientation="h",
                 color=rank_by, color_continuous_scale="Reds")
    fig.update_layout(yaxis={"categoryorder": "total descending"})
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(bottom, use_container_width=True, hide_index=True)

# --- Trends -----------------------------------------------------------
with tab_trends:
    st.subheader("Revenue trend over time")
    m_trend = monthly_trend(filtered_df)
    fig = px.line(m_trend, x="year_month", y="revenue", markers=True,
                   title="Monthly revenue")
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Year-over-year comparison")
    y_trend = yearly_trend(filtered_df)
    fig2 = px.bar(y_trend, x="year", y="revenue", text_auto=".2s")
    st.plotly_chart(fig2, use_container_width=True)

    st.subheader("Drill into a single product")
    product_choice = st.selectbox("Product", sorted(filtered_df["product_name"].unique()))
    p_trend = monthly_trend(filtered_df, product_name=product_choice)
    fig3 = px.line(p_trend, x="year_month", y="revenue", markers=True,
                    title=f"Monthly revenue — {product_choice}")
    st.plotly_chart(fig3, use_container_width=True)

    st.subheader("#1 product by month (seasonality check)")
    st.caption("If the same product isn't #1 every month, you likely have seasonal demand.")
    top_monthly = top_products_per_month(filtered_df, n=1)
    st.dataframe(top_monthly, use_container_width=True, hide_index=True)

# --- Basket Analysis ----------------------------------------------------
with tab_basket:
    st.subheader("Which products sell well together?")
    if not MLXTEND_AVAILABLE:
        st.error("mlxtend isn't installed. Run `pip install mlxtend` and restart the app.")
    elif not optional_available.get("transaction_id"):
        st.warning(
            "This needs a 'transaction_id' column in your data (grouping product rows "
            "bought in the same trip). Add it to your Excel file to enable this tab."
        )
    else:
        c1, c2 = st.columns(2)
        min_support = c1.slider("Minimum support", 0.005, 0.2, 0.02, 0.005,
                                 help="How often the combination must appear across all baskets.")
        min_confidence = c2.slider("Minimum confidence", 0.1, 0.9, 0.3, 0.05,
                                    help="How reliably buying X leads to buying Y.")
        try:
            rules = find_association_rules(
                filtered_df, min_support=min_support, min_confidence=min_confidence, top_n=25
            )
            st.caption("Sorted by 'lift' — higher means a stronger real association, good bundle/shelf-placement candidates.")
            st.dataframe(rules, use_container_width=True, hide_index=True)
        except BasketAnalysisError as e:
            st.warning(str(e))

st.sidebar.markdown("---")
st.sidebar.caption("Built with Streamlit • pandas • plotly • mlxtend")