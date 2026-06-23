import streamlit as st
import sqlite3
import json
import pandas as pd
import folium
from streamlit_folium import folium_static

# --- Setup Page Configuration ---
st.set_page_config(
    page_title="New Zealand Unified Traffic Density Explorer",
    page_icon="🇳🇿",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- Premium Sleek Custom Styling (Vanilla CSS) ---
st.markdown("""
<style>
    /* Google Fonts Import */
    @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;800&display=swap');
    
    html, body, [class*="css"] {
        font-family: 'Outfit', sans-serif;
    }
    
    /* Sleek Sidebar styling */
    section[data-testid="stSidebar"] {
        background-color: #0d1117;
        border-right: 1px solid #21262d;
    }
    
    /* Card design */
    .kpi-card {
        background: linear-gradient(135deg, #161b22 0%, #0d1117 100%);
        border: 1px solid #30363d;
        border-radius: 12px;
        padding: 16px;
        box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
        margin-bottom: 10px;
        transition: transform 0.2s ease, border-color 0.2s ease;
    }
    .kpi-card:hover {
        transform: translateY(-2px);
        border-color: #58a6ff;
    }
    .kpi-title {
        color: #8b949e;
        font-size: 0.8rem;
        text-transform: uppercase;
        font-weight: 600;
        letter-spacing: 0.05em;
        margin-bottom: 5px;
    }
    .kpi-value {
        color: #f0f6fc;
        font-size: 1.5rem;
        font-weight: 800;
        margin-bottom: 2px;
    }
    .kpi-subtitle {
        color: #58a6ff;
        font-size: 0.75rem;
        font-weight: 400;
    }
    
    /* Glowing Title */
    .glowing-title {
        background: linear-gradient(90deg, #58a6ff, #1f6feb);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-weight: 800;
        font-size: 2.2rem;
        margin-bottom: 5px;
    }
    
    /* Legend Design */
    .legend-box {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 8px;
        padding: 12px;
        margin-top: 15px;
    }
    .legend-item {
        display: flex;
        align-items: center;
        margin-bottom: 6px;
        font-size: 0.85rem;
        color: #c9d1d9;
    }
    .legend-color {
        width: 24px;
        height: 8px;
        border-radius: 4px;
        margin-right: 10px;
    }
</style>
""", unsafe_allow_html=True)

import os
DB_PATH = 'nz_traffic.db' if os.path.exists('nz_traffic.db') else r'C:\Users\VishalArora\.gemini\antigravity\nz_traffic.db'

def get_db_connection():
    return sqlite3.connect(DB_PATH)

# --- Helper Functions for Data Fetching ---
@st.cache_data
def get_available_regions():
    with get_db_connection() as conn:
        df = pd.read_sql_query("SELECT DISTINCT region FROM roads ORDER BY region", conn)
        return df['region'].tolist()

@st.cache_data
def get_region_stats(region):
    with get_db_connection() as conn:
        q_kpi = """
            SELECT 
                COUNT(*) as count,
                SUM(length) as total_len,
                AVG(speed_limit) as avg_speed,
                MAX(hits) as max_hits
            FROM roads 
            WHERE region = ?
        """
        kpis = pd.read_sql_query(q_kpi, conn, params=(region,)).iloc[0]
        
        q_busy = """
            SELECT street_name 
            FROM roads 
            WHERE region = ? AND hits = ? 
            LIMIT 1
        """
        busy_road = pd.read_sql_query(q_busy, conn, params=(region, int(kpis['max_hits'] or 0)))
        busiest_name = busy_road.iloc[0]['street_name'] if not busy_road.empty else "N/A"
        
        q_geo = """
            SELECT 
                AVG(centroid_lat) as lat,
                AVG(centroid_lon) as lon
            FROM roads 
            WHERE region = ?
        """
        geo = pd.read_sql_query(q_geo, conn, params=(region,)).iloc[0]
        
        return {
            "count": int(kpis["count"]),
            "length_km": float(kpis["total_len"] or 0) / 1000.0,
            "avg_speed": float(kpis["avg_speed"] or 0),
            "max_hits": int(kpis["max_hits"] or 0),
            "busiest_name": busiest_name,
            "center_lat": float(geo["lat"] or -41.0),
            "center_lon": float(geo["lon"] or 174.0)
        }

@st.cache_data
def get_overall_stats():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*), SUM(length), AVG(speed_limit), MAX(hits) FROM roads")
        count, length_m, avg_speed, max_hits = cursor.fetchone()
        
        cursor.execute("SELECT street_name FROM roads WHERE hits = ? LIMIT 1", (max_hits,))
        res = cursor.fetchone()
        busiest_name = res[0] if res else "N/A"
        
        return {
            "count": count or 0,
            "length_km": (length_m or 0) / 1000.0,
            "avg_speed": avg_speed or 0,
            "max_hits": max_hits or 0,
            "busiest_name": busiest_name
        }

