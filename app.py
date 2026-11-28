import json
import os

import matplotlib.pyplot as plt
import pandas as pd
import pymysql
import streamlit as st


st.set_page_config(
    page_title="Movie Insights",
    layout="wide"
)


def connect_to_database(password):
    """Open a connection to the project's MySQL database."""
    return pymysql.connect(
        host= "localhost",
        user= "root",
        password=password,
        database="movie_db",
        cursorclass=pymysql.cursors.DictCursor
    )


def load_tables(password):
    """Load the tables used by the dashboard and query explorer."""
    connection = connect_to_database(password)
    try:
        tables = {}
        table_names = [
            "movies",
            "genres",
            "movie_genres",
            "cast",
            "crew",
            "movie_keywords"
        ]
        with connection.cursor() as cursor:
            for table_name in table_names:
                cursor.execute(f"SELECT * FROM `{table_name}`")
                tables[table_name] = pd.DataFrame(cursor.fetchall())
        return tables
    finally:
        connection.close()


def run_query(password, query):
    """Run a saved SQL query and return the result as a DataFrame."""
    connection = connect_to_database(password)
    try:
        with connection.cursor() as cursor:
            cursor.execute(query)
            return pd.DataFrame(cursor.fetchall())
    finally:
        connection.close()


def get_saved_queries():
    """Load the saved SQL queries from the project schema configuration."""
    config_path = os.path.join(
        os.path.dirname(__file__),
        "Schema_config.json"
    )
    try:
        with open(config_path, "r", encoding="utf-8") as config_file:
            config = json.load(config_file)
        saved_queries = config["saved_queries"]
    except (OSError, json.JSONDecodeError, KeyError) as error:
        st.error(f"Could not load saved queries from Schema_config.json: {error}")
        st.stop()

    if not isinstance(saved_queries, dict) or not saved_queries:
        st.error("Schema_config.json must contain a non-empty saved_queries object.")
        st.stop()
    return saved_queries


def get_filtered_movies(movies, movie_genres, genres):
    """Apply the shared sidebar filters to the movies table."""
    filtered = movies.copy()

    start_year, end_year = st.session_state["release_year_range"]
    filtered = filtered[
        filtered["release_year"].between(start_year, end_year)
    ]

    filtered = filtered[
        filtered["vote_average"].fillna(0)
        >= st.session_state["minimum_rating"]
    ]

    selected_language = st.session_state["selected_language"]
    if selected_language != "All":
        filtered = filtered[
            filtered["original_language"] == selected_language
        ]

    selected_genres = st.session_state["selected_genres"]
    if selected_genres:
        selected_genre_ids = genres.loc[
            genres["genre_name"].isin(selected_genres),
            "genre_id"
        ]
        matching_movie_ids = movie_genres.loc[
            movie_genres["genre_id"].isin(selected_genre_ids),
            "movie_id"
        ].unique()
        filtered = filtered[filtered["movie_id"].isin(matching_movie_ids)]

    return filtered


def show_sidebar_filters(movies, genres, movie_genres):
    """Show persistent filters and the live matching movie count."""
    st.sidebar.header("Filters")
    st.sidebar.caption("These filters are shared by all pages.")

    genre_options = sorted(genres["genre_name"].dropna().unique().tolist())
    st.sidebar.multiselect(
        "Genre",
        options=genre_options,
        default=st.session_state.get("saved_selected_genres", []),
        key="selected_genres"
    )
    st.session_state["saved_selected_genres"] = st.session_state["selected_genres"]

    valid_years = movies["release_year"].dropna()
    if valid_years.empty:
        st.sidebar.error("There are no valid release years in the movies table.")
        return movies.iloc[0:0].copy()

    min_year = int(valid_years.min())
    max_year = int(valid_years.max())
    st.sidebar.slider(
        "Release year range",
        min_value=min_year,
        max_value=max_year,
        value=st.session_state.get(
            "saved_release_year_range",
            (min_year, max_year)
        ),
        key="release_year_range"
    )
    st.session_state["saved_release_year_range"] = st.session_state["release_year_range"]

    st.sidebar.slider(
        "Minimum rating",
        min_value=0.0,
        max_value=10.0,
        value=st.session_state.get("saved_minimum_rating", 0.0),
        step=0.1,
        key="minimum_rating"
    )
    st.session_state["saved_minimum_rating"] = st.session_state["minimum_rating"]

    languages = sorted(
        movies["original_language"].dropna().astype(str).unique().tolist()
    )
    language_options = ["All"] + languages
    default_language = st.session_state.get("saved_selected_language", "All")
    if default_language not in language_options:
        default_language = "All"
    st.sidebar.selectbox(
        "Language",
        options=language_options,
        index=language_options.index(default_language),
        key="selected_language"
    )
    st.session_state["saved_selected_language"] = st.session_state["selected_language"]

    filtered_movies = get_filtered_movies(movies, movie_genres, genres)
    st.sidebar.metric("Movies matching filters", len(filtered_movies))
    return filtered_movies