@st.cache_data
def get_streets_in_region(region):
    with get_db_connection() as conn:
        query = """
            SELECT DISTINCT street_name 
            FROM roads 
            WHERE region = ? AND street_name != ''
            ORDER BY street_name
        """
        df = pd.read_sql_query(query, conn, params=(region,))
        return df['street_name'].tolist()

@st.cache_data
def query_roads(region, min_hits, frc_list, limit=4000):
    """
    Highly cached query for road segments.
    If region is None, it queries nationwide major roads.
    """
    with get_db_connection() as conn:
        frc_placeholders = ",".join("?" for _ in frc_list)
        if region is None:
            query = f"""
                SELECT 
                    id, street_name, hits, frc, speed_limit, length, 
                    points_json, centroid_lat, centroid_lon 
                FROM roads 
                WHERE hits >= ?
                  AND frc IN ({frc_placeholders})
                ORDER BY hits DESC
                LIMIT ?
            """
            params = [min_hits] + frc_list + [limit]
        else:
            query = f"""
                SELECT 
                    id, street_name, hits, frc, speed_limit, length, 
                    points_json, centroid_lat, centroid_lon 
                FROM roads 
                WHERE region = ?
                  AND hits >= ?
                  AND frc IN ({frc_placeholders})
                ORDER BY hits DESC
                LIMIT ?
            """
            params = [region, min_hits] + frc_list + [15000]
        return pd.read_sql_query(query, conn, params=params)

@st.cache_data
def query_specific_street(region, street_name):
    with get_db_connection() as conn:
        query = """
            SELECT 
                id, street_name, hits, frc, speed_limit, length, 
                points_json, centroid_lat, centroid_lon 
            FROM roads 
            WHERE region = ? AND street_name = ?
            ORDER BY hits DESC
        """
        return pd.read_sql_query(query, conn, params=(region, street_name))

# --- Dynamic Color Mapper ---
def get_color_for_hits(hits):
    if hits < 500:
        return "#3a86c8"  # Low traffic (Blue)
    elif hits < 2500:
        return "#ffb703"  # Moderate traffic (Yellow/Gold)
    elif hits < 10000:
        return "#fb8500"  # Heavy traffic (Orange)
    else:
        return "#d90429"  # Extreme traffic (Red)


def simplify_coords(coords, max_points=80):
    if len(coords) <= max_points:
        return coords

    last_index = len(coords) - 1
    step_count = max_points - 1
    sampled_indices = [idx * last_index // step_count for idx in range(max_points)]
    return [coords[idx] for idx in sampled_indices]


@st.cache_data(show_spinner=False)
def get_map_features(selected_region, min_hits, selected_frcs, selected_street):
    selected_frcs = list(selected_frcs)

    if selected_region == "-- Nationwide Overview --":
        df_roads_for_map = query_roads(None, min_hits, selected_frcs)
    else:
        df_roads_for_map = query_roads(selected_region, min_hits, selected_frcs)

        if selected_street != "-- None --":
            highlight_df = query_specific_street(selected_region, selected_street)
            if not highlight_df.empty:
                df_roads_for_map = pd.concat([highlight_df, df_roads_for_map]).drop_duplicates(subset=['id']).reset_index(drop=True)

    map_features = []
    selected_street_lower = selected_street.lower()

    for row in df_roads_for_map.itertuples(index=False):
        try:
            raw_coords = json.loads(str(row.points_json))
            geojson_coords = simplify_coords(raw_coords)

            street_name = str(row.street_name) if pd.notna(row.street_name) and row.street_name else "Unnamed Road"
            hits = int(str(row.hits))
            frc = int(str(row.frc))
            speed_limit = row.speed_limit
            segment_length = float(str(row.length))
            color = get_color_for_hits(hits)
            weight = 4
            opacity = 0.8

            if selected_street != "-- None --" and selected_street_lower in street_name.lower():
                weight = 8
                color = "#00f5ff"
                opacity = 1.0

            map_features.append({
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": geojson_coords,
                },
                "properties": {
                    "street_name": street_name,
                    "hits_display": f"{hits:,}",
                    "frc_name": frc_dict.get(frc, str(frc)),
                    "speed_limit": str(speed_limit),
                    "segment_length": f"{segment_length:.1f}",
                    "tooltip_label": f"{street_name} ({hits:,} hits)",
                    "line_color": color,
                    "line_weight": weight,
                    "line_opacity": opacity,
                },
            })
        except Exception:
            continue

    return {
        "type": "FeatureCollection",
        "features": map_features,
    }


@st.cache_resource(show_spinner=False)
def build_cached_map(selected_region, min_hits, selected_frcs, map_style, selected_street, map_center, zoom_start):
    feature_collection = get_map_features(selected_region, min_hits, selected_frcs, selected_street)

    tiles = "OpenStreetMap"
    attr = ""
    if map_style == "Esri Satellite":
        tiles = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
        attr = "Tiles &copy; Esri &mdash; Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EGP, and the GIS User Community"
    elif map_style == "Esri Hybrid":
        tiles = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
        attr = "Tiles &copy; Esri"

    m = folium.Map(
        location=list(map_center),
        zoom_start=zoom_start,
        tiles=tiles,
        attr=attr,
        control_scale=True,
        width=1350,
        height=900,
    )

    if map_style == "Esri Hybrid":
        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
            attr="Labels &copy; Esri",
            name="Labels",
            overlay=True,
            control=False
        ).add_to(m)

    if feature_collection["features"]:
        folium.GeoJson(
            feature_collection,
            style_function=lambda feature: {
                "color": feature["properties"]["line_color"],
                "weight": feature["properties"]["line_weight"],
                "opacity": feature["properties"]["line_opacity"],
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["tooltip_label"],
                aliases=["Road"],
                labels=False,
                sticky=False,
            ),
            popup=folium.GeoJsonPopup(
                fields=["street_name", "hits_display", "frc_name", "speed_limit", "segment_length"],
                aliases=["Street", "Traffic Density (Hits)", "Functional Class", "Speed Limit (kph)", "Segment Length (m)"],
                labels=True,
            ),
        ).add_to(m)

    return m

# --- Title Header ---
col_header_text = st.columns([1])[0]
with col_header_text:
    st.markdown('<div class="glowing-title">🇳🇿 New Zealand Unified Traffic Explorer</div>', unsafe_allow_html=True)
    st.markdown('<p style="color:#8b949e; margin-top:-10px; margin-bottom: 20px;">Nationwide geospatial traffic density viewer. High-speed cached static maps with zero update loop crashes.</p>', unsafe_allow_html=True)

# --- Sidebar Controls ---
st.sidebar.markdown('<h2 style="color: #f0f6fc; font-weight: 800; font-size:1.4rem; margin-bottom:15px; border-bottom: 1px solid #30363d; padding-bottom:8px;">Controls</h2>', unsafe_allow_html=True)

regions = get_available_regions()
region_options = ["-- Nationwide Overview --"] + regions
selected_region = st.sidebar.selectbox(
    "Select Scope / Region",
    options=region_options,
    index=0
)

# Highlight specific street (loads dynamically if a region is selected)
selected_street = "-- None --"
if selected_region != "-- Nationwide Overview --":
    streets = get_streets_in_region(selected_region)
    selected_street = st.sidebar.selectbox(
        "Highlight Specific Street",
        options=["-- None --"] + streets,
        index=0
    )

# Map Style
map_style = st.sidebar.radio(
    "Map View Style",
    options=["OpenStreetMap (Standard)", "Esri Satellite", "Esri Hybrid"],
    index=0
)

# Minimum traffic hits filter
min_hits = st.sidebar.slider(
    "Minimum Traffic Density (Hits)",
    min_value=0,
    max_value=15000,
    value=0,
    step=200
)

# FRC selection Checklist
st.sidebar.markdown('<p style="color: #c9d1d9; font-weight:600; margin-bottom:2px; margin-top:15px;">Functional Road Class (FRC)</p>', unsafe_allow_html=True)
frc_options_dict = {
    0: "Motorway (0)",
    1: "Major Highway (1)",
    2: "Primary Road (2)",
    3: "Secondary Road (3)",
    4: "Connecting Road (4)",
    5: "Local Connecting (5)",
    6: "Local Street (6)",
    7: "Minor Local Street (7)",
    8: "Destination/Private (8)"
}
selected_frcs = []
for frc_val, frc_desc in frc_options_dict.items():
    # If Nationwide, default to FRC 0-2/3. If region, default to all checked
    default_val = frc_val in [0, 1, 2, 3] if selected_region == "-- Nationwide Overview --" else True
    if st.sidebar.checkbox(frc_desc, value=default_val, key=f"frc_{frc_val}"):
        selected_frcs.append(frc_val)

if not selected_frcs:
    selected_frcs = [0, 1, 2, 3] if selected_region == "-- Nationwide Overview --" else [0, 1, 2, 3, 4, 5, 6, 7, 8]