def show_filters_page(filtered_movies):
    st.title("Movie Filters")
    st.write(
        "Choose filters in the sidebar. Your selections remain active when "
        "you open the Dashboard or Query Explorer."
    )
    st.metric("Movies matching your selection", len(filtered_movies))
    st.subheader("Current filter selection")
    st.write(
        {
            "Genres": st.session_state["selected_genres"] or "All genres",
            "Release years": st.session_state["release_year_range"],
            "Minimum rating": st.session_state["minimum_rating"],
            "Language": st.session_state["selected_language"]
        }
    )


def show_dashboard(filtered_movies, tables):
    st.title("Movie Dashboard")
    if filtered_movies.empty:
        st.info("No movies match the current filters. Adjust the sidebar filters.")
        return

    movie_ids = filtered_movies["movie_id"].unique()
    filtered_genres = tables["movie_genres"][
        tables["movie_genres"]["movie_id"].isin(movie_ids)
    ]
    filtered_cast = tables["cast"][
        tables["cast"]["movie_id"].isin(movie_ids)
    ]

    genre_count = filtered_genres["genre_id"].nunique()
    actor_count = filtered_cast["person_id"].nunique()
    average_rating = filtered_movies["vote_average"].mean()

    metric_columns = st.columns(4)
    metric_columns[0].metric("Total movies", f"{len(movie_ids):,}")
    metric_columns[1].metric("Genres represented", f"{genre_count:,}")
    metric_columns[2].metric("Actors", f"{actor_count:,}")
    metric_columns[3].metric(
        "Average rating",
        f"{average_rating:.2f}" if pd.notna(average_rating) else "N/A"
    )

    st.subheader("Top 10 movies by revenue")
    top_movies = (
        filtered_movies[filtered_movies["revenue"] > 0]
        .nlargest(10, "revenue")
        .sort_values("revenue")
    )
    if top_movies.empty:
        st.info("No positive revenue values are available for this selection.")
    else:
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.barh(top_movies["title"], top_movies["revenue"], color="#4472C4")
        ax.set_xlabel("Revenue (USD)")
        ax.set_ylabel("Movie")
        ax.set_title("Highest-grossing movies in the filtered selection")
        ax.xaxis.set_major_formatter(
            plt.FuncFormatter(lambda value, _: f"${value / 1_000_000:.0f}M")
        )
        plt.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

    st.subheader("Genre distribution")
    if filtered_genres.empty:
        st.info("No genre links are available for the selected movies.")
    else:
        genre_distribution = (
            filtered_genres.merge(tables["genres"], on="genre_id")
            .groupby("genre_name")["movie_id"]
            .nunique()
            .sort_values()
        )
        fig, ax = plt.subplots(figsize=(10, 5))
        bars = ax.barh(
            genre_distribution.index,
            genre_distribution.values,
            color="#70AD47"
        )
        ax.set_title("Movies by genre in the filtered selection")
        ax.set_xlabel("Distinct movies")
        ax.set_ylabel("Genre")
        ax.bar_label(bars, fmt="%.0f", padding=3)
        plt.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

    st.subheader("Budget versus revenue")
    financial_movies = filtered_movies[
        (filtered_movies["budget"] > 0)
        & (filtered_movies["revenue"] > 0)
    ]
    if financial_movies.empty:
        st.info("No positive budget and revenue pairs are available to plot.")
    else:
        fig, ax = plt.subplots(figsize=(9, 5))
        ax.scatter(
            financial_movies["budget"],
            financial_movies["revenue"],
            alpha=0.6,
            color="#ED7D31"
        )
        ax.set_title("Budget versus revenue for the filtered selection")
        ax.set_xlabel("Budget (USD)")
        ax.set_ylabel("Revenue (USD)")
        ax.xaxis.set_major_formatter(
            plt.FuncFormatter(lambda value, _: f"${value / 1_000_000:.0f}M")
        )
        ax.yaxis.set_major_formatter(
            plt.FuncFormatter(lambda value, _: f"${value / 1_000_000:.0f}M")
        )
        plt.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