# Legends
st.sidebar.markdown("""
<div class="legend-box">
    <p style="color: #8b949e; font-size: 0.8rem; font-weight: 600; margin-bottom: 8px; text-transform: uppercase;">Traffic Density Legend</p>
    <div class="legend-item"><div class="legend-color" style="background-color: #3a86c8;"></div><span>Low (&lt; 500 hits)</span></div>
    <div class="legend-item"><div class="legend-color" style="background-color: #ffb703;"></div><span>Moderate (500 - 2.5K)</span></div>
    <div class="legend-item"><div class="legend-color" style="background-color: #fb8500;"></div><span>Heavy (2.5K - 10K)</span></div>
    <div class="legend-item"><div class="legend-color" style="background-color: #d90429;"></div><span>Extreme (&gt; 10K hits)</span></div>
</div>
""", unsafe_allow_html=True)

st.sidebar.markdown("""
<div style="background-color: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 12px; margin-top: 15px; font-size:0.8rem; color: #8b949e;">
    <strong>ℹ️ Performance Guarantee:</strong><br/>
    This dashboard operates on super-fast cached static map renders, preventing typical streamlit map refresh lag or infinite rendering crashes entirely.
</div>
""", unsafe_allow_html=True)

# --- Load Data & Center Coordinates ---
frc_dict = {
    0: "Motorway", 1: "Major Highway", 2: "Primary Road", 3: "Secondary Road",
    4: "Connecting Road", 5: "Local Connecting", 6: "Local Street",
    7: "Minor Local Street", 8: "Destination/Private"
}

highlight_df = pd.DataFrame()

if selected_region == "-- Nationwide Overview --":
    # Nationwide Overview: Load major arteries only based on selected FRCs
    df_roads = query_roads(None, min_hits, selected_frcs)
    map_center = [-41.0, 174.0]
    zoom_start = 6
    kpis = get_overall_stats()
    scope_title = "Overall New Zealand"
    scope_desc = f"Showing nationwide roads for FRCs: {', '.join(str(f) for f in selected_frcs)}"
else:
    # Region Overview: Load roads dynamically
    kpis = get_region_stats(selected_region)
    df_roads = query_roads(selected_region, min_hits, selected_frcs)
    map_center = [kpis["center_lat"], kpis["center_lon"]]
    zoom_start = 12
    scope_title = selected_region
    scope_desc = f"Showing roads for FRCs: {', '.join(str(f) for f in selected_frcs)} in {selected_region}"
    
    # If a specific street is selected, we override mapping and zoom
    if selected_street != "-- None --":
        highlight_df = query_specific_street(selected_region, selected_street)
        if not highlight_df.empty:
            map_center = [highlight_df.iloc[0]["centroid_lat"], highlight_df.iloc[0]["centroid_lon"]]
            zoom_start = 15
            scope_desc = f"✨ Highlighting street: {selected_street} in {selected_region}"
            # Ensure highlighted street is always on the map
            df_roads = pd.concat([highlight_df, df_roads]).drop_duplicates(subset=['id']).reset_index(drop=True)

# --- KPI Metric Cards ---
kpi1, kpi2, kpi3, kpi4 = st.columns(4)

with kpi1:
    st.markdown(f"""
    <div class="kpi-card">
        <div class="kpi-title">Active Surveyed Sections</div>
        <div class="kpi-value">{kpis["count"]:,}</div>
        <div class="kpi-subtitle">in {scope_title}</div>
    </div>
    """, unsafe_allow_html=True)

with kpi2:
    st.markdown(f"""
    <div class="kpi-card">
        <div class="kpi-title">Surveyed Network Length</div>
        <div class="kpi-value">{kpis["length_km"]:.1f} km</div>
        <div class="kpi-subtitle">total road coverage</div>
    </div>
    """, unsafe_allow_html=True)

with kpi3:
    st.markdown(f"""
    <div class="kpi-card">
        <div class="kpi-title">Busiest Surveyed Road</div>
        <div class="kpi-value" style="font-size: 1.25rem; height: 1.8rem; display: flex; align-items: center; overflow: hidden;">{kpis["busiest_name"]}</div>
        <div class="kpi-subtitle">Peak Hits: {kpis["max_hits"]:,}</div>
    </div>
    """, unsafe_allow_html=True)

with kpi4:
    st.markdown(f"""
    <div class="kpi-card">
        <div class="kpi-title">Average Speed Limit</div>
        <div class="kpi-value">{kpis["avg_speed"]:.1f} kph</div>
        <div class="kpi-subtitle">across active network</div>
    </div>
    """, unsafe_allow_html=True)