def make_query_chart(query_name, results):
    """Create a simple bar chart for the selected saved query."""
    chart_columns = {
        "2. Top 10 highest-grossing movies by genre": ("title", "revenue"),
        "3. Average budget and revenue by genre": ("genre_name", "average_revenue"),
        "4. Top 10 actors by movie appearances": ("actor_name", "movie_count"),
        "5. Directors with more than 3 movies": ("director_name", "movie_count"),
        "6. Top 10 most frequent keywords": ("keyword_name", "usage_count"),
        "7. Above-average budget, below-average revenue": ("title", "budget"),
        "8. Actors in Christopher Nolan movies": ("actor_name", "movie_count"),
        "9. Highest-rated genre with at least 20 movies": ("genre_name", "average_rating"),
        "10. Top 10 movies by keyword count": ("title", "keyword_count")
    }

    if query_name == "1. Action movies released after 2015":
        if results.empty:
            st.info("No matching movies were returned for this query.")
            return
        results = results.copy()
        results["release_year"] = pd.to_datetime(
            results["release_date"], errors="coerce"
        ).dt.year
        chart_data = (
            results.dropna(subset=["release_year"])
            .groupby("release_year")["title"]
            .nunique()
            .sort_index()
            .rename("movie_count")
            .reset_index()
        )
        category, value = "release_year", "movie_count"
        chart_title = "Action movies by release year"
    else:
        category, value = chart_columns[query_name]
        chart_data = results[[category, value]].dropna().copy()
        chart_data = chart_data.head(10)
        chart_title = query_name.split(". ", 1)[-1]

    if chart_data.empty:
        st.info("There is no chartable data in this query result.")
        return

    chart_data = chart_data.sort_values(value)
    fig, ax = plt.subplots(figsize=(10, max(5, len(chart_data) * 0.45)))
    bars = ax.barh(
        chart_data[category].astype(str),
        chart_data[value],
        color="#5B9BD5"
    )
    ax.set_title(chart_title)
    ax.set_xlabel(value.replace("_", " ").title())
    ax.set_ylabel(category.replace("_", " ").title())
    if value in {"movie_count", "usage_count", "keyword_count"}:
        ax.bar_label(bars, fmt="%.0f", padding=3)
    plt.tight_layout()
    st.pyplot(fig)
    plt.close(fig)


def show_query_explorer(password):
    st.title("Query Explorer")
    st.write("Choose one of the saved SQL analysis queries.")
    saved_queries = get_saved_queries()
    selected_query = st.selectbox(
        "Saved query",
        options=list(saved_queries.keys()),
        key="selected_saved_query"
    )

    try:
        results = run_query(password, saved_queries[selected_query])
    except pymysql.MySQLError as error:
        st.error(f"The selected query could not be run: {error}")
        return

    st.subheader("Query results")
    st.dataframe(results, width="stretch", hide_index=True)
    st.subheader("Chart")
    make_query_chart(selected_query, results)


st.title("TMDB Movie Analytics")
page = st.sidebar.radio(
    "Page",
    ["Filters", "Dashboard", "Query Explorer"],
    key="selected_page"
)

database_password = "guvi@2026"

try:
    data = load_tables(database_password)
except pymysql.MySQLError as error:
    st.error(
        "Could not connect to `movie_db`. Check that MySQL is running, the "
        "database and tables exist, and your connection settings are correct."
    )
    st.exception(error)
    st.stop()

movies = data["movies"]
movies["release_date"] = pd.to_datetime(movies["release_date"], errors="coerce")
movies["release_year"] = movies["release_date"].dt.year
for column in ["budget", "revenue", "vote_average", "vote_count"]:
    movies[column] = pd.to_numeric(movies[column], errors="coerce")

if page == "Query Explorer":
    show_query_explorer(database_password)
else:
    filtered_movies = show_sidebar_filters(
        movies,
        data["genres"],
        data["movie_genres"]
    )

    if page == "Filters":
        show_filters_page(filtered_movies)
    else:
        show_dashboard(filtered_movies, data)