# --- Display Main Map ---
col_map, col_details = st.columns([8, 4])

with col_map:
    st.markdown(f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;"><h3 style="color:#f0f6fc; font-weight:600; font-size:1.15rem; margin:0;">Network Map</h3><span style="color:#8b949e; font-size:0.85rem; font-weight:600; background:#161b22; padding: 4px 10px; border-radius:15px; border:1px solid #30363d;">{scope_desc}</span></div>', unsafe_allow_html=True)
    m = build_cached_map(
        selected_region,
        min_hits,
        tuple(selected_frcs),
        map_style,
        selected_street,
        tuple(map_center),
        zoom_start,
    )

    # Render map statically to prevent rendering loop crashes completely
    folium_static(m, width=1350, height=900)

with col_details:
    st.markdown('<h3 style="color:#f0f6fc; font-weight:600; font-size:1.15rem; margin-bottom:10px;">Busiest Sections</h3>', unsafe_allow_html=True)
    
    if not df_roads.empty:
        # Show top sections table
        top_n = df_roads.head(15)
        display_df = top_n[['street_name', 'hits', 'speed_limit', 'frc']].copy()
        display_df.columns = ['Street Name', 'Density (Hits)', 'Speed (kph)', 'FRC']
        
        display_df['Density (Hits)'] = display_df['Density (Hits)'].map('{:,}'.format)
        
        st.dataframe(
            display_df,
            hide_index=True,
            use_container_width=True
        )
        
        if selected_street != "-- None --" and not highlight_df.empty:
            # Highlight stats card
            h_row = highlight_df.iloc[0]
            st.markdown(f"""
            <div style="background-color: #161b22; border: 1px solid #00f5ff; border-radius: 8px; padding: 12px; margin-top: 15px;">
                <p style="color: #00f5ff; font-weight: 700; margin-bottom: 6px; text-transform: uppercase; font-size: 0.8rem; letter-spacing: 0.05em;">Highlighted Stats</p>
                <p style="color: #f0f6fc; font-size: 1.1rem; font-weight: 800; margin-bottom: 8px;">{h_row['street_name']}</p>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 0.85rem; color: #c9d1d9;">
                    <div><strong>Density:</strong> {int(h_row['hits']):,} hits</div>
                    <div><strong>Speed Limit:</strong> {h_row['speed_limit']} kph</div>
                    <div><strong>Class:</strong> {frc_dict.get(h_row['frc'])}</div>
                    <div><strong>Length:</strong> {h_row['length']:.1f} m</div>
                </div>
            </div>
            """, unsafe_allow_html=True)
        else:
            st.markdown("""
            <div style="background-color: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 12px; margin-top: 15px; font-size:0.8rem; color: #8b949e;">
                <strong>💡 Quick Tips:</strong><br/>
                - Select a region in the sidebar to load all its local streets at once.<br/>
                - Choose a street name from the <strong>Highlight Specific Street</strong> dropdown to focus the map and see highlighted statistics.
            </div>
            """, unsafe_allow_html=True)
    else:
        st.info("No segments match your current filters. Zoom out or adjust the minimum traffic hits threshold in the sidebar.")

# Distribution / Stats Row
st.markdown('<hr style="border-color: #30363d; margin-top: 25px; margin-bottom: 25px;">', unsafe_allow_html=True)
col_chart1, col_chart2 = st.columns(2)

with col_chart1:
    st.markdown('<h3 style="color:#f0f6fc; font-weight:600; font-size:1.1rem; margin-bottom:15px;">Road Density Breakdown</h3>', unsafe_allow_html=True)
    if not df_roads.empty:
        frc_counts = df_roads['frc'].value_counts().reset_index()
        frc_counts.columns = ['FRC Code', 'Count']
        frc_counts['FRC Name'] = frc_counts['FRC Code'].map(frc_dict)
        st.bar_chart(data=frc_counts, x='FRC Name', y='Count', use_container_width=True)
    else:
        st.write("No data to display chart.")

with col_chart2:
    st.markdown('<h3 style="color:#f0f6fc; font-weight:600; font-size:1.1rem; margin-bottom:15px;">Speed Limit Breakdown</h3>', unsafe_allow_html=True)
    if not df_roads.empty:
        speed_counts = df_roads['speed_limit'].value_counts().reset_index()
        speed_counts.columns = ['Speed Limit (kph)', 'Segments']
        st.bar_chart(data=speed_counts, x='Speed Limit (kph)', y='Segments', use_container_width=True)
    else:
        st.write("No data to display chart.")
